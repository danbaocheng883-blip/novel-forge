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


class Api:
    """暴露给界面 JS 的少量原生能力（保留接口，当前前端走 HTTP）。"""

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
