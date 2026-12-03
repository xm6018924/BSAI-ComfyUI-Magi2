import subprocess, sys
import numpy as np

FF = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\ffmpeg_bins\ffmpeg.exe"
OUT = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\output"

CASES = [
    ("4步(12:42)", OUT + r"\magi2\magi2_quicktest_00001_.mp4"),
    ("12步(13:18)", OUT + r"\magi2\magi2_verify12_00001_.mp4"),
    ("100步(10:20)", OUT + r"\2026-12-01-10h20m31s_seed42_A rainy neon street at night, cinematic, shallow d.mp4"),
]

def probe(path, t):
    p = subprocess.run(
        [FF, "-v", "error", "-ss", str(t), "-i", path,
         "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        capture_output=True)
    a = np.frombuffer(p.stdout, dtype=np.uint8)
    if a.size == 0:
        return None
    return float(a.mean()), int(a.max()), int(a.std()), a.size

for name, path in CASES:
    try:
        print(f"\n=== {name} ===")
        for t in (1, 3, 5, 7, 9):
            r = probe(path, t)
            if r is None:
                print(f"  t={t}s  读取失败")
            else:
                mean, mx, sd, n = r
                print(f"  t={t}s  平均亮度={mean:6.2f}/255  峰值={mx:3d}  标准差={sd:5.2f}  像素={n}")
    except Exception as e:
        print(f"  {name} 出错: {e}")
