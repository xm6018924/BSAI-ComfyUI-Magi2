# -*- coding: utf-8 -*-
"""
BSAI ComfyUI Magi2
==================

把 WanGP 的 Mantis / MAGI-2 两段式(preview -> refiner)包成 ComfyUI 节点。

模型在 WanGP 自己的 venv 里跑(ComfyUI 的 torch 版本不兼容), 节点通过子进程调度,
结束后把 mp4 交回工作流。详见 nodes/nodes.py 与 nodes/bridge.py。
"""

from .nodes.nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS

# 目录浏览接口：给「选择文件夹」按钮用（只读列目录 + 打开资源管理器）
try:
    from .nodes.fs_routes import register_fs_routes
    register_fs_routes()
except Exception as _e:
    print(f"[BSAI-Magi2] 目录浏览接口加载失败: {_e}")

# 前端扩展：给 RefVideo 节点加「加载图片 / 加载视频」两个上传按钮
WEB_DIRECTORY = "./web"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]

print("[BSAI-Magi2] 节点已加载: Preview / Refiner / Check / Batch / JsonToScript / BatchFolder / RefVideo")
