#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
APP_NAME="小说工坊"
APP="$ROOT/$APP_NAME.app"
PY="/Users/shanbaocheng/.dsh/pythons/py312rs/bin/python3.12"
[ -x "$PY" ] || PY="$(command -v python3)"

echo "打包独立 App：$APP"

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

# 启动器：双击 .app 时 macOS 实际执行的原生可执行文件
cat > "$APP/Contents/MacOS/launcher" <<EOF
#!/bin/bash
export NOVEL_FORGE_MODEL="\${NOVEL_FORGE_MODEL:-/Users/shanbaocheng/offline-llm/models/Qwen3-8B-4bit}"
exec "$PY" "\$(dirname "\$0")/../Resources/小说工坊_app入口.py" "\$@"
EOF
chmod +x "$APP/Contents/MacOS/launcher"

# Info.plist
cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>$APP_NAME</string>
  <key>CFBundleDisplayName</key><string>$APP_NAME</string>
  <key>CFBundleExecutable</key><string>launcher</string>
  <key>CFBundleIdentifier</key><string>local.novelforge.desktop</string>
  <key>CFBundleVersion</key><string>1.0</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>LSUIElement</key><false/>
  <key>CFBundleIconFile</key><string>AppIcon.icns</string>
</dict>
</plist>
EOF

# App 图标（项目自带的专属图标，由 生成图标.py 生成）
ICON_SRC="$ROOT/AppIcon.icns"
if [ -f "$ICON_SRC" ]; then
  cp "$ICON_SRC" "$APP/Contents/Resources/AppIcon.icns"
else
  ICON_FALLBACK="/System/Library/CoreServices/CoreTypes.bundle/Contents/Resources/ARDocument.icns"
  [ -f "$ICON_FALLBACK" ] && cp "$ICON_FALLBACK" "$APP/Contents/Resources/AppIcon.icns"
fi

# 拷贝运行所需资源（源码、依赖、入口、示例）
cp "$ROOT/小说工坊_app入口.py" "$APP/Contents/Resources/"
cp -R "$ROOT/src" "$APP/Contents/Resources/"
if [ -d "$ROOT/.deps" ]; then
  cp -R "$ROOT/.deps" "$APP/Contents/Resources/"
fi
if [ -d "$ROOT/examples" ]; then
  cp -R "$ROOT/examples" "$APP/Contents/Resources/"
fi

# 若已安装到 /Applications，同步过去（ditto 覆盖内容，不删目录）
INSTALLED="/Applications/$APP_NAME.app"
if [ -d "$INSTALLED" ]; then
  ditto "$APP" "$INSTALLED" && echo "已同步到：${INSTALLED} （重启 App 后生效）"
fi

# 桌面那份是真实 App 包（不能是符号链接，否则 macOS 报"已损坏或不完整"），一并同步
DESKTOP_APP="$HOME/Desktop/$APP_NAME.app"
if [ -d "$DESKTOP_APP" ] && [ ! -L "$DESKTOP_APP" ]; then
  ditto "$APP" "$DESKTOP_APP" && echo "已同步到桌面：${DESKTOP_APP}"
fi

# 刷新 LaunchServices 注册：改过 Info.plist 后系统可能仍用旧缓存，导致双击报"已损坏"
LSREG="/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
if [ -x "$LSREG" ]; then
  "$LSREG" -f "$APP" 2>/dev/null || true
  if [ -d "$INSTALLED" ]; then "$LSREG" -f "$INSTALLED" 2>/dev/null || true; fi
  if [ -d "$DESKTOP_APP" ] && [ ! -L "$DESKTOP_APP" ]; then "$LSREG" -f "$DESKTOP_APP" 2>/dev/null || true; fi
fi

echo "完成：$APP"
echo "双击即可打开独立窗口。"
