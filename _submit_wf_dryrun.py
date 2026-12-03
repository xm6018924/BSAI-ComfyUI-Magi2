# -*- coding: utf-8 -*-
"""把修好的工作流按前端映射摊成 API prompt 提交, dry_run 强制 True(不渲染)。
用法: python _submit_wf_dryrun.py <workflow.json>
"""
import json
import sys
import time
import urllib.request

HOST = "http://127.0.0.1:8181"
NODE = "BSAI_Magi2_Batch"
NAMES = [
    "script", "segment_seconds", "steps", "seed", "control_after_generate",
    "wanGP_dir", "free_vram_first", "preview_resolution", "guidance",
    "audio_guidance", "flow_shift", "refiner_steps", "refiner_guidance",
    "refiner_flow_shift", "output_dir", "profile", "skip_existing",
    "only_segments", "dry_run",
]

wf = json.load(open(sys.argv[1], encoding="utf-8"))
node = next(n for n in wf["nodes"] if n.get("type") == NODE)
vals = node["widgets_values"]

inputs = {}
for name, v in zip(NAMES, vals):
    if name == "control_after_generate":
        continue
    inputs[name] = v
inputs["dry_run"] = True          # 只验参数, 不渲染

req = urllib.request.Request(
    HOST + "/prompt",
    data=json.dumps({"prompt": {"1": {"class_type": NODE, "inputs": inputs}},
                     "client_id": "wf-dryrun"}).encode(),
    headers={"Content-Type": "application/json"},
)
try:
    resp = json.load(urllib.request.urlopen(req, timeout=60))
except urllib.error.HTTPError as e:
    print("[FAIL]", e.code)
    print(e.read().decode("utf-8", "replace")[:2000])
    raise SystemExit(1)

pid = resp["prompt_id"]
print("[ok] 提交通过, prompt_id", pid)
for _ in range(30):
    time.sleep(1)
    h = json.load(urllib.request.urlopen(HOST + "/history/" + pid, timeout=20))
    if pid in h:
        print("[ok] 执行状态:", h[pid].get("status", {}).get("status_str"))
        break
