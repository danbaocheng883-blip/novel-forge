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
    STYLE_TEMPLATE,
    SUMMARY_TEMPLATE,
)
from .reader import chunk_text, style_fingerprint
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
    """无模型或模型输出失败时的本地保底提取。"""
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
        chunks = chunk_text(book["content"], self.config.chunk_size, self.config.chunk_overlap)
        if max_chunks:
            chunks = chunks[:max_chunks]
        total = len(chunks)
        added = 0
        used_backend = "heuristic"
        warnings: list[str] = []
        fp = style_fingerprint(book["content"])
        self.store.add_material(
            "写法",
            f"文风测量：平均句长 {fp['avg_sentence_len']} 字；对白片段 {fp['dialogue_count']} 处；"
            f"高频标点 {fp['punctuation']}",
            book_id=book_id,
            tags=["文风", "统计"],
            source=f"book:{book_id}:style",
        )
        added += 1

        for idx, chunk in enumerate(chunks, 1):
            if progress:
                progress(idx, total, f"正在阅读第 {idx}/{total} 段")
            result = self._generate(EXTRACT_TEMPLATE.format(text=chunk[: self.config.context_chars]), 900)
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
                    "情节",
                    summary[:200],
                    book_id=book_id,
                    tags=["摘要", f"第{idx}段"],
                    source=f"book:{book_id}:summary:{idx}",
                )
                added += 1
        if warnings:
            warnings = warnings[:5] + [f"另有 {len(warnings) - 5} 条同类提示"]
        return {
            "book_id": book_id,
            "chunks": total,
            "materials_added": added,
            "backend": used_backend,
            "style": fp,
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
