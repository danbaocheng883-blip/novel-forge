from __future__ import annotations

import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import autowrite
from .config import Config
from .llm import LocalLLM
from .mining import NovelMiner
from .reader import read_text
from .retrieval import format_materials, retrieve_materials
from .store import Store
from .studio import Studio

_STATIC = Path(__file__).parent / "static"
_ENGINE: NovelMiner | None = None
_ENGINE_LOCK = threading.Lock()


def engine() -> NovelMiner:
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None:
            _ENGINE = NovelMiner(Config.from_env())
        return _ENGINE


def _status() -> dict[str, Any]:
    cfg = Config.from_env()
    llm = LocalLLM(cfg)
    store = Store(cfg)
    return {
        "model": llm.model_path,
        "model_ready": llm.is_ready(),
        "data_dir": str(cfg.data_dir),
        "books": len(store.list_books()),
        "materials": len(store.list_materials()),
        "works": len(store.list_works()),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "NovelForge/0.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{self.address_string()}] {fmt % args}")

    def _send(self, code: int, body: str, content_type: str = "application/json; charset=utf-8") -> None:
        raw = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _json(self, data: Any, code: int = 200) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False))

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise ValueError("请求不是合法 JSON") from exc
        if not isinstance(data, dict):
            raise ValueError("请求 JSON 必须是对象")
        return data

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        try:
            if path in ("/", "/index.html"):
                self._send(200, (_STATIC / "index.html").read_text(encoding="utf-8"), "text/html; charset=utf-8")
            elif path == "/api/status":
                self._json(_status())
            elif path == "/api/books":
                self._json(engine().store.list_books())
            elif path == "/api/materials":
                self._json(
                    engine().store.list_materials(
                        kind=(query.get("kind") or [None])[0],
                        book_id=int(query["book_id"][0]) if query.get("book_id") else None,
                    )[: int((query.get("limit") or ["300"])[0])]
                )
            elif path == "/api/works":
                self._json(engine().store.list_works(kind=(query.get("kind") or [None])[0]))
            elif path == "/api/work":
                work_id = int(query.get("id", ["0"])[0])
                work = engine().store.get_work(work_id)
                self._json(work if work else {"error": "作品不存在"}, 200 if work else 404)
            elif path == "/api/studio/overview":
                pid = int(query["project_id"][0]) if query.get("project_id") else None
                self._json(Studio(engine().store).overview(pid))
            elif path == "/api/studio/list":
                table = (query.get("table") or ["chapters"])[0]
                pid = int(query["project_id"][0]) if query.get("project_id") else None
                self._json(Studio(engine().store).list(table, pid))
            elif path == "/api/autowrite/status":
                self._json(autowrite.status())
            else:
                self._json({"error": "未找到接口"}, 404)
        except Exception as exc:
            self._json({"error": str(exc)}, 500)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            body = self._body()
            e = engine()

            if path == "/api/books/import":
                if body.get("text"):
                    text = str(body["text"])
                    source = None
                else:
                    fp = str(body.get("file_path") or "")
                    if not fp:
                        raise ValueError("请提供文件路径或文本内容")
                    text = read_text(fp)
                    source = str(Path(fp).resolve())
                title = str(body.get("title") or Path(source or "粘贴文本").stem)
                book_id = e.store.import_book(title, text, source)
                self._json({"book_id": book_id, "title": title, "chars": len(text)})

            elif path == "/api/books/delete":
                e.store.delete_book(int(body["book_id"]))
                self._json({"ok": True})

            elif path == "/api/works/delete":
                e.store.delete_work(int(body["work_id"]))
                self._json({"ok": True})

            elif path == "/api/learn":
                with _ENGINE_LOCK:
                    result = e.learn_book(int(body["book_id"]), max_chunks=body.get("max_chunks"))
                self._json(result)

            elif path == "/api/read":
                # 一步到位：粘贴/文件文本 → 导入 → 自动阅读理解 → 返回札记
                if body.get("text") not in (None, ""):
                    text = str(body["text"])
                    source = None
                else:
                    fp = str(body.get("file_path") or "")
                    if not fp:
                        raise ValueError("请粘贴文本或提供文件路径")
                    text = read_text(fp)
                    source = str(Path(fp).resolve())
                if not text.strip():
                    raise ValueError("文本为空，没有可阅读的内容")
                title = str(body.get("title") or "").strip() or (
                    Path(source).stem if source else f"粘贴文本-{len(text)}字"
                )
                book_id = e.store.import_book(title, text, source)
                with _ENGINE_LOCK:
                    result = e.learn_book(book_id, max_chunks=body.get("max_chunks"))
                result.update({"book_id": book_id, "title": title, "chars": len(text)})
                self._json(result)

            elif path == "/api/materials":
                mid = e.store.add_material(
                    str(body.get("kind") or "设定"),
                    str(body.get("content") or ""),
                    book_id=body.get("book_id"),
                    tags=body.get("tags") or [],
                    source="手动添加",
                )
                self._json({"id": mid})

            elif path == "/api/materials/delete":
                # 素材删除按 id 直接操作数据库，保持界面简洁
                with e.store.connect() as conn:
                    conn.execute("DELETE FROM materials WHERE id=?", (int(body["id"]),))
                self._json({"ok": True})

            elif path == "/api/outline":
                query = " ".join(str(body.get(k, "")) for k in ("title", "idea", "genre"))
                mats = retrieve_materials(
                    e.store, query, limit=12, book_id=body.get("book_id"), material_ids=body.get("material_ids")
                )
                text = e.make_outline(
                    str(body.get("title") or "未命名作品"),
                    str(body.get("idea") or ""),
                    str(body.get("genre") or ""),
                    int(body.get("chapters") or 12),
                    mats,
                )
                work_id = None
                if body.get("save", True):
                    work_id = e.store.add_work(str(body.get("title") or "未命名作品"), "大纲", text)
                self._json({"text": text, "work_id": work_id, "materials": len(mats)})

            elif path == "/api/chapter":
                query = " ".join(
                    str(body.get(k, "")) for k in ("title", "chapter_title", "goal", "extra")
                )
                mats = retrieve_materials(
                    e.store, query, limit=10, book_id=body.get("book_id"), material_ids=body.get("material_ids")
                )
                text = e.write_chapter(
                    str(body.get("title") or "未命名作品"),
                    int(body.get("chapter_no") or 1),
                    str(body.get("chapter_title") or "开端"),
                    str(body.get("goal") or ""),
                    str(body.get("extra") or ""),
                    int(body.get("words") or 1500),
                    mats,
                )
                work_id = None
                if body.get("save", True):
                    work_id = e.store.add_work(
                        f"{body.get('title') or '未命名作品'} 第{body.get('chapter_no') or 1}章", "正文", text
                    )
                self._json({"text": text, "work_id": work_id, "materials": len(mats)})

            elif path == "/api/export":
                p = e.store.export_work(int(body["work_id"]))
                self._json({"path": str(p)})

            elif path == "/api/studio/project":
                s = Studio(e.store)
                pid = body.get("id")
                if pid:
                    s.update("projects", int(pid), body)
                    out = s.get_project(int(pid))
                else:
                    new_id = s.ensure_project(
                        str(body.get("title") or "未命名作品"),
                        subtitle=str(body.get("subtitle") or ""),
                        idea=str(body.get("idea") or ""),
                        genre=str(body.get("genre") or ""),
                        volumes=int(body.get("volumes") or 1),
                        planned_chapters=int(body.get("planned_chapters") or 12),
                        book_id=body.get("book_id"),
                    )
                    out = s.get_project(new_id)
                self._json(out or {"error": "项目不存在"})

            elif path == "/api/studio/save":
                # 通用增删改：{table, action: add|update|delete, id, data:{...}}
                s = Studio(e.store)
                table = str(body.get("table") or "")
                action = str(body.get("action") or "add")
                data = dict(body.get("data") or {})
                if action == "add":
                    self._json({"id": s.add(table, data)})
                elif action == "update":
                    s.update(table, int(body["id"]), data)
                    self._json({"ok": True})
                elif action == "delete":
                    s.delete(table, int(body["id"]))
                    self._json({"ok": True})
                else:
                    raise ValueError("action 只能是 add / update / delete")

            elif path == "/api/studio/populate":
                s = Studio(e.store)
                counts = s.populate_from_materials(
                    int(body["project_id"]), body.get("book_id"),
                    planned=int(body.get("planned") or 12),
                )
                self._json({"counts": counts})

            elif path == "/api/autowrite/start":
                self._json(autowrite.start(body))

            elif path == "/api/autowrite/stop":
                self._json({"stopped": autowrite.stop(), "status": autowrite.status()})

            else:
                self._json({"error": "未找到接口"}, 404)
        except Exception as exc:
            self._json({"error": str(exc)}, 500)


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    if not (_STATIC / "index.html").exists():
        raise RuntimeError("找不到网页资源目录")
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    url = f"http://{host}:{port}/"
    print(f"小说工坊已启动：{url}")
    print("按 Ctrl+C 停止。所有数据只在本机处理。")
    if open_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        httpd.server_close()
