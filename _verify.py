import subprocess, json
import numpy as np

FF = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\ffmpeg_bins\ffmpeg.exe"
FP = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\ffmpeg_bins\ffprobe.exe"
V = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\output\magi2\magi2_story_00001_.mp4"

p = subprocess.run([FP, "-v", "error", "-show_entries",
                    "stream=codec_type,codec_name,width,height,nb_frames,r_frame_rate",
                    "-show_entries", "format=duration,size,bit_rate",
                    "-of", "json", V], capture_output=True, text=True)
info = json.loads(p.stdout)
print("=== 成片参数 ===")
for s in info["streams"]:
    if s["codec_type"] == "video":
        print(f"  视频: {s['codec_name']} {s['width']}x{s['height']} {s['r_frame_rate']} fps  帧数={s.get('nb_frames')}")
    else:
        print(f"  音频: {s['codec_name']}  帧数={s.get('nb_frames')}")
f = info["format"]
print(f"  时长: {float(f['duration']):.2f}s   体积: {int(f['size'])/1024/1024:.2f} MB   码率: {int(f['bit_rate'])/1000:.0f} kbps")

print("\n=== 逐秒画面亮度 ===")
for t in (0.3, 1, 2, 3, 4, 5, 6, 7, 8, 9):
    r = subprocess.run([FF, "-v", "error", "-ss", str(t), "-i", V, "-frames:v", "1",
                        "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
    a = np.frombuffer(r.stdout, dtype=np.uint8)
    if a.size == 0:
        print(f"  t={t}s 读取失败")
        continue
    print(f"  t={t:>3}s  亮度={a.mean():6.2f}/255  峰值={a.max():3d}  标准差={a.std():5.2f}")

# 导出预览帧
import os
OUT = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\output\magi2\frames_story"
os.makedirs(OUT, exist_ok=True)
for t in (0.5, 2, 4, 6, 8, 9.5):
    dst = os.path.join(OUT, f"t{t:.1f}.jpg")
    subprocess.run([FF, "-y", "-v", "error", "-ss", str(t), "-i", V,
                    "-frames:v", "1", "-q:v", "2", dst], capture_output=True)
    print(f"  导出 {dst}  {os.path.getsize(dst)//1024} KB")
