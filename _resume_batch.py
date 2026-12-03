# -*- coding: utf-8 -*-
"""补跑指定片段：从 _prompts_batch.json 里挑选 name 提交。用法: python _resume_batch.py B2_chase_10_20 B3_chase_20_30"""
import json, os, sys, urllib.request, urllib.error, time

BASE = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2"
BATCH = os.path.join(BASE, "_prompts_batch.json")
PIDLOG = os.path.join(BASE, "_batch_pids.json")

want = sys.argv[1:]
with open(BATCH, "r", encoding="utf-8") as f:
    items = [x for x in json.load(f) if not want or x["name"] in want]

print(f"待提交 {len(items)} 条: {[x['name'] for x in items]}")

submitted = []
for it in items:
    name = it["name"]
    payload = {
        "prompt": {
            "2": {"class_type": "BSAI_Magi2_Preview", "inputs": {
                "prompt": it["prompt"], "resolution": it["resolution"], "steps": it["steps"],
                "seed": it["seed"], "wanGP_dir": "", "free_vram_first": True,
                "video_length": 125, "guidance": 5.0, "audio_guidance": 7.0,
                "flow_shift": 7.0, "output_dir": "", "profile": 4}},
            "3": {"class_type": "BSAI_Magi2_Refiner", "inputs": {
                "preview_video_in": ["2", 1], "preview_video": "", "prompt": it["prompt"],
                "wanGP_dir": "", "free_vram_first": True, "steps": 5, "seed": it["seed"],
                "resolution": it["refiner_resolution"], "guidance": 2.0, "flow_shift": 5.0,
                "output_dir": "", "profile": 4}},
            "4": {"class_type": "SaveVideo", "inputs": {
                "video": ["3", 0], "filename_prefix": f"magi2/batch_{name}",
                "format": "auto", "codec": "auto"}},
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
        print(f"[FAIL] {name} HTTP {e.code}: {e.read().decode('utf-8','replace')[:500]}")
    time.sleep(0.5)

# 合并进 pid 记录
try:
    with open(PIDLOG, "r", encoding="utf-8") as f:
        old = json.load(f)
except Exception:
    old = []
names = {x["name"] for x in submitted}
merged = [x for x in old if x["name"] not in names] + submitted
with open(PIDLOG, "w", encoding="utf-8") as f:
    json.dump(merged, f, ensure_ascii=False, indent=2)
print(f"已提交 {len(submitted)} 个 -> {PIDLOG}")
