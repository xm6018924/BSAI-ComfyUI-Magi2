# -*- coding: utf-8 -*-
"""修正 BSAI_Magi2_Batch 工作流的 widgets_values 错位。

根因: 前端给名为 seed 的 INT 参数自动挂一个 control_after_generate 下拉,
它在 widgets_values 里占一位(seed 之后)。手写 JSON 若没写这一位,
从 wanGP_dir 开始后面全部错位 —— 表现为
"preview_resolution: 5 not in [...]" / "refiner_flow_shift 无法转 float: ''"。

用法: python _fix_widgets.py <workflow.json> [more.json ...]
"""
import json
import shutil
import sys
import time

NAMES = [
    "script", "segment_seconds", "steps", "seed", "control_after_generate",
    "wanGP_dir", "free_vram_first", "preview_resolution", "guidance",
    "audio_guidance", "flow_shift", "refiner_steps", "refiner_guidance",
    "refiner_flow_shift", "output_dir", "profile", "skip_existing",
    "only_segments", "dry_run", "strip_at_refs", "allow_single_segment",
    "auto_segment_seconds",
]
DEFAULTS = {
    "script": "", "segment_seconds": 10.0, "steps": 100, "seed": 42,
    "control_after_generate": "fixed", "wanGP_dir": "", "free_vram_first": True,
    "preview_resolution": "896x512", "guidance": 5.0, "audio_guidance": 7.0,
    "flow_shift": 7.0, "refiner_steps": 5, "refiner_guidance": 2.0,
    "refiner_flow_shift": 5.0, "output_dir": "", "profile": 4,
    "skip_existing": True, "only_segments": "", "dry_run": False,
    "strip_at_refs": True, "allow_single_segment": False,
    "auto_segment_seconds": True,
}
N_VALUES = len(NAMES) - 1     # 真实参数个数(不含 control)
CTRL_AT = 4                   # control 在数组里的下标
CTRL_VALUES = ("fixed", "random", "increment", "decrement")


def fix_one(path):
    with open(path, encoding="utf-8") as f:
        wf = json.load(f)

    hit = 0
    for node in wf.get("nodes", []):
        if node.get("type") != "BSAI_Magi2_Batch":
            continue
        hit += 1
        old = list(node.get("widgets_values") or [])

        # 先还原成纯参数值: 去掉可能的 control 位与尾部多余项
        vals = old[:CTRL_AT] + [v for v in old[CTRL_AT:] if not (isinstance(v, str) and v in CTRL_VALUES)]
        vals = vals[:N_VALUES]
        while len(vals) < N_VALUES:          # 新增参数用默认值补齐(NAMES 里有 control 位, 要跳过)
            k = len(vals) if len(vals) < CTRL_AT else len(vals) + 1
            vals.append(DEFAULTS[NAMES[k]])
        vals.insert(CTRL_AT, "fixed")

        node["widgets_values"] = vals
        print(f"  [{node.get('id')}] {len(old)} -> {len(vals)} 项")
        for n, v in zip(NAMES, vals):
            s = repr(v)
            print(f"     {n:<22} {s[:70]}{'...' if len(s) > 70 else ''}")

    if not hit:
        print(f"  !! 没有 BSAI_Magi2_Batch 节点: {path}")
        return False

    bak = f"{path}.bak_{time.strftime('%Y%m%d_%H%M%S')}"
    shutil.copy2(path, bak)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(wf, f, ensure_ascii=False, indent=2)
    print(f"  备份: {bak}")
    return True


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(f"== {p}")
        fix_one(p)
