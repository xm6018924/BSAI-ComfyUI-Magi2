# -*- coding: utf-8 -*-
"""
把 10 个分镜的 20 个 10 秒块拼回原设计:
  分镜 XX = A(0-10s 全用) + B(只取 0-5s)  -> 15 秒
  10 个分镜再串成 150 秒成片

为什么 B 要裁: preview/refiner 单次固定 10 秒(125/249 帧), 分镜是 15 秒,
所以 B 块渲出来的后 5 秒是"多出来的", 必须丢掉。
"""

import os
import subprocess
import sys
from pathlib import Path

_PLUGIN = Path(__file__).resolve().parent
_COMFY = _PLUGIN.parent.parent
_ROOT = _COMFY.parent
OUT = _COMFY / "output" / "magi2"
_wangp = os.environ.get("WANGP_HOME") or str(_ROOT / "WanGP")
FF_DIR = Path(_wangp) / "ffmpeg_bins"
FF = str(FF_DIR / "ffmpeg.exe")

ENC = ["-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
       "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-r", "25", "-movflags", "+faststart"]


def run(cmd, label):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if r.returncode != 0:
        print(f"[FAIL] {label}\n{r.stderr[-800:]}")
        return False
    return True


def probe_dur(p):
    r = subprocess.run([str(FF_DIR / "ffprobe.exe"), "-v", "error", "-show_entries",
                        "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except Exception:
        return 0.0


def segment(nn, part, keep=None):
    # 直接用精修原片(低起始噪声版), 不再走 __dg 后处理:
    # __dg 的 minterpolate(mci) 会把细长结构(白丝袜腿)插成 3-4 重残影, 已是叠影主要来源。
    src = [p for p in sorted(OUT.glob(f"batch_{nn}_{part}_*.mp4")) if "__dg" not in p.name]
    if not src:
        src = sorted(OUT.glob(f"batch_{nn}_{part}_*__dg.mp4"))
    if not src:
        print(f"[MISS] {nn}_{part}")
        return None
    src = src[0]
    dst = OUT / f"_{nn}_{part}_norm.mp4"
    cmd = [FF, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src)]
    if keep:
        cmd += ["-t", f"{keep:g}"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-r", "25",
            "-movflags", "+faststart", str(dst)]
    if not run(cmd, f"norm {nn}_{part}"):
        return None
    return dst


def concat(parts, dst, label):
    lst = dst.with_suffix(".txt")
    lst.write_text("\n".join(f"file '{p.as_posix()}'" for p in parts), encoding="utf-8")
    cmd = [FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
           "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(dst)]
    if not run(cmd, label):
        return None
    return dst


def main():
    if not Path(FF).is_file():
        sys.exit(f"找不到 ffmpeg: {FF}")
    only = sys.argv[1] if len(sys.argv) > 1 else ""

    storyboards = []
    for i in range(1, 11):
        nn = f"ST{i:02d}"
        if only and only != nn:
            continue
        a = segment(nn, "A")
        b = segment(nn, "B", keep=5.0)
        if not (a and b):
            continue
        dst = OUT / f"storyboard{i:02d}_15s.mp4"
        if concat([a, b], dst, f"{nn} -> 15s"):
            print(f"[OK] {dst.name}  {probe_dur(dst):.2f}s")
            storyboards.append(dst)

    if not only and len(storyboards) == 10:
        final = OUT / "storyboard10_full_150s.mp4"
        if concat(storyboards, final, "10 分镜 -> 150s"):
            print(f"[OK] {final.name}  {probe_dur(final):.2f}s")


if __name__ == "__main__":
    main()
