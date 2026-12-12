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

# App 图标（用系统书本图标，无外部依赖）
ICON_SRC="/System/Library/CoreServices/CoreTypes.bundle/Contents/Resources/ARDocument.icns"
[ -f "$ICON_SRC" ] && cp "$ICON_SRC" "$APP/Contents/Resources/AppIcon.icns"

# 拷贝运行所需资源（源码、依赖、入口、示例）
cp "$ROOT/小说工坊_app入口.py" "$APP/Contents/Resources/"
cp -R "$ROOT/src" "$APP/Contents/Resources/"
if [ -d "$ROOT/.deps" ]; then
  cp -R "$ROOT/.deps" "$APP/Contents/Resources/"
fi
if [ -d "$ROOT/examples" ]; then
  cp -R "$ROOT/examples" "$APP/Contents/Resources/"
fi

echo "完成：$APP"
echo "双击即可打开独立窗口。"
