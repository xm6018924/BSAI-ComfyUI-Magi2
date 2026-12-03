import subprocess
import numpy as np

FF = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\ffmpeg_bins\ffmpeg.exe"
V = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\outputs\2026-12-01-17h26m25s_seed42_Overall RequirementsCreate an 18-second, 169, 10.mp4"

print("=== preview 100步逐秒亮度 ===")
for t in (0.5, 2, 4, 6, 8, 9.5):
    p = subprocess.run([FF, "-v", "error", "-ss", str(t), "-i", V, "-frames:v", "1",
                        "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
    a = np.frombuffer(p.stdout, dtype=np.uint8)
    if a.size == 0:
        print(f"  t={t}s 读取失败")
        continue
    print(f"  t={t:>4}s  亮度均值={a.mean():6.2f}/255  峰值={a.max():3d}  标准差={a.std():5.2f}")
