# -*- coding: utf-8 -*-
"""Magi-2 出片去叠影后处理。

原理: refiner 的 latent 时序插值让 63 个 latent 帧里 32 个是原帧(偶数位, 精确复制),
31 个是"相邻两帧各 50% 混合"(奇数位) —— 叠影全部长在奇数位帧上, 而且每个 latent 帧
被 VAE 解码成 4 个完全相同的像素帧(可用 md5 验证)。

做法: 1) 只保留偶数位 latent 的 4 帧组 -> 125 帧 12.5fps 干净序列;
      2) 在高分辨率(1904x1088)上做运动补偿插帧回到 25fps/249 帧。
输出 <原名>__dg.mp4, 不动原文件。
"""
import os
import subprocess
import sys
from pathlib import Path

# 相对定位：本文件位于 <Root>\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\tools
_PLUGIN = Path(__file__).resolve().parent.parent
_COMFY = _PLUGIN.parent.parent
_ROOT = _COMFY.parent
_wangp = os.environ.get("WANGP_HOME") or str(_ROOT / "WanGP")
FF = os.environ.get("BSAI_FFMPEG") or str(Path(_wangp) / "ffmpeg_bins" / "ffmpeg.exe")


def run(args):
    p = subprocess.run(args, capture_output=True, text=True, errors="replace")
    if p.returncode != 0:
        raise RuntimeError(p.stderr[-800:])


def deghost(src: Path) -> Path:
    out = src.with_name(src.stem + "__dg.mp4")
    tmp = src.with_name(src.stem + "__clean12.mp4")
    # 1) 丢插值帧组
    run([FF, "-y", "-v", "error", "-i", str(src),
         "-vf", r"select='eq(mod(floor(n/4)\,2)\,0)',setpts=N/12.5/TB",
         "-r", "12.5", "-an", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", str(tmp)])
    # 2) 高分辨率运动补偿插帧回 25fps (minterpolate 会少出 2 帧, 用 tpad 补满 249 帧/9.96s)
    run([FF, "-y", "-v", "error", "-i", str(tmp),
         "-vf", "minterpolate=fps=25:mi_mode=mci:mc_mode=obmc:me_mode=bilat:vsbmc=0,"
                "tpad=stop_mode=clone:stop_duration=0.2",
         "-frames:v", "249",
         "-an", "-c:v", "libx264", "-crf", "14", "-preset", "medium", "-pix_fmt", "yuv420p", str(out)])
    tmp.unlink(missing_ok=True)
    return out


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor
    files = [Path(a) for a in sys.argv[1:]]
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(deghost, s): s for s in files}
        for f in futs:
            s = futs[f]
            try:
                o = f.result()
                print(f"OK {s.name} -> {o.name} {o.stat().st_size/1e6:.1f}MB", flush=True)
            except Exception as e:
                print(f"FAIL {s.name}: {e}", flush=True)
