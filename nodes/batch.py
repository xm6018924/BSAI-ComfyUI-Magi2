# -*- coding: utf-8 -*-
"""
Magi2 批次节点
==============

一次运行, 把一整份"多段提示词"按 10 秒一段自动跑完:
preview(896x512 / 100 步) -> refiner(1080p / 5 步) -> 存到 ComfyUI/output/magi2

段落分隔规则(三种都认):
  1) 行首 "### 段名"     —— 推荐, 可自定义每段文件名
  2) 单独一行 "---"      —— 自动命名 SEG01 / SEG02 ...
  3) 都没有             —— 整份当一段

断点续跑: 目标文件已存在则跳过(可直接再点一次运行接着跑)。
中断: ComfyUI 点 Cancel 会在当前段结束后停下, 已完成的段保留。
"""

import os
import re
import shutil
from pathlib import Path

import comfy.model_management as mm
import folder_paths

from .bridge import (
    build_preview_config,
    build_refiner_config,
    default_output_dir,
    find_wangp,
    run_job,
)

PREVIEW_RES = ["896x512", "1280x720"]

TIP_SCRIPT = (
    "多段提示词。用一行 '### 段名' 开头分隔, 例如:\n"
    "### A1_race_00_10\n"
    "0-10s: ...\n\n"
    "### A2_race_10_20\n"
    "10-20s: ...\n"
    "(也可以用单独一行 --- 分隔, 会自动命名 SEG01/SEG02)"
)


def _emit(line: str):
    if not line:
        return
    low = line.lower()
    if any(k in low for k in ("error", "traceback", "out of memory", "exception",
                              "it/s", "s/it", "saving", "vae decoding")):
        print(f"[WanGP] {line}")


def _safe_name(name: str, idx: int) -> str:
    name = (name or "").strip().strip("#").strip()
    name = re.sub(r"[\\/:*?\"<>|\s]+", "_", name)
    name = name.strip("._")
    if not name:
        name = f"SEG{idx:02d}"
    return name[:60]


# 段头识别: 按优先级依次尝试, 前一种命中就不看后面的
_PAT_HASH = re.compile(r"(?m)^[ \t]*#{2,}[ \t]*(?P<id>.+?)[ \t]*$")
_PAT_BRACKET = re.compile(
    r"(?m)^[ \t]*[\[【][ \t]*"
    r"(?P<id>(?:分镜|镜头|段落?|SEG(?:MENT)?|SHOT|SCENE)[ \t]*\d{1,3}|[A-Za-z]{1,3}\d{1,3})"
    r"[ \t]*[\]】][ \t]*[：:]?[ \t]*(?P<title>[^\n]*)$"
)
_PAT_CN = re.compile(
    r"(?m)^[ \t]*(?P<id>(?:分镜|镜头|段落?)[ \t]*\d{1,3})[ \t]*[：:][ \t]*(?P<title>[^\n]*)$"
)
_PAT_RULE = re.compile(r"(?m)^[ \t]*(?:-{3,}|={3,}|\*{3,}|_{3,})[ \t]*$")
_AT_REF = re.compile(r"@图[ \t]*\d+")
_TIME_RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*[-~—]\s*(\d+(?:\.\d+)?)\s*秒")


def _name_from_id(raw: str, idx: int) -> str:
    """'分镜1' -> '分镜01'; 'A1' -> 'A1'; '' -> 'SEG01'。数字补零保证文件名排序正确。"""
    raw = (raw or "").strip()
    m = re.fullmatch(r"([^\d]{0,8}?)[ \t]*(\d{1,3})", raw)
    if m:
        prefix = m.group(1).strip() or "SEG"
        return _safe_name(f"{prefix}{int(m.group(2)):02d}", idx)
    return _safe_name(raw, idx)


def _slice(text, matches, keep_title):
    """按段头位置切片; keep_title 时把段头行标题并入该段正文。"""
    out = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end():end].strip()
        title = (m.groupdict().get("title") or "").strip()
        if title and keep_title:
            body = f"{title}\n{body}".strip()
        if body:
            out.append((_name_from_id(m.groupdict().get("id"), i + 1), body))
    return out


def parse_script(script: str, strip_at_refs: bool = True):
    """把整份脚本拆成 [(段名, 提示词), ...]。

    段头依次尝试:  '### 名字' / '[分镜1]：标题' / '分镜1：标题' / 单独一行 --- === *** ___
    都不命中则整份算 1 段(段名 SEG01), 由调用方决定是否允许。
    """
    text = (script or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return []

    for pattern, keep_title in ((_PAT_HASH, False), (_PAT_BRACKET, True), (_PAT_CN, True)):
        matches = list(pattern.finditer(text))
        if matches:
            segs = _slice(text, matches, keep_title)
            if segs:
                return _clean(segs, strip_at_refs)

    rules = list(_PAT_RULE.finditer(text))
    if rules:
        parts = [p.strip() for p in _PAT_RULE.split(text) if p.strip()]
        if len(parts) > 1:
            segs = [(f"SEG{i:02d}", p) for i, p in enumerate(parts, 1)]
            return _clean(segs, strip_at_refs)

    return _clean([("SEG01", text.strip())], strip_at_refs)


def _clean(segs, strip_at_refs):
    if not strip_at_refs:
        return segs
    out = []
    for name, body in segs:
        out.append((name, _AT_REF.sub("", body)))
    return out


def detect_seconds(prompt: str):
    """从 '0-3秒' '3-6秒' 这类时间码推断这段脚本自身写到了第几秒。"""
    ends = [float(m.group(2)) for m in _TIME_RANGE.finditer(prompt or "")]
    return max(ends) if ends else 0.0



def parse_only(only: str, total: int):
    """'1-3,5' 或 'A1,A2' -> 允许渲染的索引/名字集合。空 = 全部。"""
    only = (only or "").strip()
    if not only:
        return None
    picked = set()
    for chunk in re.split(r"[,，;；\s]+", only):
        if not chunk:
            continue
        m = re.fullmatch(r"(\d+)\s*[-~]\s*(\d+)", chunk)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            picked.update(range(a, b + 1))
        elif chunk.isdigit():
            picked.add(int(chunk))
        else:
            picked.add(chunk)  # 名字, 后面按前缀匹配
    return picked


class Magi2Batch:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "script": ("STRING", {"multiline": True, "default": TIP_SCRIPT,
                                      "tooltip": "多段提示词, 用 '### 段名' 或 '---' 分隔"}),
                "segment_seconds": ("FLOAT", {"default": 10.0, "min": 2.0, "max": 20.0,
                                              "step": 0.5, "tooltip": "每段时长(秒), 10s=125 帧"}),
                "steps": ("INT", {"default": 100, "min": 1, "max": 200, "step": 1,
                                  "tooltip": "preview 采样步数, 少于 60 步画面会接近全黑"}),
                # control_after_generate: 让前端在 seed 后面固定挂一个
                # random/fixed/increment/decrement 下拉。不显式声明前端也会自动注入,
                # 但那样 widgets_values 会多一位, 手写工作流 JSON 极易整体错位。
                "seed": ("INT", {"default": 42, "min": 0, "max": 2**31 - 1,
                                 "control_after_generate": True}),
                "wanGP_dir": ("STRING", {"default": "", "tooltip": "留空自动探测"}),
                "free_vram_first": ("BOOLEAN", {"default": True}),
            },
            "optional": {
                "preview_resolution": (PREVIEW_RES, {"default": "896x512"}),
                "guidance": ("FLOAT", {"default": 5.0, "min": 0.0, "max": 20.0, "step": 0.1}),
                "audio_guidance": ("FLOAT", {"default": 7.0, "min": 0.0, "max": 20.0, "step": 0.1}),
                "flow_shift": ("FLOAT", {"default": 7.0, "min": 0.0, "max": 20.0, "step": 0.1}),
                "refiner_steps": ("INT", {"default": 5, "min": 1, "max": 20, "step": 1}),
                "refiner_guidance": ("FLOAT", {"default": 2.0, "min": 0.0, "max": 10.0, "step": 0.1}),
                "refiner_flow_shift": ("FLOAT", {"default": 5.0, "min": 0.0, "max": 10.0, "step": 0.1}),
                "output_dir": ("STRING", {"default": "", "tooltip": "留空 = ComfyUI\\output\\magi2"}),
                "profile": ("INT", {"default": 4, "min": 1, "max": 5, "step": 1}),
                "skip_existing": ("BOOLEAN", {"default": True,
                                              "tooltip": "目标文件已存在则跳过, 可断点续跑"}),
                "only_segments": ("STRING", {"default": "", "tooltip": "只跑指定段: 1-3,5 或 A1,A2; 留空=全部"}),
                "dry_run": ("BOOLEAN", {"default": False, "tooltip": "只解析不渲染, 检查分段是否正确"}),
                "strip_at_refs": ("BOOLEAN", {"default": True,
                                              "tooltip": "去掉正文里的 '@图12' 这类引用标记(模型不认识, 是噪声)"}),
                "allow_single_segment": ("BOOLEAN", {"default": False,
                                                     "tooltip": "确实只有一段时才勾; 否则切不开会直接报错, 不会白跑一小时"}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("video_paths", "report")
    FUNCTION = "run"
    CATEGORY = "BSAI/Magi2"
    OUTPUT_NODE = True

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def run(self, script, segment_seconds, steps, seed, wanGP_dir, free_vram_first,
            preview_resolution="896x512", guidance=5.0, audio_guidance=7.0, flow_shift=7.0,
            refiner_steps=5, refiner_guidance=2.0, refiner_flow_shift=5.0,
            output_dir="", profile=4, skip_existing=True, only_segments="", dry_run=False,
            strip_at_refs=True, allow_single_segment=False):

        raw_len = len((script or "").strip())
        segs = parse_script(script, strip_at_refs=strip_at_refs)
        if not segs:
            raise RuntimeError("没解析到任何段落, 检查 script 是否为空")

        if len(segs) == 1 and not allow_single_segment and raw_len > 600:
            msg = (
                f"只解析出 1 段(脚本 {raw_len} 字符)。如果脚本本来就只有一段, "
                f"请勾上 allow_single_segment; 否则是段头没被识别。\n"
                f"支持的段头写法: '### 名字' / '[分镜1]：标题' / '分镜1：标题' / 单独一行 --- === *** ___"
            )
            if not dry_run:
                raise RuntimeError(msg)
            print(f"[Batch] 警告: {msg}")

        wangp = find_wangp(wanGP_dir)
        out_root = Path(output_dir.strip()) if output_dir.strip() else \
            Path(folder_paths.get_output_directory()) / "magi2"
        out_root.mkdir(parents=True, exist_ok=True)
        tmp_out = str(default_output_dir(wangp))

        frames = max(1, int(round(float(segment_seconds) * 12.5)))
        if frames != 125:
            print(f"[Batch] 提示: 本模型在 125 帧(10s)上训练, 当前 {frames} 帧可能不稳")

        only = parse_only(only_segments, len(segs))
        lines = []
        paths = []

        lines.append(f"WanGP: {wangp}")
        lines.append(f"输出: {out_root}")
        lines.append(f"共 {len(segs)} 段, 每段 {segment_seconds}s / {frames} 帧, preview {preview_resolution} {steps} 步")

        def picked(i, name):
            if only is None:
                return True
            if (i + 1) in only:
                return True
            return any(isinstance(o, str) and (name == o or name.startswith(o)) for o in only)

        todo = [(i, n, p) for i, (n, p) in enumerate(segs) if picked(i, n)]
        lines.append("本次计划: " + ", ".join(n for _, n, _ in todo))

        # 脚本自带 '0-3秒 / 3-6秒' 时间码时, 提示每段实际写了多少秒
        over = []
        for _, n, p in todo:
            need = detect_seconds(p)
            if need and need > float(segment_seconds) + 0.5:
                over.append((n, need))
        if over:
            warn = ", ".join(f"{n} 写到 {need:g}s" for n, need in over)
            lines.append(f"注意: 每段只渲 {segment_seconds:g}s, 但 {warn}, 超出部分会被截断")
            print(f"[Batch] 注意: 每段只渲 {segment_seconds:g}s, 但 {warn}")

        if dry_run:
            for i, n, p in todo:
                lines.append(f"\n[{i+1}] {n}  ({len(p)} 字符)")
                lines.append("    " + p[:120].replace("\n", " ") + ("..." if len(p) > 120 else ""))
            report = "\n".join(lines)
            print(report)
            return ("", report)

        if free_vram_first:
            try:
                mm.unload_all_models()
                mm.soft_empty_cache()
            except Exception as e:
                print(f"[Batch] 释放显存失败(忽略): {e}")

        try:
            from comfy.utils import ProgressBar
            pbar = ProgressBar(len(todo) * 2)
        except Exception:
            pbar = None

        done, skipped, failed = [], [], []

        for k, (i, name, prompt) in enumerate(todo):
            target_glob = list(out_root.glob(f"batch_{name}_*.mp4"))
            if skip_existing and target_glob:
                skipped.append(name)
                lines.append(f"\n[{i+1}/{len(segs)}] {name} 已存在, 跳过 -> {target_glob[0].name}")
                print(f"[Batch] {name} 已存在, 跳过")
                if pbar:
                    pbar.update(2)
                continue

            if mm.processing_interrupted():
                lines.append("\n[已取消] 停止后续段")
                break

            print(f"\n[Batch] ==== {i+1}/{len(segs)} {name} ====")
            lines.append(f"\n[{i+1}/{len(segs)}] {name} 开始")

            cfg_p = build_preview_config(
                prompt=prompt, resolution=preview_resolution, steps=steps, seed=seed,
                video_length=frames, guidance=guidance,
                audio_guidance=audio_guidance, flow_shift=flow_shift,
            )
            ok, prev, log1 = run_job(wangp, cfg_p, tmp_out, profile=profile,
                                     log_cb=_emit,
                                     interrupt_cb=lambda: mm.processing_interrupted())
            if pbar:
                pbar.update(1)
            if not ok:
                failed.append(name)
                lines.append(f"    preview 失败:\n{log1[-800:]}")
                print(f"[Batch] {name} preview 失败, 跳过该段")
                continue

            cfg_r = build_refiner_config(
                preview_video=str(prev), prompt=prompt, steps=refiner_steps,
                seed=seed, guidance=refiner_guidance, flow_shift=refiner_flow_shift,
            )
            ok, fin, log2 = run_job(wangp, cfg_r, tmp_out, profile=profile,
                                    log_cb=_emit,
                                    interrupt_cb=lambda: mm.processing_interrupted())
            if pbar:
                pbar.update(1)
            if not ok:
                failed.append(name)
                lines.append(f"    refiner 失败:\n{log2[-800:]}")
                print(f"[Batch] {name} refiner 失败")
                continue

            dst = out_root / f"batch_{name}_00001_.mp4"
            try:
                if dst.exists():
                    dst.unlink()
                shutil.move(str(fin), str(dst))
            except Exception as e:
                lines.append(f"    移动文件失败({e}), 保留在 {fin}")
                dst = Path(fin)

            try:
                prev.unlink()
            except Exception:
                pass

            done.append(name)
            paths.append(str(dst))
            size_mb = dst.stat().st_size / 2**20 if dst.exists() else 0
            lines.append(f"    完成 -> {dst.name} ({size_mb:.1f} MB)")
            print(f"[Batch] {name} 完成 -> {dst}")

        lines.append("\n==== 汇总 ====")
        lines.append(f"完成 {len(done)}: " + (", ".join(done) or "-"))
        lines.append(f"跳过 {len(skipped)}: " + (", ".join(skipped) or "-"))
        lines.append(f"失败 {len(failed)}: " + (", ".join(failed) or "-"))

        report = "\n".join(lines)
        print(report)
        return ("\n".join(paths), report)
