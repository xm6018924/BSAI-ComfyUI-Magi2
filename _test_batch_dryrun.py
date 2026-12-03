# -*- coding: utf-8 -*-
"""调用 ComfyUI 的 BSAI_Magi2_Batch 节点做一次 dry_run, 验证分段解析。
用法: python _test_batch_dryrun.py
"""
import json
import sys
import time
import urllib.request

HOST = "http://127.0.0.1:8181"
ROOT = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2"

prompts = json.load(open(ROOT + r"\_prompts_batch.json", encoding="utf-8"))
if isinstance(prompts, dict):
    prompts = prompts.get("prompts") or prompts.get("segments") or list(prompts.values())

parts = []
for p in prompts:
    parts.append("### " + p["name"] + "\n" + p["prompt"].strip())
script = "\n\n".join(parts)
print(f"[test] script {len(script)} 字符, {len(parts)} 段")

# API 格式: {node_id: {class_type, inputs}}
wf = {
    "1": {
        "class_type": "BSAI_Magi2_Batch",
        "inputs": {
            "script": script,
            "segment_seconds": 10.0,
            "steps": 100,
            "seed": 42,
            "wanGP_dir": "",
            "free_vram_first": True,
            "preview_resolution": "896x512",
            "guidance": 5.0,
            "audio_guidance": 7.0,
            "flow_shift": 7.0,
            "refiner_steps": 5,
            "refiner_guidance": 2.0,
            "refiner_flow_shift": 5.0,
            "output_dir": "",
            "profile": 4,
            "skip_existing": True,
            "only_segments": "",
            "dry_run": True,
        },
    }
}

req = urllib.request.Request(
    HOST + "/prompt",
    data=json.dumps({"prompt": wf, "client_id": "dryrun-test"}).encode(),
    headers={"Content-Type": "application/json"},
)
try:
    resp = json.load(urllib.request.urlopen(req, timeout=60))
except urllib.error.HTTPError as e:
    print("[FAIL] HTTP", e.code, e.read().decode("utf-8", "replace")[:3000])
    sys.exit(1)

pid = resp["prompt_id"]
print("[test] prompt_id", pid)

for _ in range(60):
    time.sleep(1)
    h = json.load(urllib.request.urlopen(HOST + "/history/" + pid, timeout=20))
    if pid in h:
        node_out = h[pid]["outputs"]
        status = h[pid].get("status", {})
        print("[test] status:", status.get("status_str"), "completed:", status.get("completed"))
        for nid, out in node_out.items():
            print(f"[test] node {nid} outputs keys: {list(out.keys())}")
        txt = h[pid].get("outputs", {})
        print(json.dumps(txt, ensure_ascii=False)[:2000])
        break
else:
    print("[test] 超时未完成")
