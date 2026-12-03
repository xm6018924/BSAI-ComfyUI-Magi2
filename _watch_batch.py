# -*- coding: utf-8 -*-
"""批量渲染监控：轮询 6 个任务的完成状态，落盘进度。"""
import json, os, sys, time, urllib.request
from datetime import datetime

BASE = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2"
PIDS = os.path.join(BASE, "_batch_pids.json")
STATUS = os.path.join(BASE, "_batch_status.txt")
RESULT = os.path.join(BASE, "_batch_result.json")
LOGDIR = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\outputs"

with open(PIDS, "r", encoding="utf-8") as f:
    tasks = json.load(f)
_want = set(sys.argv[1:])
if _want:
    tasks = [t for t in tasks if t["name"] in _want]


def w(msg):
    line = f"[{datetime.now():%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(STATUS, "a", encoding="utf-8") as f:
        f.write(line + "\n")


w(f"WATCH START {len(tasks)} tasks")
done = {}
lastnote = ""

while True:
    for t in tasks:
        pid = t["prompt_id"]
        if pid in done:
            continue
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:8181/history/{pid}", timeout=15) as r:
                h = json.loads(r.read().decode("utf-8"))
            if pid in h:
                e = h[pid]
                st = e.get("status", {})
                done[pid] = st.get("status_str")
                w(f"DONE {t['name']} -> {st.get('status_str')} completed={st.get('completed')}")
        except Exception as ex:
            w(f"poll err {t['name']} {type(ex).__name__}")

    if len(done) >= len(tasks):
        with open(RESULT, "w", encoding="utf-8") as f:
            json.dump({"done": done, "tasks": tasks}, f, ensure_ascii=False, indent=2)
        w("ALL FINISHED")
        break

    # 记录 WanGP 侧当前阶段
    try:
        logs = [p for p in os.listdir(LOGDIR) if p.startswith("comfy_magi2_") and p.endswith(".log")]
        if logs:
            newest = max(logs, key=lambda p: os.path.getmtime(os.path.join(LOGDIR, p)))
            with open(os.path.join(LOGDIR, newest), "r", encoding="utf-8", errors="replace") as f:
                tail = [x.strip() for x in f.readlines()[-2:] if x.strip()]
            note = " / ".join(tail)[:200]
            if note != lastnote:
                w(note)
                lastnote = note
    except Exception:
        pass

    time.sleep(120)
