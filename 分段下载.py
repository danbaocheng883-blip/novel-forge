#!/usr/bin/env python3
"""大文件并行分段下载（curl + HTTP Range），支持断点续传与大小校验。

用法：python3 分段下载.py <URL> <输出路径> [段数]
"""
from __future__ import annotations

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

CURL = "/usr/bin/curl"


def head_size(url: str) -> int:
    out = subprocess.run(
        [CURL, "-sIL", "--max-time", "30", url],
        capture_output=True, text=True, check=True,
    ).stdout
    sizes = [ln.split(":", 1)[1].strip() for ln in out.splitlines()
             if ln.lower().startswith("content-length:")]
    if not sizes:
        raise RuntimeError("无法获取文件大小（Content-Length 缺失）")
    return int(sizes[-1])


def part_path(out: Path, i: int) -> Path:
    return out.parent / f".{out.name}.part{i}"


def fetch_part(url: str, out: Path, i: int, start: int, end: int) -> tuple[int, str]:
    part = part_path(out, i)
    have = part.stat().st_size if part.exists() else 0
    want = end - start + 1
    if have == want:
        return i, "已有"
    if have > want:
        part.unlink()
        have = 0
    a, b = start + have, end
    # 续传必须追加：curl 的 -o 会覆盖已有文件，改用 stdout 追加写入分段
    cmd = [CURL, "-fL", "--retry", "3", "--retry-delay", "2",
           "--max-time", "7200", "-r", f"{a}-{b}", url]
    with part.open("ab") as sink:
        r = subprocess.run(cmd, stdout=sink, stderr=subprocess.PIPE)
    if r.returncode != 0:
        raise RuntimeError(f"第 {i} 段失败：{r.stderr.decode(errors='replace').strip()[-300:]}")
    got = part.stat().st_size
    if got != want:
        raise RuntimeError(f"第 {i} 段不完整：{got}/{want} 字节")
    return i, f"{(want / 1e6):.0f}MB"


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("用法：分段下载.py <URL> <输出路径> [段数]")
    url, out = sys.argv[1], Path(sys.argv[2])
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    out.parent.mkdir(parents=True, exist_ok=True)
    total = head_size(url)
    if out.exists() and out.stat().st_size == total:
        print(f"已完整：{out.name}（{total / 1e9:.2f} GB）")
        return
    if out.exists():
        out.unlink()  # 旧的半截单连接文件不再沿用，改由分段文件拼接

    seg = (total + n - 1) // n
    spans = []
    for i in range(n):
        a = i * seg
        if a >= total:
            break
        spans.append((i, a, min(a + seg - 1, total - 1)))

    print(f"{out.name}：{total / 1e9:.2f} GB，{len(spans)} 段并发", flush=True)
    with ThreadPoolExecutor(max_workers=len(spans)) as pool:
        futures = {pool.submit(fetch_part, url, out, i, a, b): i
                   for i, a, b in spans}
        for fut in as_completed(futures):
            i, msg = fut.result()
            print(f"  第 {i + 1}/{len(spans)} 段完成（{msg}）", flush=True)

    with out.open("wb") as w:
        for i, _, _ in spans:
            with part_path(out, i).open("rb") as r:
                while chunk := r.read(8 << 20):
                    w.write(chunk)
    if out.stat().st_size != total:
        raise RuntimeError(f"合并后大小不符：{out.stat().st_size}/{total}")
    for i, _, _ in spans:
        part_path(out, i).unlink(missing_ok=True)
    print(f"完成：{out.name}（{total / 1e9:.2f} GB）", flush=True)


if __name__ == "__main__":
    main()
