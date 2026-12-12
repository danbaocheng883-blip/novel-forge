#!/usr/bin/env python3
"""生成小说工坊专属 App 图标（纯 Pillow 绘制，无外部素材、无联网）。

输出：
  AppIcon.icns          macOS 图标包，供 打包App.sh 使用
  AppIcon_预览.png      1024×1024 预览图
  AppIcon.iconset/      iconutil 所需的多尺寸 PNG（生成后保留，便于改图重跑）
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
N = 1024
S = 4  # 4× 超采样抗锯齿

BG = "#1E2A47"
PAGE = "#FBF6EA"
PAGE_EDGE = "#CFC6AE"
SPINE = "#D8CFB8"
TEXT_LINE = "#AEB8CC"
GOLD = "#E9B25A"
DARK = "#141E36"


def px(x: float, y: float) -> tuple[int, int]:
    return (round(x * S), round(y * S))


def rounded(draw: ImageDraw.ImageDraw, box, r, fill, outline=None, width=1):
    draw.rounded_rectangle(
        [box[0] * S, box[1] * S, box[2] * S, box[3] * S],
        radius=r * S, fill=fill, outline=outline, width=max(1, round(width * S)),
    )


def poly(draw: ImageDraw.ImageDraw, pts, fill):
    draw.polygon([px(x, y) for x, y in pts], fill=fill)


def line(draw: ImageDraw.ImageDraw, pts, fill, width):
    draw.line([px(x, y) for x, y in pts], fill=fill, width=round(width * S), joint="curve")
    r = width * S / 2
    for x, y in (pts[0], pts[-1]):
        cx, cy = px(x, y)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)


def dot(draw: ImageDraw.ImageDraw, x, y, r, fill):
    cx, cy = px(x, y)
    rr = r * S
    draw.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=fill)


def star(draw: ImageDraw.ImageDraw, x, y, r, fill):
    poly(draw, [(x, y - r), (x + r * 0.28, y - r * 0.28), (x + r, y),
                (x + r * 0.28, y + r * 0.28), (x, y + r),
                (x - r * 0.28, y + r * 0.28), (x - r, y),
                (x - r * 0.28, y - r * 0.28)], fill)


def draw_icon() -> Image.Image:
    img = Image.new("RGB", (N * S, N * S), BG)
    d = ImageDraw.Draw(img)

    # 底：macOS 风格圆角矩形
    rounded(d, (64, 64, 960, 896), 200, "#243357")
    rounded(d, (64, 64, 960, 896), 200, BG, outline="#3B4C75", width=3)

    # 装饰星点
    star(d, 292, 262, 20, GOLD)
    star(d, 806, 316, 13, "#6E7FA6")
    dot(d, 246, 336, 7, "#6E7FA6")

    # 书的厚度层（先画，再被页面覆盖，只露出底边）
    poly(d, [(236, 410), (512, 386), (512, 718), (236, 686)], PAGE_EDGE)
    poly(d, [(512, 386), (788, 410), (788, 686), (512, 718)], PAGE_EDGE)
    # 书页
    poly(d, [(236, 392), (512, 368), (512, 700), (236, 668)], PAGE)
    poly(d, [(512, 368), (788, 392), (788, 668), (512, 700)], PAGE)
    # 中缝
    line(d, [(512, 370), (512, 700)], SPINE, 7)

    # 页面文字线
    for i, y in enumerate((466, 516, 566, 616)):
        inset = i * 4
        line(d, [(288 + inset, y), (470, y - 6)], TEXT_LINE, 10)
        line(d, [(554, y - 6), (736 - inset, y)], TEXT_LINE, 10)

    # 斜置的笔：笔身、笔尾、笔尖
    line(d, [(742, 224), (612, 392)], GOLD, 46)
    line(d, [(742, 224), (724, 246)], DARK, 46)
    poly(d, [(612, 392), (592, 418), (630, 420)], DARK)
    dot(d, 592, 420, 7, GOLD)

    return img.resize((N, N), Image.LANCZOS)


def main() -> None:
    base = draw_icon()
    base.save(ROOT / "AppIcon_预览.png")
    iconset = ROOT / "AppIcon.iconset"
    iconset.mkdir(exist_ok=True)
    sizes = {
        "icon_16x16.png": 16, "icon_16x16@2x.png": 32,
        "icon_32x32.png": 32, "icon_32x32@2x.png": 64,
        "icon_128x128.png": 128, "icon_128x128@2x.png": 256,
        "icon_256x256.png": 256, "icon_256x256@2x.png": 512,
        "icon_512x512.png": 512, "icon_512x512@2x.png": 1024,
    }
    for name, size in sizes.items():
        base.resize((size, size), Image.LANCZOS).save(iconset / name)
    subprocess.run(
        ["iconutil", "-c", "icns", str(iconset), "-o", str(ROOT / "AppIcon.icns")],
        check=True,
    )
    print("已生成：", ROOT / "AppIcon.icns")


if __name__ == "__main__":
    main()
