# -*- coding: utf-8 -*-
"""生成"一键连渲多段"工作流: BSAI_Magi2_Batch + 6 段真实提示词(可直接改)。"""
import json

ROOT = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2"

prompts = json.load(open(ROOT + r"\_prompts_batch.json", encoding="utf-8"))
if isinstance(prompts, dict):
    prompts = prompts.get("prompts") or prompts.get("segments") or list(prompts.values())

script = "\n\n".join("### " + p["name"] + "\n" + p["prompt"].strip() for p in prompts)

widgets = [
    script,        # script
    10.0,          # segment_seconds
    100,           # steps
    42,            # seed
    "fixed",       # control_after_generate  <- 前端在 seed 后自动挂的下拉, 必须占位
    "",            # wanGP_dir
    True,          # free_vram_first
    "896x512",     # preview_resolution
    5.0,           # guidance
    7.0,           # audio_guidance
    7.0,           # flow_shift
    5,             # refiner_steps
    2.0,           # refiner_guidance
    5.0,           # refiner_flow_shift
    "",            # output_dir
    4,             # profile
    True,          # skip_existing
    "",            # only_segments
    False,         # dry_run
    True,          # strip_at_refs
    False,         # allow_single_segment
    True,          # auto_segment_seconds
]

wf = {
    "last_node_id": 1,
    "last_link_id": 0,
    "nodes": [{
        "id": 1,
        "type": "BSAI_Magi2_Batch",
        "pos": [80, 80],
        "size": [600, 900],
        "flags": {},
        "order": 0,
        "mode": 0,
        "inputs": [],
        "outputs": [
            {"name": "video_paths", "type": "STRING", "links": None, "slot_index": 0},
            {"name": "report", "type": "STRING", "links": None, "slot_index": 1},
        ],
        "properties": {"Node name for S&R": "BSAI_Magi2_Batch"},
        "widgets_values": widgets,
    }],
    "links": [],
    "groups": [],
    "config": {},
    "extra": {},
    "version": 0.4,
}

out = ROOT + r"\workflows\BSAI_Magi2_一键连渲多段.json"
with open(out, "w", encoding="utf-8") as f:
    json.dump(wf, f, ensure_ascii=False, indent=2)
print("written:", out, "script chars:", len(script))
