"""桌面 App 入口：启动本地服务并打开原生窗口（非浏览器）。

由 .app 双击调用；也可以 `python -m novel_forge.desktop` 直接运行。
"""
from __future__ import annotations

import socket
import threading
from http.server import ThreadingHTTPServer

import webview

from .web import Handler
from .config import Config
from .llm import LocalLLM

HOST = "127.0.0.1"
WIDTH, HEIGHT = 1180, 820


def _free_port(preferred: int = 8765) -> int:
    """优先用固定端口，被占用时挑一个可用端口，避免多开冲突。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((HOST, preferred))
            return preferred
        except OSError:
            s.bind((HOST, 0))
            return s.getsockname()[1]


TEXT_EXT = (".txt", ".text", ".md", ".markdown", ".epub", ".html", ".htm", ".csv", ".json")


class Api:
    """暴露给界面 JS 的原生能力：文件对话框、系统剪贴板中的文件。"""

    def quit(self) -> None:
        try:
            webview.destroy_window()
        except Exception:
            pass

    def model_info(self) -> dict:
        cfg = Config.from_env()
        return {
            "model": str(cfg.model_path),
            "data": str(cfg.data_dir),
            "ready": LocalLLM(cfg).is_ready(),
        }

    def choose_files(self) -> list[str]:
        """打开 macOS 原生文件选择框，返回选中的文件路径列表。"""
        try:
            win = webview.active_window()
            if win is None:
                return []
            ftype = getattr(getattr(webview, "FileDialog", None), "OPEN", 10)
            files = win.create_file_dialog(
                ftype,
                allow_multiple=True,
                file_types=(
                    "Text files (*.txt;*.text;*.md;*.markdown;*.epub;*.html;*.htm;*.csv;*.json)",
                    "All files (*.*)",
                ),
            )
            return [str(f) for f in (files or [])]
        except Exception as exc:  # 对话框失败时前端会退回 <input type=file>
            return [f"__ERROR__{exc}"]

    def pasted_files(self) -> list[str]:
        """读取系统剪贴板里被复制的文件（在访达里 ⌘C 复制的 txt 等）。

        macOS 的 WKWebView 不会把「文件剪贴板」交给网页，所以这里借 AppKit
        直接读 NSPasteboard，让「复制文件 → 回到 App 按 ⌘V」真正可用。
        """
        try:
            from AppKit import NSPasteboard, NSFilenamesPboardType, NSURL
        except Exception:
            return []
        try:
            pb = NSPasteboard.generalPasteboard()
            paths: list[str] = []
            # 旧式：NSFilenamesPboardType 返回路径字符串数组
            try:
                plist = pb.propertyListForType_(NSFilenamesPboardType)
                if plist:
                    paths = [str(p) for p in plist]
            except Exception:
                pass
            # 新式：public.file-url，用 NSURL 读取
            if not paths:
                try:
                    from AppKit import NSPasteboardURLReadingFileURLsOnlyKey

                    urls = pb.readObjectsForClasses_options_(
                        [NSURL], {NSPasteboardURLReadingFileURLsOnlyKey: True}
                    )
                    if urls:
                        paths = [str(u.path()) for u in urls]
                except Exception:
                    pass
            return [p for p in paths if p.lower().endswith(TEXT_EXT)]
        except Exception:
            return []


def main() -> None:
    port = _free_port()
    httpd = ThreadingHTTPServer((HOST, port), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    url = f"http://{HOST}:{port}/"
    window = webview.create_window(
        "小说工坊 · 离线版",
        url,
        width=WIDTH,
        height=HEIGHT,
        min_size=(900, 620),
        resizable=True,
        js_api=Api(),
        background_color="#F7F4EE",
        confirm_close=False,
        text_select=True,
    )
    try:
        webview.start(gui="wkwebview", debug=False)
    finally:
        httpd.shutdown()
        httpd.server_close()


if __name__ == "__main__":
    main()
