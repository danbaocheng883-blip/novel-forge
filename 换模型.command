#!/bin/bash
# 小说工坊：一键下载 / 切换本地模型（全程只写本机文件，App 仍完全离线运行）
set -uo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
MODELS="/Users/shanbaocheng/offline-llm/models"
APP="$ROOT/小说工坊.app"
PY="/Users/shanbaocheng/.dsh/pythons/py312rs/bin/python3.12"
[ -x "$PY" ] || PY="$(command -v python3)"

REPO="mlx-community/Qwen3-14B-4bit"
BASE="https://hf-mirror.com/$REPO/resolve/main"
TARGET="$MODELS/Qwen3-14B-4bit"
SMALL=(.gitattributes README.md added_tokens.json config.json merges.txt model.safetensors.index.json special_tokens_map.json tokenizer.json tokenizer_config.json vocab.json)
BIG=(model-00001-of-00002.safetensors model-00002-of-00002.safetensors)

say() { printf '\n=== %s ===\n' "$1"; }

fetch() {
  local f="$1" url="$BASE/$f" out="$TARGET/$f" want have
  want="$(curl -sIL --max-time 30 "$url" | tr -d '\r' | awk 'tolower($1)=="content-length:"{n=$2} END{print n}')"
  if [ -f "$out" ] && [ -n "${want:-}" ] && [ "$(stat -f%z "$out")" = "$want" ]; then
    echo "已有 $f ($((want/1024/1024)) MB)，跳过"
    return 0
  fi
  echo "下载 $f ..."
  curl -fL -C - --retry 5 --retry-delay 2 --max-time 3600 -o "$out" "$url" || {
    echo "下载失败：$f（可重新双击本脚本，会断点续传）"; return 1;
  }
}

download_model() {
  mkdir -p "$TARGET"
  say "下载 Qwen3-14B-4bit（约 8.3GB，8 段并发，可随时关窗口重跑续传）"
  for f in "${SMALL[@]}"; do fetch "$f" || return 1; done
  # 兼容旧版单连接留下的半截文件：转成第 1 段，避免从头再下
  for f in "${BIG[@]}"; do
    half="$TARGET/$f"
    p0="$TARGET/.$f.part0"
    if [ -f "$half" ] && [ ! -f "$p0" ]; then
      echo "复用已下载部分 → 第 1 段"
      mv "$half" "$p0"
    fi
  done
  for f in "${BIG[@]}"; do
    "$PY" "$ROOT/分段下载.py" "$BASE/$f" "$TARGET/$f" 8 || return 1
  done
  say "下载完成：$TARGET"
  du -sh "$TARGET"
}

switch_model() {
  local target="$1"
  if [ ! -f "$target/config.json" ]; then echo "不是有效的 MLX 模型目录：$target"; return 1; fi
  say "把默认模型切换为 $(basename "$target")"
  "$PY" - "$ROOT" "$target" <<'PYCODE'
import re, sys
from pathlib import Path
root, target = Path(sys.argv[1]), sys.argv[2]
pat = re.compile(r"/Users/shanbaocheng/offline-llm/models/[^\"'\s}]+")
files = [
    "src/novel_forge/config.py",
    "启动小说工坊.command",
    "打包App.sh",
    "小说工坊_app入口.py",
]
for rel in files:
    p = root / rel
    if not p.exists():
        continue
    s = p.read_text(encoding="utf-8")
    n = pat.sub(str(target), s)
    if n != s:
        p.write_text(n, encoding="utf-8")
        print("  已更新", rel)
PYCODE
  # .app 内是拷贝的副本，重新打包一次保证内外一致
  if [ -f "$ROOT/打包App.sh" ]; then bash "$ROOT/打包App.sh"; fi
  say "完成"
  echo "现在重新双击「小说工坊.app」（或重新运行启动脚本）即可用新模型。"
  echo "界面「关于/状态」里会显示当前模型路径。"
}

list_models() {
  say "已下载的本地模型"
  local i=0
  for d in "$MODELS"/*; do
    [ -f "$d/config.json" ] || continue
    i=$((i+1))
    printf '  %d) %-28s %s\n' "$i" "$(basename "$d")" "$(du -sh "$d" | cut -f1)"
  done
  [ "$i" -gt 0 ] || echo "  （暂无）"
}

case "${1:-}" in
  1|download|下载)
    download_model || exit 1
    switch_model "$TARGET"
    exit 0
    ;;
  switch|切换)
    switch_model "${2:-$TARGET}"
    exit 0
    ;;
esac

while true; do
  list_models
  echo
  echo "  1) 下载并切换到 Qwen3-14B-4bit（推荐，约 8.3GB）"
  echo "  2) 在已下载的模型之间切换"
  echo "  0) 退出"
  printf '\n请输入序号后回车：'
  read -r ans || exit 0
  case "$ans" in
    1) download_model && switch_model "$TARGET"; break ;;
    2)
      printf '输入模型目录名（如 Qwen3-8B-4bit）：'
      read -r name || exit 0
      [ -n "$name" ] && switch_model "$MODELS/$name"
      break ;;
    0|"") exit 0 ;;
    *) echo "输入无效" ;;
  esac
done
