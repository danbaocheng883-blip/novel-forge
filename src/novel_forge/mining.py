from __future__ import annotations

import re
from typing import Callable

from .config import Config
from .llm import LocalLLM
from .prompts import (
    CHAPTER_TEMPLATE,
    EXTRACT_TEMPLATE,
    KINDS,
    OUTLINE_TEMPLATE,
    OVERVIEW_TEMPLATE,
    STYLE_TEMPLATE,
    SUMMARY_TEMPLATE,
)
from .reader import chunk_text, detect_text_type, sample_for_learning, strip_boilerplate, style_fingerprint
from .store import Store


def strip_thinking(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S | re.I)
    text = re.sub(r"```(?:markdown|md|text)?", "", text, flags=re.I)
    return text.strip()


_KIND_RE = "|".join(KINDS)


def parse_material_lines(text: str) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for raw in strip_thinking(text).splitlines():
        line = raw.strip().strip("-•*").lstrip("# ")
        if not line:
            continue

        kind = ""
        content = ""
        tag_source = ""

        # 模型常见输出：人物<内容><标签1,标签2>
        # 模型常把提示词里的 <TAB> 当字面文本输出，先归一化成真制表符
        line = re.sub(r"\s*<TAB>\s*", "\t", line, flags=re.I)
        m = re.match(rf"^({_KIND_RE})\s*<([^<>]+)>\s*<?([^<>]*)>?$", line)
        if m:
            kind, content, tag_source = m.group(1), m.group(2), m.group(3)
        else:
            # 模型常见输出：人物：内容（标签1，标签2）
            m = re.match(rf"^({_KIND_RE})\s*[：:]\s*(.+?)\s*[（(]([^）)]+)[）)]?$", line)
            if m:
                kind, content, tag_source = m.group(1), m.group(2), m.group(3)
            else:
                parts = re.split(r"\t+|\s*[｜|]\s*|\s*——\s*|\s{2,}", line)
                if len(parts) < 2:
                    continue
                kind = parts[0].strip().lstrip("#：: ")
                content = parts[1].strip().strip('"“”')
                tag_source = "".join(parts[2:])

        if kind not in KINDS:
            continue
        content = content.strip().strip('"“”')
        tags = [t.strip() for t in re.split(r"[,，、;；]", tag_source) if t.strip()]
        if content and len(content) <= 200:
            out.append({"kind": kind, "content": content, "tags": tags[:6]})
    return out


def heuristic_materials(text: str, limit: int = 8) -> list[dict[str, object]]:
    """无模型或模型输出失败时的本地保底提取（同时覆盖叙事与论说/说明文本）。"""
    sentences = [s.strip() for s in re.split(r"(?<=[。！？!?])", text) if s.strip()]
    quotes = re.findall(r"[\"“]([^\"”]{4,80})[\"”]", text)
    results: list[dict[str, object]] = []
    for q in quotes[:3]:
        results.append({"kind": "金句", "content": q[:80], "tags": ["对白", "原文摘录"]})
    for s in sentences:
        if len(results) >= limit:
            break
        if not (8 <= len(s) <= 90):
            continue
        if re.search(r"我叫|名叫|是.{0,6}(人|少年|女孩|老人|侦探|医生|教师|国王|士兵)", s):
            kind = "人物"
        elif re.search(r"城|镇|村|山|海|街|屋|房间|森林|废墟|沙漠", s):
            kind = "场景"
        elif re.search(r"忽然|发现|决定|冲|追|逃|杀|救|打开|拿起|听见", s):
            kind = "情节"
        elif re.search(r"为什么|究竟|秘密|真相|难道|没人知道", s):
            kind = "悬念"
        elif re.search(r"规则|法则|力量|系统|组织|家族|时代|传说", s):
            kind = "设定"
        elif re.search(r"认为|观点|主张|其实|本质上|关键在于|核心是|重要的是|意味着", s):
            kind = "观点"
        elif re.search(r"是指|称为|所谓|定义|概念|指的是|也就是", s):
            kind = "概念"
        elif re.search(r"方法|步骤|首先|然后|接着|最后|通过|借助|策略|技巧", s):
            kind = "方法"
        elif re.search(r"例如|比如|案例|举个例子|有一次|研究表明|实验显示|数据显示", s):
            kind = "案例"
        elif re.search(r"\d+%|％|\d+年|\d+倍|\d+万|\d+亿|数据显示|统计", s):
            kind = "数据"
        else:
            continue
        results.append({"kind": kind, "content": s[:80], "tags": ["本地提取"]})
    return results[:limit]


class NovelMiner:
    def __init__(self, config: Config | None = None):
        self.config = config or Config.from_env()
        self.store = Store(self.config)
        self.llm = LocalLLM(self.config)

    def _generate(self, prompt: str, max_tokens: int) -> str | None:
        try:
            return strip_thinking(self.llm.generate(prompt, max_tokens=max_tokens).text)
        except Exception:
            return None

    def learn_book(
        self,
        book_id: int,
        max_chunks: int | None = None,
        progress: Callable[[int, int, str], None] | None = None,
    ) -> dict[str, object]:
        book = self.store.get_book(book_id)
        if not book:
            raise ValueError(f"书籍 {book_id} 不存在")
        raw_text = book["content"]
        # 学习用文本：先去广告，超长再均匀采样（原文仍完整保存在书库）
        full_text = strip_boilerplate(raw_text)
        sampled = sample_for_learning(full_text)
        was_sampled = len(sampled) < len(full_text)
        text_type = detect_text_type(full_text)
        chunks = chunk_text(sampled, self.config.chunk_size, self.config.chunk_overlap)
        if max_chunks:
            chunks = chunks[:max_chunks]
        total = len(chunks)
        added = 0
        used_backend = "heuristic"
        warnings: list[str] = []
        if was_sampled:
            warnings.append(f"原文 {len(full_text)} 字，已均匀采样 {len(sampled)} 字用于学习")
        fp = style_fingerprint(full_text)
        kinds_str = " / ".join(KINDS)

        # 记录文本类型，方便素材库按来源理解
        self.store.add_material(
            "结构",
            f"文本类型识别：{text_type}；平均句长 {fp['avg_sentence_len']} 字；对白片段 {fp['dialogue_count']} 处",
            book_id=book_id,
            tags=["文本类型", text_type],
            source=f"book:{book_id}:type",
        )
        added += 1

        for idx, chunk in enumerate(chunks, 1):
            if progress:
                progress(idx, total, f"正在阅读理解第 {idx}/{total} 段")
            prompt = EXTRACT_TEMPLATE.format(
                text_type=text_type,
                kinds=kinds_str,
                text=chunk[: self.config.context_chars],
            )
            result = self._generate(prompt, 900)
            items = parse_material_lines(result) if result else []
            if not items:
                items = heuristic_materials(chunk)
                warnings.append(f"第 {idx} 段使用本地保底提取")
            else:
                used_backend = "llm"
            for item in items:
                self.store.add_material(
                    str(item["kind"]),
                    str(item["content"]),
                    book_id=book_id,
                    tags=list(item["tags"]),  # type: ignore[arg-type]
                    source=f"book:{book_id}:chunk:{idx}",
                )
                added += 1

            summary = self._generate(SUMMARY_TEMPLATE.format(text=chunk[:3000]), 260)
            if summary:
                self.store.add_material(
                    "知识",
                    summary[:200],
                    book_id=book_id,
                    tags=["内容概要", f"第{idx}段"],
                    source=f"book:{book_id}:summary:{idx}",
                )
                added += 1

        # 全文级学习札记：读懂整篇讲什么、能用在哪、风格如何
        overview = ""
        sample = full_text[:6000]
        raw_overview = self._generate(OVERVIEW_TEMPLATE.format(text=sample), 600)
        if raw_overview:
            overview = raw_overview[:1200]
            self.store.add_material(
                "知识",
                overview[:400],
                book_id=book_id,
                tags=["学习札记", text_type],
                source=f"book:{book_id}:overview",
            )
            added += 1
        if len(warnings) > 5:
            warnings = warnings[:5] + [f"另有 {len(warnings) - 5} 条同类提示"]
        return {
            "book_id": book_id,
            "chunks": total,
            "materials_added": added,
            "backend": used_backend,
            "text_type": text_type,
            "overview": overview,
            "style": fp,
            "source_chars": len(raw_text),
            "learned_chars": len(sampled),
            "sampled": was_sampled,
            "warnings": warnings,
        }

    def analyze_style(self, text: str) -> str:
        sample = text[:12000]
        llm_result = self._generate(STYLE_TEMPLATE.format(text=sample), 400)
        if llm_result:
            return llm_result.strip()
        fp = style_fingerprint(text)
        return (
            f"本地统计：平均句长 {fp['avg_sentence_len']} 字，"
            f"对白片段 {fp['dialogue_count']} 处，样本 {fp['sample_chars']} 字。"
        )

    def make_outline(
        self, title: str, idea: str, genre: str, count: int, materials: list[dict[str, object]]
    ) -> str:
        block = "\n".join(f"- [{m['kind']}] {m['content']}" for m in materials[:12]) or "（暂无素材，请按常识创作）"
        prompt = OUTLINE_TEMPLATE.format(
            idea=idea or "无特别想法，请自由发挥",
            genre=genre or "不限",
            count=count,
            materials=block,
        )
        text = self._generate(prompt, max_tokens=1400)
        if not text:
            return (
                f"# {title}\n\n## 一句话卖点\n{idea}\n\n"
                "本地模型暂不可用，以下为占位大纲：\n"
                + "\n".join(f"第{i}章：待补充" for i in range(1, count + 1))
            )
        return text

    def write_chapter(
        self,
        title: str,
        chapter_no: int,
        chapter_title: str,
        goal: str,
        extra: str,
        words: int,
        materials: list[dict[str, object]],
    ) -> str:
        material_text = "\n".join(f"- [{m['kind']}] {m['content']}" for m in materials[:10]) or "（暂无素材）"
        prompt = CHAPTER_TEMPLATE.format(
            title=title,
            chapter_no=chapter_no,
            chapter_title=chapter_title,
            goal=goal or "推进主线",
            extra=extra or "无",
            words=words,
            materials=material_text,
        )
        text = self._generate(prompt, max_tokens=min(2400, max(600, words * 2)))
        return text or "（本地模型未就绪，无法生成正文。请检查模型路径与 mlx-lm 安装。）"
