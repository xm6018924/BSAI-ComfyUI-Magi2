# -*- coding: utf-8 -*-
"""等 ComfyUI 起来后, 把 ST02-ST10 的 18 个块排进渲染队列(续接开启, 断点续跑)。"""

import json
import sys
import time
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8181"
SCRIPT = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\_prompts_storyboard10.txt")


def ready(timeout=600):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(BASE + "/system_stats", timeout=5)
            return True
        except Exception:
            time.sleep(6)
    return False


def main():
    if not ready():
        sys.exit("ComfyUI 8181 没起来")
    script = SCRIPT.read_text(encoding="utf-8")
    payload = {"1": {"class_type": "BSAI_Magi2_Batch", "inputs": {
        "script": script, "segment_seconds": 10.0, "steps": 100, "seed": 42,
        "wanGP_dir": "", "free_vram_first": True,
        "auto_segment_seconds": False, "chain_segments": True,
        "dry_run": False, "allow_single_segment": True, "skip_existing": True,
        "only_segments": "ST01,ST02,ST03,ST04,ST05,ST06,ST07,ST08,ST09,ST10",
        "profile": 4, "preview_resolution": "896x512", "refiner_steps": 5,
        "guidance": 5.0, "audio_guidance": 7.0, "flow_shift": 7.0,
        "refiner_flow_shift": 5.0}}}
    req = urllib.request.Request(BASE + "/prompt",
                                 data=json.dumps({"prompt": payload, "client_id": "rest"}).encode(),
                                 headers={"Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=40))
    print("queued:", r)


if __name__ == "__main__":
    main()
