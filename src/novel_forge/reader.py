from __future__ import annotations

import html
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in self.SKIP:
            self.skip_depth += 1
        elif tag.lower() in {"p", "div", "br", "h1", "h2", "h3", "li"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
        elif tag.lower() in {"p", "div", "h1", "h2", "h3", "li"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip_depth:
            self.parts.append(data)

    def text(self) -> str:
        return "".join(self.parts)


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "big5"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def read_text(path: str | Path) -> str:
    p = Path(path).expanduser()
    if not p.exists():
        raise FileNotFoundError(f"找不到文件：{p}")
    suffix = p.suffix.lower()
    if suffix == ".epub":
        return read_epub(p)
    return _decode(p.read_bytes())


def read_epub(path: str | Path) -> str:
    p = Path(path).expanduser()
    parts: list[str] = []
    with zipfile.ZipFile(p) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith((".html", ".xhtml", ".htm"))]
        names.sort(key=lambda n: (0 if "chapter" in n.lower() else 1, n))
        for name in names:
            parser = _TextExtractor()
            parser.feed(_decode(zf.read(name)))
            parts.append(parser.text())
    return "\n\n".join(parts)


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u3000", " ").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_paragraphs(text: str) -> list[str]:
    return [p.strip() for p in clean_text(text).split("\n") if p.strip()]


def chunk_text(text: str, size: int = 9000, overlap: int = 600) -> list[str]:
    """按段落切块，尽量不切断段落；长段落再按句切。"""
    if size < 20:
        raise ValueError("chunk size 至少 20")
    overlap = max(0, min(overlap, size // 4))
    paragraphs = split_paragraphs(text)
    units: list[str] = []
    for para in paragraphs:
        if len(para) <= size:
            units.append(para)
            continue
        sentences = re.split(r"(?<=[。！？!?；;])", para)
        buf = ""
        for s in sentences:
            if len(buf) + len(s) > size and buf:
                units.append(buf.strip())
                buf = s
            else:
                buf += s
        if buf.strip():
            units.append(buf.strip())

    chunks: list[str] = []
    current = ""
    for unit in units:
        if current and len(current) + len(unit) + 2 > size:
            chunks.append(current.strip())
            tail = current[-overlap:] if overlap else ""
            current = (tail + "\n" + unit).strip() if tail else unit
        else:
            current = (current + "\n" + unit).strip() if current else unit
    if current.strip():
        chunks.append(current.strip())
    return chunks


def strip_boilerplate(text: str) -> str:
    """去掉网络小说开头常见的广告/QQ群/更新提示等噪声行。"""
    lines = clean_text(text).split("\n")
    noise = re.compile(
        r"最新网址|请记住|本书|小说群|QQ群|群号|加群|资源来自|每日更新|txt下载|"
        r"手机阅读|请收藏|网址|论坛|整理|盗版|作者：|iebs|www\.|\.com|\.cc|"
        r"欢迎加入|看群简介|免费找书|中转群|一群|二群|三群"
    )
    # 只清理开头连续噪声，遇到正文（含章节标题或引号对话）即停
    start = 0
    for i, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        if noise.search(s):
            start = i + 1
            continue
        # 章节标题或明显正文 → 正文开始
        if re.match(r"第[\d零一二三四五六七八九十百千]{1,8}[章节回卷部篇]", s) or len(s) >= 12:
            break
        start = i + 1
    body = "\n".join(lines[start:]).strip()
    return body if len(body) > 200 else clean_text(text)


def sample_for_learning(text: str, max_chars: int = 60000) -> str:
    """超长文本均匀采样：开头/中段/后段各取样，保留全貌，避免逐字全量死跑。"""
    if len(text) <= max_chars:
        return text
    lines = [ln for ln in text.split("\n") if ln.strip()]
    if len(lines) < 3:
        return text[:max_chars]
    per = max(1, max_chars // 3)
    # 三段：开头、约 1/2、接近结尾（留一点给结局）
    picks: list[str] = []
    for frac in (0.0, 0.45, 0.85):
        idx = int(len(lines) * frac)
        buf = ""
        for line in lines[idx:]:
            if len(buf) + len(line) > per and buf:
                break
            buf += line + "\n"
        picks.append(buf.strip())
    return "\n\n……\n\n".join(picks)[:max_chars]


def detect_text_type(text: str) -> str:
    """离线启发式识别文本类型，用于选择理解策略。不调用模型。"""
    sample = clean_text(text)[:12000]
    if not sample:
        return "通用"
    total = max(len(sample), 1)
    # 叙事信号：对话引号、说/道、人称代词、情节动作词
    dialogue = len(re.findall(r"[\"“][^\"”]{1,80}[\"”]", sample))
    say = len(re.findall(r"说道|说：|问|答道|喃喃|喊道|心想|他|她", sample))
    # 论说信号：观点连接词、论证结构
    argument = len(re.findall(r"首先|其次|最后|总之|综上|因此|然而|但是|观点|认为|证明|表明|可见|一方面|另一方面", sample))
    # 说明信号：定义、术语、条目、数据
    explain = len(re.findall(r"是指|称为|定义|所谓|例如|比如|包括|步骤|方法|%|％|年|数据显示|研究表明", sample))

    d = (dialogue * 30 + say * 3) / total * 1000
    a = argument / total * 1000
    e = explain / total * 1000

    if d >= a and d >= e and d > 8:
        return "叙事（小说/故事）"
    if a >= e and a > 4:
        return "论说（文章/观点）"
    if e > 4:
        return "说明（资料/知识）"
    return "通用"


def style_fingerprint(text: str) -> dict[str, object]:
    sample = clean_text(text)[:20000]
    sentences = [s for s in re.split(r"(?<=[。！？!?])", sample) if s.strip()]
    lengths = [len(s.strip()) for s in sentences] or [0]
    dialogue = len(re.findall(r"[\"“][^\"”]{1,80}[\"”]", sample))
    punctuation = {mark: sample.count(mark) for mark in "，。！？；：…—"}
    return {
        "sample_chars": len(sample),
        "sentence_count": len(sentences),
        "avg_sentence_len": round(sum(lengths) / len(lengths), 1),
        "dialogue_count": dialogue,
        "punctuation": punctuation,
    }
