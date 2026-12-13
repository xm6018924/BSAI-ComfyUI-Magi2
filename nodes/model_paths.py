# -*- coding: utf-8 -*-
"""Magi2 权重的多路径发现。

WanGP 只认 wgp 根下的 ckpts，但不同机器权重可能放在：
  - WanGP/ckpts                  （junction 或实体目录）
  - C:/models/magi2/ckpts        （本机 NVMe 迁移后的位置）
  - ComfyUI/models 及其 magi2 子目录（别人的 ComfyUI 可能整体就在 NVMe 上）
  - 环境变量 MAGI2_CKPTS_DIR      （多个用 os.pathsep 分隔）

这里统一成一份候选列表：Check 节点用它报告命中位置，run_job 用它补齐
wgp_config.json 的 checkpoints_paths，让 WanGP 真正读得到。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

WEIGHTS = (
    ("magi2_preview_nvfp4.safetensors", "preview 主权重"),
    ("magi2_refiner_int8_convrot.safetensors", "refiner 权重"),
    ("Qwen3.5-27B", "文本编码器"),
    ("stable-audio-open-1.0", "音频编码器"),
    ("Wan2.2_VAE.safetensors", "VAE"),
)


def comfy_models_dir():
    """ComfyUI 的 models 根目录；拿不到返回 None。"""
    try:
        import folder_paths
        d = getattr(folder_paths, "models_dir", None)
        if d and Path(d).is_dir():
            return Path(d)
    except Exception:
        pass
    # custom_nodes/<plugin>/nodes/model_paths.py -> ComfyUI/models
    plugin_root = Path(__file__).resolve().parent.parent
    cand = plugin_root.parent.parent / "models"
    return cand if cand.is_dir() else None


def candidate_ckpt_dirs(wangp):
    """按优先级返回存在的候选权重目录（去重）。"""
    wangp = Path(wangp)
    out, seen = [], set()

    def add(p):
        if not p:
            return
        try:
            p = Path(p)
            if not p.is_dir():
                return
            # 用规范化字符串去重, 不解析链接: junction 和它的目标算两条,
            # 这样 WanGP/ckpts 这个 junction 哪天丢了, NVMe 上的真实路径还在列表里。
            key = os.path.normpath(str(p)).replace("\\", "/").casefold()
        except Exception:
            return
        if key in seen:
            return
        seen.add(key)
        out.append(p)

    add(wangp / "ckpts")
    env = os.environ.get("MAGI2_CKPTS_DIR", "")
    for part in env.split(os.pathsep):
        if part.strip():
            add(part.strip())
    add("D:/models/magi2/ckpts")
    add("C:/models/magi2/ckpts")
    cm = comfy_models_dir()
    if cm:
        add(cm)
        add(cm / "magi2")
        add(cm / "diffusion_models")
        add(cm / "text_encoders")
        add(cm / "vae")
    return out


def find_weight(name, dirs):
    """在候选目录里找权重，返回第一个命中的完整路径。"""
    for d in dirs:
        p = Path(d) / name
        if p.exists():
            return p
    return None


def ensure_checkpoints_paths(wangp):
    """把候选目录补进 wgp_config.json 的 checkpoints_paths，让 WanGP 能读到。

    只增不改：已有的 'ckpts' / '.' 保留，新路径追加在后面。写入失败不抛异常，
    因为读不到权重时 WanGP 自己的报错更清楚。
    """
    wangp = Path(wangp)
    dirs = candidate_ckpt_dirs(wangp)
    wanted = [str(d).replace("\\", "/") for d in dirs]
    cfg = wangp / "wgp_config.json"
    try:
        data = json.loads(cfg.read_text(encoding="utf-8")) if cfg.is_file() else {}
    except Exception:
        return wanted
    paths = list(data.get("checkpoints_paths") or ["ckpts", "."])
    norm = {str(p).replace("\\", "/").casefold() for p in paths}
    changed = False
    for w in wanted:
        if w.casefold() not in norm:
            paths.append(w)
            norm.add(w.casefold())
            changed = True
    if changed:
        data["checkpoints_paths"] = paths
        try:
            cfg.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    return paths
