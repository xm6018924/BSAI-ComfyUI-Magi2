# -*- coding: utf-8 -*-
"""对 batch 成片做 ffprobe 元信息 + 逐秒平均亮度 + 抽帧。"""
import subprocess, sys, os, json

FF = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\ffmpeg_bins\ffprobe.exe"
FFM = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\ffmpeg_bins\ffmpeg.exe"
OUT = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\output\magi2"

def probe(path):
    cmd = [FF, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path]
    d = json.loads(subprocess.run(cmd, capture_output=True, text=True).stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    print(f"  分辨率: {v['width']}x{v['height']}")
    print(f"  帧数: {v.get('nb_frames')}  帧率: {v['r_frame_rate']}  时长: {float(d['format']['duration']):.2f}s")
    print(f"  视频码率: {int(v.get('bit_rate',0))/1e6:.1f} Mbps  大小: {int(d['format']['size'])/1e6:.2f} MB")
    print(f"  音轨: {'有 ' + a['codec_name'] if a else '无'}")

def brightness(path, seconds=10):
    print("  逐秒平均亮度(0-255):", end=" ")
    for t in range(seconds):
        cmd = [FFM, "-v", "error", "-ss", str(t), "-i", path, "-frames:v", "1",
               "-vf", "scale=64:64,format=gray", "-f", "rawvideo", "-"]
        raw = subprocess.run(cmd, capture_output=True).stdout
        if raw:
            print(f"{t}s={sum(raw)/len(raw):.0f}", end="  ")
    print()

def frames(path, name):
    d = os.path.join(OUT, f"frames_{name}")
    os.makedirs(d, exist_ok=True)
    for t in [0.5, 3.0, 6.0, 9.0]:
        subprocess.run([FFM, "-v", "error", "-y", "-ss", str(t), "-i", path,
                        "-frames:v", "1", "-q:v", "2", os.path.join(d, f"t{t}.jpg")], capture_output=True)
    print(f"  抽帧目录: {d}")

for f in sys.argv[1:]:
    p = f if os.path.isabs(f) else os.path.join(OUT, f)
    print(f"\n=== {os.path.basename(p)} ===")
    probe(p)
    brightness(p)
    frames(p, os.path.splitext(os.path.basename(p))[0])
