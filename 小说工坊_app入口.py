#!/usr/bin/env python3
"""小说工坊独立 App 入口（由 .app 双击调用）。

设置好离线环境与依赖路径，启动原生窗口。所有数据只在本机处理。
"""
import os
import sys
from pathlib import Path

# App 包内的根目录：.app/Contents/Resources/novel-forge
ROOT = Path(__file__).resolve().parent
if not (ROOT / "src").exists():
    # 直接运行时的兜底：脚本就在项目根目录
    ROOT = Path(__file__).resolve().parent

PYTHON_FALLBACK = "/Users/shanbaocheng/.dsh/pythons/py312rs/bin/python3.12"
EXTRA_SITE = "/Users/shanbaocheng/offline-llm/venv/lib/python3.12/site-packages"
MODEL = "/Users/shanbaocheng/offline-llm/models/Qwen3-8B-4bit"
DEPS = ROOT / ".deps"


def main() -> None:
    os.environ.setdefault("NOVEL_FORGE_MODEL", MODEL)
    os.environ.setdefault("NOVEL_FORGE_DATA", str(Path.home() / ".novel-forge"))

    # 关键：Python 已在运行，改 PYTHONPATH 环境变量不会重建 sys.path，
    # 必须直接插入到 sys.path 才能 import 到 App 包内的模块。
    py_path = [str(ROOT / "src"), str(DEPS)]
    if Path(EXTRA_SITE).is_dir():
        py_path.append(EXTRA_SITE)
    for p in reversed(py_path):
        if p not in sys.path:
            sys.path.insert(0, p)

    from novel_forge.desktop import main as desktop_main

    desktop_main()


if __name__ == "__main__":
    main()
