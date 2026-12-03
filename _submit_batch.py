# -*- coding: utf-8 -*-
"""把 6 条 prompt 全部提交到 ComfyUI 队列，串行执行。"""
import json, os, urllib.request, urllib.error, time

BATCH = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\_prompts_batch.json"
PIDLOG = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\_batch_pids.json"

with open(BATCH, "r", encoding="utf-8") as f:
    items = json.load(f)

submitted = []
for it in items:
    name = it["name"]
    payload = {
        "prompt": {
            "2": {
                "class_type": "BSAI_Magi2_Preview",
                "inputs": {
                    "prompt": it["prompt"],
                    "resolution": it["resolution"],
                    "steps": it["steps"],
                    "seed": it["seed"],
                    "wanGP_dir": "",
                    "free_vram_first": True,
                    "video_length": 125,
                    "guidance": 5.0,
                    "audio_guidance": 7.0,
                    "flow_shift": 7.0,
                    "output_dir": "",
                    "profile": 4,
                },
            },
            "3": {
                "class_type": "BSAI_Magi2_Refiner",
                "inputs": {
                    "preview_video_in": ["2", 1],
                    "preview_video": "",
                    "prompt": it["prompt"],
                    "wanGP_dir": "",
                    "free_vram_first": True,
                    "steps": 5,
                    "seed": it["seed"],
                    "resolution": it["refiner_resolution"],
                    "guidance": 2.0,
                    "flow_shift": 5.0,
                    "output_dir": "",
                    "profile": 4,
                },
            },
            "4": {
                "class_type": "SaveVideo",
                "inputs": {
                    "video": ["3", 0],
                    "filename_prefix": f"magi2/batch_{name}",
                    "format": "auto",
                    "codec": "auto",
                },
            },
        },
        "client_id": "magi2-batch",
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request("http://127.0.0.1:8181/prompt", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            resp = json.loads(r.read().decode("utf-8"))
        pid = resp.get("prompt_id")
        errs = resp.get("node_errors") or {}
        print(f"[OK] {name:<20} {pid}  errors={list(errs.keys())}")
        submitted.append({"name": name, "prompt_id": pid})
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "replace")
        print(f"[FAIL] {name} HTTP {e.code}: {txt[:600]}")
    time.sleep(0.5)

with open(PIDLOG, "w", encoding="utf-8") as f:
    json.dump(submitted, f, ensure_ascii=False, indent=2)

print(f"\n已提交 {len(submitted)} 个任务 -> {PIDLOG}")
