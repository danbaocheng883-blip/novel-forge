from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from .config import Config


SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    source_path TEXT,
    content TEXT NOT NULL,
    char_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS materials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER,
    kind TEXT NOT NULL,
    content TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '[]',
    source TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS works (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    kind TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


class Store:
    def __init__(self, config: Config):
        self.config = config
        config.ensure_dirs()
        self.path = config.db_path
        with self.connect() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _now() -> str:
        return datetime.now().isoformat(timespec="seconds")

    def import_book(self, title: str, content: str, source_path: str | None = None) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO books(title, source_path, content, char_count, created_at) VALUES(?,?,?,?,?)",
                (title, source_path, content, len(content), self._now()),
            )
            return int(cur.lastrowid)

    def list_books(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id,title,source_path,char_count,created_at FROM books ORDER BY id DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_book(self, book_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM books WHERE id=?", (book_id,)).fetchone()
            return dict(row) if row else None

    def delete_book(self, book_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM books WHERE id=?", (book_id,))
            conn.execute("DELETE FROM materials WHERE book_id=?", (book_id,))

    def add_material(
        self, kind: str, content: str, book_id: int | None = None,
        tags: list[str] | None = None, source: str | None = None
    ) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO materials(book_id,kind,content,tags,source,created_at) VALUES(?,?,?,?,?,?)",
                (book_id, kind, content.strip(), json.dumps(tags or [], ensure_ascii=False), source, self._now()),
            )
            return int(cur.lastrowid)

    def list_materials(self, kind: str | None = None, book_id: int | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM materials WHERE 1=1"
        args: list[Any] = []
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        if book_id:
            sql += " AND book_id=?"
            args.append(book_id)
        sql += " ORDER BY id DESC"
        with self.connect() as conn:
            rows = conn.execute(sql, args).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["tags"] = json.loads(d.get("tags") or "[]")
                out.append(d)
            return out

    def add_work(self, title: str, kind: str, content: str) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO works(title,kind,content,created_at) VALUES(?,?,?,?)",
                (title, kind, content.strip(), self._now()),
            )
            return int(cur.lastrowid)

    def list_works(self, kind: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT id,title,kind,length(content) AS size,created_at FROM works WHERE 1=1"
        args: list[Any] = []
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        sql += " ORDER BY id DESC"
        with self.connect() as conn:
            return [dict(r) for r in conn.execute(sql, args).fetchall()]

    def get_work(self, work_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM works WHERE id=?", (work_id,)).fetchone()
            return dict(row) if row else None

    def delete_work(self, work_id: int) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM works WHERE id=?", (work_id,))
            # chapters 表由 Studio 按需创建，全新库上可能还不存在
            has_chapters = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='chapters'"
            ).fetchone()
            if has_chapters:
                conn.execute("UPDATE chapters SET work_id=NULL WHERE work_id=?", (work_id,))

    def export_work(self, work_id: int) -> Path:
        work = self.get_work(work_id)
        if not work:
            raise ValueError(f"作品 {work_id} 不存在")
        safe = "".join(c for c in work["title"] if c not in '/\\:*?"<>|').strip() or "作品"
        path = self.config.export_dir / f"{safe}-{work['kind']}-{work_id}.md"
        header = f"# {work['title']}\n\n> 类型：{work['kind']}　导出时间：{work['created_at']}\n\n"
        path.write_text(header + work["content"] + "\n", encoding="utf-8")
        return path
