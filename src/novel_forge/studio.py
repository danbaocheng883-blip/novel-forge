"""创作工作台数据层：项目、章节编年、人物谱系、伏笔簿、修订校勘、连载排期、世界年表。

所有数据都存在本机 SQLite（与素材库同一个库），不联网。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from .store import Store

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    subtitle TEXT NOT NULL DEFAULT '',
    idea TEXT NOT NULL DEFAULT '',
    genre TEXT NOT NULL DEFAULT '',
    volumes INTEGER NOT NULL DEFAULT 1,
    planned_chapters INTEGER NOT NULL DEFAULT 12,
    status TEXT NOT NULL DEFAULT '创作中',
    book_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chapters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    no INTEGER NOT NULL,
    title TEXT NOT NULL,
    goal TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT '未开始',
    words INTEGER NOT NULL DEFAULT 0,
    work_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS characters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    relation TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS foreshadows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    content TEXT NOT NULL,
    planted INTEGER,
    planned_recover INTEGER,
    status TEXT NOT NULL DEFAULT '待回收',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS timeline (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    label TEXT NOT NULL,
    event TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS checklist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    content TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT '全书',
    status TEXT NOT NULL DEFAULT '未开始',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS schedule (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    publish_date TEXT NOT NULL DEFAULT '',
    chapter_title TEXT NOT NULL DEFAULT '',
    target_words INTEGER NOT NULL DEFAULT 3000,
    views INTEGER NOT NULL DEFAULT 0,
    reads INTEGER NOT NULL DEFAULT 0,
    subs INTEGER NOT NULL DEFAULT 0,
    rating REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
"""

TABLE_FIELDS: dict[str, tuple[str, ...]] = {
    "projects": ("title", "subtitle", "idea", "genre", "volumes", "planned_chapters", "status", "book_id"),
    "chapters": ("project_id", "no", "title", "goal", "status", "words", "work_id"),
    "characters": ("project_id", "name", "role", "relation", "note"),
    "foreshadows": ("project_id", "content", "planted", "planned_recover", "status"),
    "timeline": ("project_id", "label", "event"),
    "checklist": ("project_id", "content", "scope", "status"),
    "schedule": ("project_id", "publish_date", "chapter_title", "target_words", "views", "reads", "subs", "rating"),
}

CHAPTER_STATUS = ("未开始", "已起草", "已修订", "已定稿")


def parse_outline_chapters(outline: str, limit: int = 0) -> list[dict[str, str]]:
    """从大纲文本里解析「第N章 标题：本章事件」行。"""
    out: list[dict[str, str]] = []
    pattern = re.compile(r"第\s*(\d+)\s*章\s*[-—:：]?\s*([^：:\n]{1,30})?\s*[：:]\s*(.+)")
    for line in (outline or "").splitlines():
        m = pattern.search(line.strip().lstrip("-#* "))
        if not m:
            continue
        no = int(m.group(1))
        title = (m.group(2) or f"第{no}章").strip().strip("《》 ")
        goal = (m.group(3) or "").strip()
        if any(x["no"] == no for x in out):
            continue
        out.append({"no": no, "title": title, "goal": goal[:120]})
    out.sort(key=lambda x: x["no"])
    return out[:limit] if limit else out


class Studio:
    def __init__(self, store: Store):
        self.store = store
        with store.connect() as conn:
            conn.executescript(SCHEMA)

    @staticmethod
    def _now() -> str:
        return datetime.now().isoformat(timespec="seconds")

    # ---------- 通用 CRUD（表名白名单，避免注入） ----------
    def add(self, table: str, data: dict[str, Any]) -> int:
        if table not in TABLE_FIELDS:
            raise ValueError("未知数据表")
        fields = [f for f in TABLE_FIELDS[table] if f in data]
        cols = fields + ["created_at"]
        vals = [data[f] for f in fields] + [self._now()]
        sql = f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})"  # noqa: S608
        with self.store.connect() as conn:
            cur = conn.execute(sql, vals)
            return int(cur.lastrowid)

    def update(self, table: str, row_id: int, data: dict[str, Any]) -> None:
        if table not in TABLE_FIELDS:
            raise ValueError("未知数据表")
        fields = [f for f in TABLE_FIELDS[table] if f in data]
        if not fields:
            return
        sql = f"UPDATE {table} SET {','.join(f'{f}=?' for f in fields)} WHERE id=?"  # noqa: S608
        with self.store.connect() as conn:
            conn.execute(sql, [data[f] for f in fields] + [row_id])

    def delete(self, table: str, row_id: int) -> None:
        if table not in TABLE_FIELDS:
            raise ValueError("未知数据表")
        with self.store.connect() as conn:
            conn.execute(f"DELETE FROM {table} WHERE id=?", (row_id,))  # noqa: S608

    def list(self, table: str, project_id: int | None = None) -> list[dict[str, Any]]:
        if table not in TABLE_FIELDS:
            raise ValueError("未知数据表")
        order = "no ASC, id ASC" if table == "chapters" else "id ASC"
        sql = f"SELECT * FROM {table}"  # noqa: S608
        args: list[Any] = []
        if project_id is not None and table != "projects":
            sql += " WHERE project_id=?"
            args.append(project_id)
        sql += f" ORDER BY {order}"
        with self.store.connect() as conn:
            return [dict(r) for r in conn.execute(sql, args).fetchall()]

    def get_project(self, project_id: int) -> dict[str, Any] | None:
        with self.store.connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
            return dict(row) if row else None

    def latest_project(self) -> dict[str, Any] | None:
        with self.store.connect() as conn:
            row = conn.execute("SELECT * FROM projects ORDER BY id DESC LIMIT 1").fetchone()
            return dict(row) if row else None

    def ensure_project(self, title: str, **kwargs: Any) -> int:
        """创建项目并生成默认校勘清单和连载排期。"""
        pid = self.add("projects", {"title": title, **kwargs})
        for content, scope in (
            ("完善主要人物的动机与成长弧线", "全书"),
            ("统一地名、称谓与专有名词", "全书"),
            ("补写关键情节的过渡细节", "中段的章节"),
            ("校对标点、用字与错别字", "全书"),
        ):
            self.add("checklist", {"project_id": pid, "content": content, "scope": scope})
        self.add("schedule", {
            "project_id": pid,
            "publish_date": (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d"),
            "chapter_title": "待定",
            "target_words": 3000,
        })
        return pid

    def set_chapters_from_outline(self, project_id: int, outline: str, limit: int = 0) -> list[dict[str, Any]]:
        parsed = parse_outline_chapters(outline, limit)
        if not parsed:
            return []
        with self.store.connect() as conn:
            conn.execute("DELETE FROM chapters WHERE project_id=?", (project_id,))
        for c in parsed:
            self.add("chapters", {
                "project_id": project_id,
                "no": c["no"],
                "title": c["title"],
                "goal": c["goal"],
                "status": "未开始",
            })
        return self.list("chapters", project_id)

    def chapter_by_no(self, project_id: int, no: int) -> dict[str, Any] | None:
        for c in self.list("chapters", project_id):
            if c["no"] == no:
                return c
        return None

    # ---------- 从学习素材自动填充工作台 ----------
    def populate_from_materials(self, project_id: int, book_id: int | None, planned: int = 12) -> dict[str, int]:
        mats = self.store.list_materials(book_id=book_id)
        counts = {"人物": 0, "伏笔": 0, "年表": 0}
        name_seen: set[str] = set()
        for m in mats:
            text = m["content"].strip()
            if m["kind"] == "人物" and counts["人物"] < 12:
                mm = re.match(r"^([\u4e00-\u9fa5A-Za-z·]{2,4})", text)
                name = re.split(r"[是的在与把被为有和及，,、]", mm.group(1) if mm else text[:4])[0]
                if len(name) < 2 or name in name_seen:
                    continue
                name_seen.add(name)
                self.add("characters", {
                    "project_id": project_id, "name": name,
                    "role": text[:28], "relation": "、".join(m["tags"][:2]) or "待补充",
                    "note": text[:80],
                })
                counts["人物"] += 1
            elif m["kind"] in ("悬念", "伏笔") and counts["伏笔"] < 10:
                # 按规划章节数把伏笔均匀铺开；允许回收章超出当前写作章数（后续规划）
                planted = 2 + counts["伏笔"] * max(1, planned // 10)
                self.add("foreshadows", {
                    "project_id": project_id, "content": text[:90],
                    "planted": planted,
                    "planned_recover": planted + max(3, planned // 3),
                    "status": "待回收",
                })
                counts["伏笔"] += 1
            elif m["kind"] in ("情节", "场景", "设定") and counts["年表"] < 8:
                self.add("timeline", {
                    "project_id": project_id,
                    "label": f"事件 {counts['年表'] + 1}",
                    "event": text[:90],
                })
                counts["年表"] += 1
        return counts

    # ---------- 总览统计 ----------
    def overview(self, project_id: int | None = None) -> dict[str, Any]:
        p = self.get_project(project_id) if project_id else self.latest_project()
        if not p:
            return {"has_project": False}
        pid = p["id"]
        chapters = self.list("chapters", pid)
        planned = p["planned_chapters"] or len(chapters) or 12
        drafted = [c for c in chapters if c["status"] != "未开始"]
        revised = [c for c in chapters if c["status"] in ("已修订", "已定稿")]
        final = [c for c in chapters if c["status"] == "已定稿"]
        total_words = sum(c["words"] for c in drafted)
        fores = self.list("foreshadows", pid)
        pending_fores = [f for f in fores if f["status"] == "待回收"]
        check = self.list("checklist", pid)
        done_check = [c for c in check if c["status"] == "已完成"]
        sched = self.list("schedule", pid)
        sched = sched[-1] if sched else None

        eta = "待估算"
        if sched and sched.get("publish_date") and drafted:
            try:
                base = datetime.strptime(sched["publish_date"], "%Y-%m-%d")
                d = base + timedelta(days=7 * max(0, planned - len(drafted)))
                eta = f"{d.year}年{d.month}月"
            except Exception:
                pass

        return {
            "has_project": True,
            "project": p,
            "stats": {
                "已起草": len(drafted), "已修订": len(revised), "已定稿": len(final),
                "伏笔待回收": len(pending_fores),
                "伏笔已推进": len(fores) - len(pending_fores),
            },
            "progress": round(100 * len(drafted) / max(1, planned)),
            "planned": planned,
            "volumes": p["volumes"],
            "total_words": total_words,
            "avg_words": round(total_words / max(1, len(drafted))),
            "eta": eta,
            "characters": self.list("characters", pid),
            "foreshadows": fores,
            "timeline": self.list("timeline", pid),
            "checklist": check,
            "check_progress": round(100 * len(done_check) / max(1, len(check))),
            "schedule": sched,
            "chapters": chapters,
        }
