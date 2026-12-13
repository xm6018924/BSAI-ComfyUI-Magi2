# -*- coding: utf-8 -*-
"""
把分镜 11–19 的 S01/S02 块拼回原设计时长，再串成 165s 全片。

  15s 稿（11/18/19）：S01 取 0–10s + S02 取 0–5s
  20s 稿（12–17）  ：S01 取 0–10s + S02 取 0–10s

为什么裁：单块固定 10s（249 帧 @25fps），15s 稿的 S02 后 5s 是多出来的。
输出目录：output\magi2\成片_分镜11-19\<日期>\
"""
import json
import subprocess
import sys
import time
from pathlib import Path

OUT = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\output\magi2")
FF_DIR = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\ffmpeg_bins")
FF = str(FF_DIR / "ffmpeg.exe")
FFP = str(FF_DIR / "ffprobe.exe")

STORY = {
    11: ("总部大厅_考核之约", 15),
    12: ("考核场_八极对咏春上", 20),
    13: ("考核场_八极对咏春下", 20),
    14: ("考核场_短刀对钢管上", 20),
    15: ("考核场_短刀对钢管下", 20),
    16: ("考核场_一对多终局上", 20),
    17: ("考核场_一对多终局下", 20),
    18: ("总部大厅_赶狗回府", 15),
    19: ("城市街道_小白折返", 15),
}


def probe(p):
    r = subprocess.run([FFP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except Exception:
        return 0.0


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if r.returncode != 0:
        print("[FAIL]", " ".join(cmd[-3:]), r.stderr[-500:], flush=True)
        return False
    return True


def norm(nn, part, keep, tmpdir):
    src = [p for p in sorted(OUT.glob(f"batch_{nn}_{part}_*.mp4")) if "__dg" not in p.name]
    if not src:
        print(f"[MISS] {nn}_{part}", flush=True)
        return None
    dst = tmpdir / f"_{nn}_{part}.mp4"
    cmd = [FF, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src[0]), "-t", f"{keep:g}",
           "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-r", "25",
           "-movflags", "+faststart", str(dst)]
    return dst if run(cmd) else None


def concat(parts, dst):
    lst = dst.with_suffix(".txt")
    lst.write_text("\n".join(f"file '{p.as_posix()}'" for p in parts), encoding="utf-8")
    ok = run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
              "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(dst)])
    lst.unlink(missing_ok=True)
    return dst if ok else None


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    stamp = time.strftime("%Y%m%d")
    dst_dir = OUT / f"成片_分镜11-19_{stamp}"
    dst_dir.mkdir(parents=True, exist_ok=True)
    tmpdir = dst_dir / "_tmp"
    tmpdir.mkdir(exist_ok=True)

    done = []
    for n, (name, total) in STORY.items():
        nn = f"ST{n:02d}"
        if only and only not in (nn, str(n)):
            continue
        a = norm(nn, "S01", 10.0, tmpdir)
        b = norm(nn, "S02", total - 10.0, tmpdir)
        if not (a and b):
            print(f"[SKIP] {nn} 块不全", flush=True)
            continue
        dst = dst_dir / f"分镜{n}_{name}_{total}s.mp4"
        if concat([a, b], dst):
            print(f"[OK] {dst.name}  {probe(dst):.2f}s", flush=True)
            done.append(dst)

    if not only and len(done) == len(STORY):
        full = dst_dir / "分镜11-19_全片_165s.mp4"
        if concat(done, full):
            print(f"[OK] {full.name}  {probe(full):.2f}s", flush=True)

    print(f"[DONE] {len(done)}/{len(STORY)} 份分镜 -> {dst_dir}", flush=True)


if __name__ == "__main__":
    main()
