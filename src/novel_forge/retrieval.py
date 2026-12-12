from __future__ import annotations

import re
from typing import Any

from .store import Store


def _grams(text: str, n: int = 2) -> set[str]:
    text = re.sub(r"\s+", "", text.lower())
    if len(text) < n:
        return {text} if text else set()
    return {text[i : i + n] for i in range(len(text) - n + 1)}


def _score(query: str, material: dict[str, Any]) -> float:
    qb = _grams(query, 2)
    cb = _grams(material.get("content", ""), 2)
    tags = " ".join(material.get("tags") or [])
    tb = _grams(tags, 2)
    overlap = len(qb & cb)
    tag_overlap = len(qb & tb)
    chars_q = set(re.sub(r"\s+", "", query.lower()))
    chars_c = set(re.sub(r"\s+", "", material.get("content", "").lower()))
    return overlap * 2.0 + tag_overlap * 1.2 + len(chars_q & chars_c) * 0.1


def retrieve_materials(
    store: Store,
    query: str,
    limit: int = 8,
    kind: str | None = None,
    book_id: int | None = None,
    material_ids: list[int] | None = None,
) -> list[dict[str, Any]]:
    materials = store.list_materials(kind=kind, book_id=book_id)
    if material_ids:
        wanted = set(material_ids)
        materials = [m for m in materials if m["id"] in wanted] or [
            m for m in store.list_materials() if m["id"] in wanted
        ]
    if not query.strip():
        return materials[:limit]
    scored = [(_score(query, m), m) for m in materials]
    scored = [(s, m) for s, m in scored if s > 0]
    scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    return [m for _, m in scored[:limit]]


def format_materials(materials: list[dict[str, Any]]) -> str:
    if not materials:
        return "（暂无可用素材，请按常识创作）"
    lines = []
    for i, m in enumerate(materials, 1):
        tags = "、".join(m.get("tags") or [])
        suffix = f" [标签：{tags}]" if tags else ""
        lines.append(f"{i}. [{m['kind']}] {m['content']}{suffix}")
    return "\n".join(lines)
