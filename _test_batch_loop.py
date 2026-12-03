# -*- coding: utf-8 -*-
"""端到端验证 BSAI_Magi2_Batch 的自动连跑: 2 段, 4 步(黑屏但流程完整), 输出到 _batchtest。
用法: python _test_batch_loop.py
"""
import json
import time
import urllib.request

HOST = "http://127.0.0.1:8181"
OUT = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\output\magi2\_batchtest"

script = """### T1_loop_a
A red rubber ball resting on a wooden table, static camera, soft window light.
Ambient sound: quiet room tone.

### T2_loop_b
A blue ceramic cup on a white counter, slow push-in, morning light.
Ambient sound: faint birdsong outside."""

wf = {
    "1": {
        "class_type": "BSAI_Magi2_Batch",
        "inputs": {
            "script": script,
            "segment_seconds": 10.0,
            "steps": 4,
            "seed": 42,
            "wanGP_dir": "",
            "free_vram_first": True,
            "preview_resolution": "896x512",
            "guidance": 5.0,
            "audio_guidance": 7.0,
            "flow_shift": 7.0,
            "refiner_steps": 1,
            "refiner_guidance": 2.0,
            "refiner_flow_shift": 5.0,
            "output_dir": OUT,
            "profile": 4,
            "skip_existing": False,
            "only_segments": "",
            "dry_run": False,
        },
    }
}

req = urllib.request.Request(
    HOST + "/prompt",
    data=json.dumps({"prompt": wf, "client_id": "loop-test"}).encode(),
    headers={"Content-Type": "application/json"},
)
try:
    resp = json.load(urllib.request.urlopen(req, timeout=60))
except urllib.error.HTTPError as e:
    print("[FAIL]", e.code, e.read().decode("utf-8", "replace")[:2000])
    raise SystemExit(1)

pid = resp["prompt_id"]
print("[loop] prompt_id", pid, flush=True)
t0 = time.time()

while True:
    time.sleep(20)
    try:
        q = json.load(urllib.request.urlopen(HOST + "/queue", timeout=20))
    except Exception:
        q = {}
    running = len(q.get("queue_running", []))
    pending = len(q.get("queue_pending", []))
    h = json.load(urllib.request.urlopen(HOST + "/history/" + pid, timeout=20))
    el = int(time.time() - t0)
    print(f"[loop] {el}s running={running} pending={pending} done={pid in h}", flush=True)
    if pid in h:
        st = h[pid].get("status", {})
        print("[loop] status:", st.get("status_str"), "completed:", st.get("completed"))
        break
    if running == 0 and pending == 0 and el > 60:
        print("[loop] 队列空了但 history 没有结果, 可能失败")
        break
