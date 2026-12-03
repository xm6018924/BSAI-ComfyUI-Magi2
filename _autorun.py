# -*- coding: utf-8 -*-
"""Magi2 十段分镜全自动渲染总控。

独立进程运行, 不依赖 ComfyUI 前端:
  1. 先单独跑 分镜01, 验证 189 帧(15s) 这个非训练长度能不能出片
  2. 成功 -> 连跑全部 10 段
  3. 如果 189 帧失败 -> 自动降级成 125 帧(10s, 模型训练长度) 重跑全部
  4. 任何阶段 ComfyUI 挂了就拉起来再续(skip_existing 保证不重跑已完成段)

状态写在 _render_status.txt, 结束写 _render_done.json, 日志在 _render_autorun.log。
"""
import glob
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

HOST = "http://127.0.0.1:8181"
BASE = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2"
OUTDIR = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\output\magi2"
SCRIPT_TXT = os.path.join(BASE, "_user_script.txt")
STATUS = os.path.join(BASE, "_render_status.txt")
DONE = os.path.join(BASE, "_render_done.json")
LOG = os.path.join(BASE, "_render_autorun.log")
BAT = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\BSAI-Python3.13.12+pytorch2.11+Cu130-8181.bat"
WD = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig"

SEGS = [f"分镜{i:02d}" for i in range(1, 11)]


def log(msg):
    line = f"[{time.strftime('%m-%d %H:%M:%S')}] {msg}"
    try:
        with open(STATUS, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def api(path, payload=None, timeout=30):
    url = HOST + path
    if payload is None:
        return json.load(urllib.request.urlopen(url, timeout=timeout))
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def server_up():
    try:
        api("/system_stats", timeout=5)
        return True
    except Exception:
        return False


def ensure_server(rounds=40):
    if server_up():
        return True
    log("ComfyUI 无响应, 正在拉起")
    try:
        subprocess.Popen(["cmd.exe", "/c", f'"{BAT}"'], cwd=WD,
                         creationflags=0x08000000,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        log(f"启动失败: {e}")
    for _ in range(rounds):
        time.sleep(10)
        if server_up():
            log("ComfyUI 已就绪")
            return True
    log("ComfyUI 起不来")
    return False


def done_file(name):
    hits = glob.glob(os.path.join(OUTDIR, f"batch_{name}_*.mp4"))
    hits = [h for h in hits if os.path.getsize(h) > 1024 * 1024]
    return hits[0] if hits else None


def make_inputs(only, auto):
    script = open(SCRIPT_TXT, encoding="utf-8").read()
    return {
        "script": script,
        "segment_seconds": 10.0,          # auto 模式下的回退值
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
        "only_segments": only,
        "dry_run": False,
        "strip_at_refs": True,
        "allow_single_segment": False,
        "auto_segment_seconds": auto,
    }


def submit(inputs, tries=3):
    for i in range(tries):
        try:
            r = api("/prompt", {"prompt": {"1": {"class_type": "BSAI_Magi2_Batch",
                                                 "inputs": inputs}},
                                "client_id": "autorun"}, timeout=90)
            return r["prompt_id"]
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:600]
            log(f"提交被拒({e.code}): {body}")
            if i == tries - 1:
                return None
            time.sleep(10)
        except Exception as e:
            log(f"提交异常({i+1}/{tries}): {e}")
            time.sleep(15)
    return None


def wait_prompt(pid, max_hours=6.0):
    """返回 ok / failed / lost。lost = 服务端重启把队列丢了。"""
    t0 = time.time()
    idle = 0
    down = 0
    while time.time() - t0 < max_hours * 3600:
        time.sleep(30)
        try:
            h = api(f"/history/{pid}", timeout=20)
            if pid in h:
                st = h[pid].get("status", {})
                ok = st.get("status_str") == "success" and st.get("completed")
                return "ok" if ok else "failed"
            q = api("/queue", timeout=20)
            running = len(q.get("queue_running") or [])
            pending = len(q.get("queue_pending") or [])
            down = 0
            if running == 0 and pending == 0:
                idle += 1
                if idle >= 20:                       # 空转 10 分钟
                    log("队列空转 10 分钟, 判定任务丢失")
                    return "lost"
            else:
                idle = 0
        except Exception:
            down += 1
            if down >= 3:
                log("连续 3 次连不上服务端")
                return "lost"
    return "failed"


def run_batch(only, auto, label, max_rounds=8):
    """反复提交直到 only 指定的段全部有产物。skip_existing 保证已完成段不重跑。"""
    want = [s for s in (SEGS if not only else [SEGS[int(i) - 1] for i in only.split(",")])]
    for rnd in range(1, max_rounds + 1):
        missing = [s for s in want if not done_file(s)]
        if not missing:
            log(f"{label}: 全部完成 ({len(want)} 段)")
            return True
        if not ensure_server():
            return False
        log(f"{label} 第 {rnd} 轮提交, 待跑: {', '.join(missing)}")
        pid = submit(make_inputs(only, auto))
        if not pid:
            log("提交失败, 稍后重试")
            time.sleep(60)
            continue
        res = wait_prompt(pid)
        log(f"{label} 第 {rnd} 轮结束: {res}")
        if res == "lost":
            time.sleep(20)
    return all(done_file(s) for s in want)


def main():
    open(STATUS, "a", encoding="utf-8").close()
    log("=" * 60)
    log("十段分镜自动渲染启动 (MAGI-2 单次 10s/125帧, 按脚本切段后逐段渲)")
    if not ensure_server():
        log("服务端起不来, 退出")
        return

    ok_all = run_batch("", True, "全量")

    summary = {
        "finished_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "mode": "125frames_10s",
        "ok": bool(ok_all),
        "files": {s: done_file(s) for s in SEGS},
        "missing": [s for s in SEGS if not done_file(s)],
    }
    with open(DONE, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    log(f"全部结束: ok={ok_all}, 缺 {summary['missing']}")
    log("=" * 60)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        log("总控异常: " + traceback.format_exc()[-1500:])
        sys.exit(1)
