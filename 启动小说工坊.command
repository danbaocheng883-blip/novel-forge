#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
PY_FALLBACK="/Users/shanbaocheng/.dsh/pythons/py312rs/bin/python3.12"
PY="${NOVEL_FORGE_PYTHON:-$PY_FALLBACK}"
if [ ! -x "$PY" ]; then
  PY="$(command -v python3 || true)"
fi
if [ -z "$PY" ]; then
  echo "未找到 Python 3。请安装 Python 3.11+（Apple Silicon 推荐 3.12）。"
  exit 1
fi

export NOVEL_FORGE_MODEL="${NOVEL_FORGE_MODEL:-/Users/shanbaocheng/offline-llm/models/Qwen3-8B-4bit}"
export NOVEL_FORGE_DATA="${NOVEL_FORGE_DATA:-$HOME/.novel-forge}"

EXTRA_SITE="/Users/shanbaocheng/offline-llm/venv/lib/python3.12/site-packages"
DEPS="$ROOT/.deps"
if [ -d "$EXTRA_SITE" ]; then
  PYTHONPATH="$ROOT/src:$DEPS:$EXTRA_SITE${PYTHONPATH:+:$PYTHONPATH}"
else
  PYTHONPATH="$ROOT/src:$DEPS${PYTHONPATH:+:$PYTHONPATH}"
fi
export PYTHONPATH

echo "启动小说工坊（离线）..."
echo "模型：$NOVEL_FORGE_MODEL"
echo "数据：$NOVEL_FORGE_DATA"
exec "$PY" -m novel_forge.cli serve --host 127.0.0.1 --port 8765 --open
