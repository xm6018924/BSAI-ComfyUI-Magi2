# -*- coding: utf-8 -*-
"""
BSAI ComfyUI Magi2
==================

把 WanGP 的 Mantis / MAGI-2 两段式(preview -> refiner)包成 ComfyUI 节点。

模型在 WanGP 自己的 venv 里跑(ComfyUI 的 torch 版本不兼容), 节点通过子进程调度,
结束后把 mp4 交回工作流。详见 nodes/nodes.py 与 nodes/bridge.py。
"""

from .nodes.nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS

# 前端扩展：给 RefVideo 节点加「加载图片 / 加载视频」两个上传按钮
WEB_DIRECTORY = "./web"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]

print("[BSAI-Magi2] 节点已加载: Preview / Refiner / Check / Batch / RefVideo")
