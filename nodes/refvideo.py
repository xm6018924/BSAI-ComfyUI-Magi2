# -*- coding: utf-8 -*-
"""
参考视频输入节点
================

magi2 preview 的能力声明是 `image_prompt_types_allowed: "TS"`
(见 WanGP/models/magi2/magi2_handler.py:81)，也就是 **文本 + 起始图**，
没有视频条件通道。refiner 的 video_prompt_type "V" 只吃自家 preview 的成片。

所以"拿原片当参考"在 magi2 上唯一能落地的形式是：从参考视频里抽一帧，
当作 image_start 传给 preview，让首帧构图 / 影调 / 主体朝向与原片对齐。
像素级运动迁移做不到，这里也不假装能做。

节点输出一个图片路径(STRING)，直接接 Batch 的 ref_video 或 Preview 的 image_start。
"""

import subprocess
from pathlib import Path

import folder_paths

from .bridge import find_wangp


def find_ffmpeg(wangp):
    """优先用 WanGP 自带的 ffmpeg，找不到就退回 PATH 上的。"""
    try:
        base = Path(wangp)
    except Exception:
        base = None
    if base is not None:
        for exe in ("ffmpeg.exe", "ffmpeg"):
            p = base / "ffmpeg_bins" / exe
            if p.is_file():
                return str(p)
    return "ffmpeg"


def grab_frame(video, dst, time_sec=0.0, wangp=None):
    """把 video 在 time_sec 处的一帧抽成 dst(png)。返回 dst 或抛异常。"""
    video = Path(str(video)).expanduser()
    if not video.is_file():
        raise RuntimeError(f"参考视频不存在: {video}")

    dst = Path(str(dst))
    dst.parent.mkdir(parents=True, exist_ok=True)

    ff = find_ffmpeg(wangp)
    t = float(time_sec or 0.0)
    cmd = [ff, "-y", "-hide_banner", "-loglevel", "error"]
    if t > 0:
        # 放在 -i 前面是快速定位(关键帧级)，够用且快
        cmd += ["-ss", f"{t:.3f}"]
    cmd += ["-i", str(video), "-frames:v", "1", "-q:v", "2", str(dst)]

    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if r.returncode != 0 or not dst.is_file():
        raise RuntimeError(f"抽帧失败: {r.stderr.strip()[-400:] or r.returncode}")
    return dst


class Magi2RefVideo:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "video": ("STRING", {"default": "",
                                     "tooltip": "参考视频(原片)完整路径, 例如 xxx.mp4"}),
                "time_sec": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 3600.0, "step": 0.1,
                                       "tooltip": "抽哪一帧当起始图, 0 = 第一帧"}),
                "wanGP_dir": ("STRING", {"default": "", "tooltip": "留空自动探测(只为找 ffmpeg)"}),
            },
            "optional": {
                "out_name": ("STRING", {"default": "", "tooltip": "输出文件名(不含扩展名), 留空自动"}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("frame_path", "note")
    FUNCTION = "run"
    CATEGORY = "BSAI/Magi2"
    # 中间节点默认不会被单独执行(ComfyUI 的 "Prompt has no outputs"),
    # 标成 OUTPUT_NODE 后可以脱机先抽好帧、看提示, 再接给 Batch
    OUTPUT_NODE = True

    def run(self, video, time_sec=0.0, wanGP_dir="", out_name=""):
        video = (video or "").strip().strip('"')
        if not video:
            raise RuntimeError("没填参考视频路径")

        wangp = find_wangp(wanGP_dir)
        stem = (out_name or Path(video).stem).strip() or "ref"
        stem = "".join(c for c in stem if c not in '\\/:*?"<>|').strip("._")[:60] or "ref"
        tag = f"{stem}_{float(time_sec):.1f}s".replace(".", "_")
        dst = Path(folder_paths.get_input_directory()) / "magi2_ref" / f"{tag}.png"

        p = grab_frame(video, dst, time_sec=time_sec, wangp=wangp)
        note = (
            f"已抽帧: {p}\n"
            f"用法: 接到 Batch 节点的 ref_video, 或 Preview 的 image_start。\n"
            f"说明: magi2 preview 只接受文本+起始图(TS), 没有视频条件通道; "
            f"这一帧只保证首帧构图/影调与原片对齐, 不做运动迁移。"
        )
        print(f"[Magi2] 参考帧 -> {p}")
        return {"ui": {"text": [note]}, "result": (str(p), note)}


__all__ = ["Magi2RefVideo", "grab_frame", "find_ffmpeg"]
