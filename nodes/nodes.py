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
                "profile": ("INT", {"default": 4, "min": 1, "max": 5, "step": 1}),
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
            audio_guidance=7.0, flow_shift=7.0, output_dir="", profile=4):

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
                "resolution": (["1920x1088"], {"default": "1920x1088"}),
                "guidance": ("FLOAT", {"default": 2.0, "min": 0.0, "max": 10.0, "step": 0.1}),
                "flow_shift": ("FLOAT", {"default": 5.0, "min": 0.0, "max": 10.0, "step": 0.1}),
                "output_dir": ("STRING", {"default": "", "tooltip": "留空 = WanGP\\outputs"}),
                "profile": ("INT", {"default": 4, "min": 1, "max": 5, "step": 1}),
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
            guidance=2.0, flow_shift=5.0, output_dir="", profile=4):

        # 连线优先, 其次是手填的路径
        preview_video = (preview_video_in or preview_video or "").strip()
        if not preview_video or not os.path.isfile(preview_video):
            raise RuntimeError(f"preview_video 不存在: {preview_video!r}")

        if free_vram_first:
            _free_vram()

        wangp = find_wangp(wanGP_dir)
        print(f"[Magi2] WanGP: {wangp}")
        print(f"[Magi2] refiner {resolution} / {steps} 步")
        print(f"[Magi2] 输入: {preview_video}")

        cfg = build_refiner_config(
            preview_video=preview_video, prompt=prompt, resolution=resolution,
            steps=steps, seed=seed, guidance=guidance, flow_shift=flow_shift,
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

try:
    from .refvideo import Magi2RefVideo
    NODE_CLASS_MAPPINGS["BSAI_Magi2_RefVideo"] = Magi2RefVideo
    NODE_DISPLAY_NAME_MAPPINGS["BSAI_Magi2_RefVideo"] = "BSAI Magi2 RefVideo (参考视频->首帧)"
except Exception as _e:
    print(f"[Magi2] 参考视频节点加载失败: {_e}")
