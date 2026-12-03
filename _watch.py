import json, os, time, urllib.request, urllib.error
from datetime import datetime

PID_FILE = os.path.join(os.environ["TEMP"], "magi2_formal_pid.txt")
STATUS = os.path.join(os.environ["TEMP"], "magi2_formal_status.txt")
RESULT = os.path.join(os.environ["TEMP"], "magi2_formal_result.json")
LOGDIR = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\outputs"

with open(PID_FILE) as f:
    pid = f.read().strip()


def log(msg):
    with open(STATUS, "a", encoding="utf-8") as f:
        f.write(f"[{datetime.now():%H:%M:%S}] {msg}\n")


log(f"START watch {pid}")
deadline = time.time() + 3 * 3600
last_note = ""

while time.time() < deadline:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:8181/history/{pid}", timeout=15) as r:
            h = json.loads(r.read().decode("utf-8"))
        if pid in h:
            e = h[pid]
            st = e.get("status", {})
            log(f"DONE status={st.get('status_str')} completed={st.get('completed')}")
            with open(RESULT, "w", encoding="utf-8") as f:
                json.dump(e, f, ensure_ascii=False, indent=2)
            break
    except Exception as ex:
        log(f"poll err {type(ex).__name__}")

    # 记录 WanGP 侧进度
    try:
        logs = [p for p in os.listdir(LOGDIR) if p.startswith("comfy_magi2_") and p.endswith(".log")]
        if logs:
            newest = max(logs, key=lambda p: os.path.getmtime(os.path.join(LOGDIR, p)))
            with open(os.path.join(LOGDIR, newest), "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()[-3:]
            note = " / ".join(x.strip() for x in lines if x.strip())[:180]
            if note != last_note:
                log(note)
                last_note = note
    except Exception:
        pass

    time.sleep(60)

else:
    log("TIMEOUT 3h")

log("WATCHER EXIT")
