# -*- coding: utf-8 -*-
"""
参考图 / 参考视频输入节点
=========================

magi2 preview 的能力声明是 `image_prompt_types_allowed: "TS"`
(见 WanGP/models/magi2/magi2_handler.py:81)，也就是 **文本 + 起始图**，
没有视频条件通道。refiner 的 video_prompt_type "V" 只吃自家 preview 的成片。

所以"拿原片当参考"在 magi2 上唯一能落地的形式是：拿到一张起始帧，
传给 preview 的 image_start，让首帧构图 / 影调 / 主体朝向与原片对齐。
像素级运动迁移做不到，这里也不假装能做。

三种给法，优先级从高到低：
  1. ref_image  —— 点节点上的「加载图片」按钮直接上传，图片本身就是起始帧
  2. video      —— 点「加载视频」按钮上传原片，按 time_sec 抽一帧当起始帧
  3. 两者都空   —— 输出空字符串，Batch 收到空就当没接，不拦工作流

无论哪种来源，最终那一帧都会落到 ComfyUI/input/magi2_ref/ 下，
并通过 ui.images 回给前端，在节点上直接显示首帧预览。
"""

import shutil
import subprocess
from pathlib import Path

import folder_paths

from .bridge import find_wangp

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")

REF_SUBDIR = "magi2_ref"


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


def resolve_input_file(name):
    """把 'a.mp4' / 'sub/a.mp4' 解析成实际路径；已经是绝对路径就直接用。"""
    raw = str(name or "").strip().strip('"')
    if not raw:
        return Path("")
    p = Path(raw)
    if p.is_file():
        return p
    try:
        cand = Path(folder_paths.get_input_directory()) / raw
    except Exception:
        return p
    return cand if cand.is_file() else p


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


def _input_media(exts):
    """input 目录下的候选文件，喂给带上传按钮的下拉框。"""
    try:
        names = folder_paths.get_filename_list("input")
    except Exception:
        names = []
    out = [n for n in names if n.lower().endswith(tuple(exts))]
    return out or [""]


def _stash(src, name=None):
    """把最终帧落到 input/magi2_ref/，这样前端能直接预览。"""
    src = Path(src)
    d = Path(folder_paths.get_input_directory()) / REF_SUBDIR
    d.mkdir(parents=True, exist_ok=True)
    dst = d / (name or src.name)
    try:
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
    except Exception:
        if not dst.is_file():
            raise
    return dst


def _preview(filename):
    return {"filename": Path(filename).name, "subfolder": REF_SUBDIR, "type": "input"}


class Magi2RefVideo:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "video": ("STRING", {"default": "",
                                     "tooltip": "参考视频(原片)路径; 也可以点下面的「加载视频」按钮上传"}),
                "time_sec": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 3600.0, "step": 0.1,
                                       "tooltip": "从视频第几秒抽帧当起始图, 0 = 第一帧"}),
                "wanGP_dir": ("STRING", {"default": "", "tooltip": "留空自动探测(只为找 ffmpeg)"}),
            },
            "optional": {
                # 用 STRING 而不是 combo：combo 的候选值是节点加载时快照的，
                # 刚上传的文件不在里面，提交时会被 "Value not in list" 挡下来。
                # 上传按钮由 web/magi2_refvideo.js 提供，写回相对路径即可。
                "ref_image": ("STRING", {"default": "",
                                         "tooltip": "点「加载图片」上传后自动填入(相对 input 的路径); 有图时优先用它当起始帧"}),
                "out_name": ("STRING", {"default": "", "tooltip": "抽帧输出文件名(不含扩展名), 留空自动"}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("frame_path", "note")
    FUNCTION = "run"
    CATEGORY = "BSAI/Magi2"
    # 中间节点默认不会被单独执行(ComfyUI 的 "Prompt has no outputs"),
    # 标成 OUTPUT_NODE 后可以脱机先接好图、看预览, 再接给 Batch
    OUTPUT_NODE = True

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        # 换图 / 换时间点都要重跑, 别被上一次的缓存顶掉
        return float("nan")

    def run(self, video, time_sec=0.0, wanGP_dir="", ref_image="", out_name=""):
        def done(frame, text):
            return {"ui": {"images": [_preview(frame)] if frame else [],
                           "text": [text]},
                    "result": (str(frame) if frame else "", text)}

        # 1) 上传的参考图，优先级最高
        ref_image = (ref_image or "").strip()
        if ref_image:
            src = resolve_input_file(ref_image)
            if src.is_file():
                try:
                    frame = _stash(src)
                except Exception as e:
                    note = f"参考图复制到 input 失败({e})，直接用原路径: {src}"
                    print(f"[Magi2] {note}")
                    return {"ui": {"images": [], "text": [note]}, "result": (str(src), note)}
                note = (f"参考图: {frame}\n"
                        f"这张图就是第一段的起始帧，直接渲染即可。\n"
                        f"说明: magi2 preview 只接受文本+起始图(TS)，没有视频条件通道。")
                print(f"[Magi2] 参考图 -> {frame}")
                return done(frame, note)

        # 2) 参考视频，按时间点抽一帧
        video = (video or "").strip().strip('"')
        if video:
            vpath = resolve_input_file(video)
            if not vpath.is_file():
                note = f"视频不存在: {vpath}\n换路径或改上传图片。"
                print(f"[Magi2] {note}")
                return {"ui": {"images": [], "text": [note]}, "result": ("", note)}

            wangp = find_wangp(wanGP_dir)
            stem = (out_name or vpath.stem).strip() or "ref"
            stem = "".join(c for c in stem if c not in '\\/:*?"<>|').strip("._")[:60] or "ref"
            tag = f"{stem}_{float(time_sec):.1f}s".replace(".", "_")
            dst = Path(folder_paths.get_input_directory()) / REF_SUBDIR / f"{tag}.png"

            try:
                frame = grab_frame(vpath, dst, time_sec=time_sec, wangp=wangp)
            except Exception as e:
                note = f"抽帧失败: {e}"
                print(f"[Magi2] {note}")
                return {"ui": {"images": [], "text": [note]}, "result": ("", note)}

            note = (f"已从视频抽帧: {frame}  ({float(time_sec):.1f}s)\n"
                    f"这张帧就是第一段的起始帧，直接渲染即可。\n"
                    f"说明: magi2 preview 只接受文本+起始图(TS)，没有视频条件通道；"
                    f"这一帧只保证首帧构图/影调对齐，不做运动迁移。")
            print(f"[Magi2] 参考帧 -> {frame}")
            return done(frame, note)

        # 3) 什么都没给
        note = ("没有参考图也没有参考视频，已跳过。\n"
                "点节点上的「加载图片」或「加载视频」按钮，或把本节点 bypass(Ctrl+B)；"
                "Batch 的 ref_video 收到空字符串 = 不使用参考帧。")
        print("[Magi2] RefVideo: 没有输入, 跳过")
        return {"ui": {"images": [], "text": [note]}, "result": ("", note)}


__all__ = ["Magi2RefVideo", "grab_frame", "find_ffmpeg", "resolve_input_file"]
