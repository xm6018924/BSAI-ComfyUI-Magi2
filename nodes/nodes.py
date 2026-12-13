# -*- coding: utf-8 -*-
"""
Magi2 节点
==========

三个节点:
  BSAI Magi2 Preview   第一段, 快速出 896x512 / 12.5fps 预览
  BSAI Magi2 Refiner   第二段, 把预览精修到 1080p / 25fps
  BSAI Magi2 Check     环境自检, 跑之前先点一下

模型实际在 WanGP 的独立 venv 里跑, 节点只负责写配置、起进程、收结果。
"""

import os
import re
import subprocess

import comfy.model_management as mm

from .bridge import (
    build_preview_config,
    build_refiner_config,
    default_output_dir,
    find_wangp,
    run_job,
    wangp_python,
)

try:
    from comfy_api.input_impl import VideoFromFile
except Exception:  # 老版本 ComfyUI 没有这个类
    VideoFromFile = None


RESOLUTIONS_PREVIEW = ["896x512", "1280x720", "1920x1088"]
WANGP_DIR_TIP = "留空自动探测; 填 WanGP 根目录(含 wgp.py)"


def _free_vram():
    """ComfyUI 常驻会占几 GB, 跑 WanGP 前先让出显存。"""
    try:
        mm.unload_all_models()
        mm.soft_empty_cache()
    except Exception as e:
        print(f"[Magi2] 释放显存失败(忽略): {e}")


def _emit(line: str):
    # WanGP 的 tqdm 进度条塞满日志, 只挑有信息量的行打到 ComfyUI 控制台
    if not line:
        return
    low = line.lower()
    if any(k in low for k in ("error", "traceback", "out of memory", "exception",
                              "step", "denois", "loading", "vae", "encoder",
                              "saving", "video", "audio", "it/s", "s/it")):
        print(f"[WanGP] {line}")


def _probe_video(path, wangp=None):
    """(width,height,fps,duration) 或 None。"""
    base = os.path.dirname(_find_ffmpeg(wangp) or "")
    probe = os.path.join(base, "ffprobe.exe") if base else "ffprobe"
    if probe != "ffprobe" and not os.path.isfile(probe):
        probe = "ffprobe"
    try:
        r = subprocess.run([probe, "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=width,height,r_frame_rate",
                            "-show_entries", "format=duration",
                            "-of", "default=nw=1", str(path)],
                           capture_output=True, text=True, timeout=60)
    except Exception:
        return None
    vals = {}
    for line in (r.stdout or "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            vals[k.strip()] = v.strip()
    try:
        w, h = int(vals["width"]), int(vals["height"])
        num, _, den = vals["r_frame_rate"].partition("/")
        fps = float(num) / float(den or 1)
        dur = float(vals.get("duration", 0) or 0)
    except Exception:
        return None
    return w, h, fps, dur


def _find_latest_preview(wangp, limit=25):
    """在 WanGP outputs 里找最新的一条预览视频(896x512 附近 / ~12.5fps / 10 秒),
    精修输出(1088 高 / 25fps)不会被误选。"""
    outdir = str(default_output_dir(wangp))
    if not os.path.isdir(outdir):
        return None
    cands = sorted((p for p in os.listdir(outdir) if p.lower().endswith(".mp4")),
                   key=lambda n: os.path.getmtime(os.path.join(outdir, n)), reverse=True)[:limit]
    fallback = None
    for name in cands:
        if name.lower().endswith("_1920x1088.mp4"):
            continue
        path = os.path.join(outdir, name)
        info = _probe_video(path, wangp)
        if not info:
            continue
        w, h, fps, dur = info
        if h > 800 or fps > 20:      # 精修输出/放大件, 跳过
            continue
        if 9.4 <= dur <= 10.6:       # 精修要的是 10 秒预览
            return path
        if fallback is None:
            fallback = path
    if fallback:
        print("[Magi2] 没找到 10 秒预览, 退而用最新一条预览短片: " + os.path.basename(fallback))
    return fallback


def _find_ffmpeg(wangp):
    """优先用 WanGP 自带的 ffmpeg_bins, 其次环境里的 ffmpeg。"""
    cands = []
    if wangp:
        cands.append(os.path.join(str(wangp), "ffmpeg_bins", "ffmpeg.exe"))
        cands.append(os.path.join(str(wangp), "ffmpeg_bins", "ffmpeg"))
    env = os.environ.get("FFMPEG_BIN") or ""
    if env:
        cands.append(env)
    cands.append("ffmpeg")
    for c in cands:
        if c == "ffmpeg" or os.path.isfile(c):
            return c
    return None


def _scale_video(video_path, width, height, wangp=None, suffix="1920x1088"):
    """出片后按 lanczos 精确缩放到 width×height, 音频直通(不重编码)。
    失败时返回原路径, 不阻断出片。"""
    src = os.path.abspath(str(video_path))
    if not os.path.isfile(src):
        return src
    ffmpeg = _find_ffmpeg(wangp)
    if not ffmpeg:
        print("[Magi2] 未找到 ffmpeg, 跳过强制缩放")
        return src
    stem, ext = os.path.splitext(src)
    dst = f"{stem}_{suffix}{ext or '.mp4'}"
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", src,
           "-vf", f"scale={int(width)}:{int(height)}:flags=lanczos",
           "-c:v", "libx264", "-crf", "10", "-preset", "slow",
           "-c:a", "copy", dst]
    print(f"[Magi2] 强制缩放 -> {width}x{height}: {os.path.basename(dst)}")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    except Exception as e:
        print(f"[Magi2] 缩放失败(忽略): {e}")
        return src
    if r.returncode != 0 or not os.path.isfile(dst) or os.path.getsize(dst) == 0:
        print(f"[Magi2] 缩放失败(忽略): {(r.stderr or '')[-500:]}")
        return src
    return dst


def _make_video(path: str):
    if VideoFromFile is None or not path:
        return None
    try:
        return VideoFromFile(str(path))
    except Exception as e:
        print(f"[Magi2] 构造 VIDEO 失败, 改用路径输出: {e}")
        return None


class Magi2Preview:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "prompt": ("STRING", {
                    "multiline": True,
                    "default": "A rainy neon street at night, cinematic, shallow depth of field. "
                               "A woman in a yellow raincoat walks toward the camera under a transparent umbrella. "
                               "Sound: steady rain drumming on the umbrella, distant traffic.",
                }),
                "resolution": (RESOLUTIONS_PREVIEW, {"default": "896x512"}),
                "steps": ("INT", {"default": 100, "min": 1, "max": 200, "step": 1}),
                "seed": ("INT", {"default": 42, "min": 0, "max": 2**31 - 1}),
                "wanGP_dir": ("STRING", {"default": "", "tooltip": WANGP_DIR_TIP}),
                "free_vram_first": ("BOOLEAN", {"default": True}),
            },
            "optional": {
                "video_length": ("INT", {"default": 125, "min": 1, "max": 249, "step": 4}),
                "guidance": ("FLOAT", {"default": 5.0, "min": 0.0, "max": 20.0, "step": 0.1}),
                "audio_guidance": ("FLOAT", {"default": 7.0, "min": 0.0, "max": 20.0, "step": 0.1}),
                "flow_shift": ("FLOAT", {"default": 7.0, "min": 0.0, "max": 20.0, "step": 0.1}),
                "output_dir": ("STRING", {"default": "", "tooltip": "留空 = WanGP\\outputs"}),
                "profile": ("INT", {"default": 5, "min": 1, "max": 5, "step": 1,
                                    "tooltip": "预览模型 67GB: 128G 内存机用 5(不预留RAM) 才不会把内存吃干导致换页卡死; 内存更大可用 4"}),
            },
        }

    RETURN_TYPES = ("VIDEO", "STRING", "STRING")
    RETURN_NAMES = ("video", "video_path", "log")
    FUNCTION = "run"
    CATEGORY = "BSAI/Magi2"
    OUTPUT_NODE = False

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        # 生成是随机的且很贵, 不让 ComfyUI 用缓存跳过一次执行
        return float("nan")

    def run(self, prompt, resolution, steps, seed, wanGP_dir,
            free_vram_first, video_length=125, guidance=5.0,
            audio_guidance=7.0, flow_shift=7.0, output_dir="", profile=5):

        if free_vram_first:
            _free_vram()

        # Magi2 preview 锁死 125 帧(10s @ 12.5fps), 传进来什么都不管
        video_length = 125

        wangp = find_wangp(wanGP_dir)
        print(f"[Magi2] WanGP: {wangp}")
        print(f"[Magi2] preview {resolution} / {steps} 步 / seed {seed}")

        cfg = build_preview_config(
            prompt=prompt, resolution=resolution, steps=steps, seed=seed,
            video_length=video_length, guidance=guidance,
            audio_guidance=audio_guidance, flow_shift=flow_shift,
        )
        outdir = output_dir.strip() or str(default_output_dir(wangp))

        ok, video, log = run_job(
            wangp, cfg, outdir, profile=profile,
            log_cb=_emit,
            interrupt_cb=lambda: mm.processing_interrupted(),
        )

        if not ok:
            raise RuntimeError(f"Magi2 preview 失败:\n{log[-2000:]}")

        print(f"[Magi2] preview 完成 -> {video}")
        return (_make_video(str(video)), str(video), log)


class Magi2Refiner:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "preview_video": ("STRING", {"default": "", "tooltip": "preview 出来的 mp4 路径"}),
                "prompt": ("STRING", {
                    "multiline": True,
                    "default": "A rainy neon street at night, cinematic, shallow depth of field. "
                               "A woman in a yellow raincoat walks toward the camera under a transparent umbrella. "
                               "Sound: steady rain drumming on the umbrella, distant traffic.",
                }),
                "wanGP_dir": ("STRING", {"default": "", "tooltip": WANGP_DIR_TIP}),
                "free_vram_first": ("BOOLEAN", {"default": True}),
            },
            "optional": {
                "preview_video_in": ("STRING", {"forceInput": True}),
                "steps": ("INT", {"default": 5, "min": 1, "max": 20, "step": 1}),
                "seed": ("INT", {"default": 42, "min": 0, "max": 2**31 - 1}),
                "resolution": (["1920x1088", "1904x1088"], {"default": "1920x1088"}),
                "guidance": ("FLOAT", {"default": 2.0, "min": 0.0, "max": 10.0, "step": 0.1}),
                "flow_shift": ("FLOAT", {"default": 5.0, "min": 0.0, "max": 10.0, "step": 0.1}),
                "output_dir": ("STRING", {"default": "", "tooltip": "留空 = WanGP\\outputs"}),
                "profile": ("INT", {"default": 4, "min": 1, "max": 5, "step": 1}),
                "force_1920x1088": ("BOOLEAN", {"default": True, "tooltip": "出片后强制缩放到 1920x1088（模型原生输出为 1904x1088）"}),
                "weight_choice": (["bf16", "int8", "auto"], {
                    "default": "bf16",
                    "tooltip": "精修权重档位: bf16=16-bit 细节最佳; int8=量化省内存; auto=跟随全局配置",
                }),
            },
        }

    RETURN_TYPES = ("VIDEO", "STRING", "STRING")
    RETURN_NAMES = ("video", "video_path", "log")
    FUNCTION = "run"
    CATEGORY = "BSAI/Magi2"

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def run(self, preview_video, prompt, wanGP_dir, free_vram_first,
            preview_video_in="", steps=5, seed=42, resolution="1920x1088",
            guidance=2.0, flow_shift=5.0, output_dir="", profile=4,
            force_1920x1088=True, weight_choice="bf16"):

        # 连线优先, 其次手填, 最后自动取 outputs 里最新的 10 秒预览
        preview_video = (preview_video_in or preview_video or "").strip()
        wangp = find_wangp(wanGP_dir)
        if not preview_video:
            preview_video = _find_latest_preview(wangp) or ""
            if preview_video:
                print(f"[Magi2] 自动取最新预览: {preview_video}")
        if not preview_video or not os.path.isfile(preview_video):
            raise RuntimeError(f"preview_video 不存在: {preview_video!r}")

        if free_vram_first:
            _free_vram()

        print(f"[Magi2] WanGP: {wangp}")
        print(f"[Magi2] refiner {resolution} / {steps} 步")
        print(f"[Magi2] 输入: {preview_video}")

        cfg = build_refiner_config(
            preview_video=preview_video, prompt=prompt, resolution=resolution,
            steps=steps, seed=seed, guidance=guidance, flow_shift=flow_shift,
            weight=weight_choice,
        )
        outdir = output_dir.strip() or str(default_output_dir(wangp))

        ok, video, log = run_job(
            wangp, cfg, outdir, profile=profile,
            log_cb=_emit,
            interrupt_cb=lambda: mm.processing_interrupted(),
        )

        if not ok:
            raise RuntimeError(f"Magi2 refiner 失败:\n{log[-2000:]}")

        print(f"[Magi2] refiner 完成 -> {video}")
        if force_1920x1088:
            # 模型原生出 1904x1088 (896x512 预览 1.75 比例 + 1088 高),
            # 需要字面 1920x1088 时在这一步补 lanczos 缩放
            video = _scale_video(video, 1920, 1088, wangp=wangp, suffix="1920x1088")
            print(f"[Magi2] 出片 -> {video}")
        return (_make_video(str(video)), str(video), log)


class Magi2Check:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"wanGP_dir": ("STRING", {"default": "", "tooltip": WANGP_DIR_TIP})}}

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("report",)
    FUNCTION = "run"
    CATEGORY = "BSAI/Magi2"
    OUTPUT_NODE = True

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def run(self, wanGP_dir):
        lines = []

        def ok(msg):
            lines.append(f"[OK]   {msg}")

        def bad(msg):
            lines.append(f"[FAIL] {msg}")

        try:
            wangp = find_wangp(wanGP_dir)
            ok(f"WanGP 位置: {wangp}")
        except Exception as e:
            bad(str(e))
            report = "\n".join(lines)
            print(report)
            return (report,)

        try:
            ok(f"Python: {wangp_python(wangp)}")
        except Exception as e:
            bad(str(e))

        # 补丁
        kernel = wangp / "shared" / "kernels" / "expert_dense_triton.py"
        if kernel.is_file():
            src = kernel.read_text(encoding="utf-8", errors="replace")
            if re.search(r"major\s*<\s*9", src) or "shared_memory_per_block_optin" in src:
                ok("MoE kernel 共享内存适配已就位")
            else:
                bad("MoE kernel 未适配 —— Ada/Ampere 会在 shared memory 处崩溃")
        else:
            bad(f"缺少 {kernel}")

        # 权重（多路径：WanGP/ckpts、NVMe 迁移目录、ComfyUI/models）
        from .model_paths import WEIGHTS, candidate_ckpt_dirs, find_weight
        dirs = candidate_ckpt_dirs(wangp)
        ok(f"权重搜索路径({len(dirs)}): " + " | ".join(str(d) for d in dirs))
        for name, need in WEIGHTS:
            p = find_weight(name, dirs)
            if p is not None:
                if p.is_file():
                    ok(f"{name} ({p.stat().st_size / 2**30:.2f} GB) @ {p.parent}")
                else:
                    ok(f"{name}/ @ {p.parent}")
            else:
                bad(f"缺少 {name} ({need}) — 以上 {len(dirs)} 个目录都没有")

        # GPU
        try:
            q = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.total,memory.used,compute_cap",
                 "--format=csv,noheader"],
                capture_output=True, text=True, timeout=15,
            )
            if q.returncode == 0:
                for ln in q.stdout.strip().splitlines():
                    ok(f"GPU {ln}")
            else:
                bad("nvidia-smi 返回非零")
        except Exception as e:
            bad(f"nvidia-smi 不可用: {e}")

        report = "\n".join(lines)
        print("\n=== Magi2 环境自检 ===")
        print(report)
        return (report,)


try:
    from .batch import Magi2Batch
except Exception as _e:  # 批次节点加载失败不应拖垮基础节点
    print(f"[Magi2] 批次节点加载失败: {_e}")
    Magi2Batch = None

try:
    from .json_to_script import Magi2JsonToScript
except Exception as _e:  # JSON 编译节点加载失败不应拖垮基础节点
    print(f"[Magi2] JSON→Script 节点加载失败: {_e}")
    Magi2JsonToScript = None


NODE_CLASS_MAPPINGS = {
    "BSAI_Magi2_Preview": Magi2Preview,
    "BSAI_Magi2_Refiner": Magi2Refiner,
    "BSAI_Magi2_Check": Magi2Check,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "BSAI_Magi2_Preview": "BSAI Magi2 Preview (896x512)",
    "BSAI_Magi2_Refiner": "BSAI Magi2 Refiner (1080p)",
    "BSAI_Magi2_Check": "BSAI Magi2 Check",
}

if Magi2Batch is not None:
    NODE_CLASS_MAPPINGS["BSAI_Magi2_Batch"] = Magi2Batch
    NODE_DISPLAY_NAME_MAPPINGS["BSAI_Magi2_Batch"] = "BSAI Magi2 Batch (一键连渲多段)"

if Magi2JsonToScript is not None:
    NODE_CLASS_MAPPINGS["BSAI_Magi2_JsonToScript"] = Magi2JsonToScript
    NODE_DISPLAY_NAME_MAPPINGS["BSAI_Magi2_JsonToScript"] = "BSAI Magi2 JSON→Script (官方JSON编译纯文本)"

try:
    from .batch_folder import Magi2BatchFolder
    NODE_CLASS_MAPPINGS["BSAI_Magi2_BatchFolder"] = Magi2BatchFolder
    NODE_DISPLAY_NAME_MAPPINGS["BSAI_Magi2_BatchFolder"] = "BSAI Magi2 BatchFolder (文件夹批量续渲)"
except Exception as _e:
    print(f"[Magi2] 文件夹批量节点加载失败: {_e}")

try:
    from .refvideo import Magi2RefVideo
    NODE_CLASS_MAPPINGS["BSAI_Magi2_RefVideo"] = Magi2RefVideo
    NODE_DISPLAY_NAME_MAPPINGS["BSAI_Magi2_RefVideo"] = "BSAI Magi2 RefVideo (参考视频->首帧)"
except Exception as _e:
    print(f"[Magi2] 参考视频节点加载失败: {_e}")
