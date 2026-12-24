# -*- coding: utf-8 -*-
"""出片罗盘 —— Magi-2 分镜渲染进度看板

只读本地文件和 ComfyUI 队列接口, 生成一个自刷新的单页 HTML。
由 tools/magi2_watchdog.ps1 每轮调用一次, 也可手动:
    python _compass.py
输出: <ComfyUI>/output/magi2/_出片罗盘.html (每 120 秒自刷新)
"""

import glob
import html
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, date
from pathlib import Path

_PLUGIN = Path(__file__).resolve().parent.parent
_COMFY = _PLUGIN.parent.parent
ROOT = _COMFY.parent
OUT_DIR = ROOT / "ComfyUI" / "output" / "magi2"
WAN_OUT = ROOT / "WanGP" / "outputs"
_USER_DIR = ROOT / "ComfyUI" / "user"
WATCH_LOG = _USER_DIR / "magi2_watchdog.log"
HTML_OUT = OUT_DIR / "_出片罗盘.html"
QUEUE_URL = "http://127.0.0.1:8181/queue"

STEPS_PREVIEW = 100
STEPS_REFINER = 5
MIN_PER_PREVIEW = 47.0     # 10:37→11:32 这类实测
MIN_PER_REFINER = 8.5
BLOCKS = [(f"ST{n:02d}", side) for n in range(1, 11) for side in ("A", "B")]


def esc(x):
    return html.escape(str(x))


def newest_log():
    logs = sorted(WAN_OUT.glob("comfy_magi2_*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    return logs[0] if logs else None


def parse_log(path):
    """返回 dict: step/total/elapsed/eta/speed/phase/done"""
    info = {"step": 0, "total": 0, "elapsed": "", "eta": "", "speed": "", "phase": "", "done": False}
    if not path or not path.exists():
        return info
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return info
    tail = text[-4000:]
    m = list(re.finditer(r"(\d+)/(\d+) \[(\d+:\d+)<(\d+:\d+), ([0-9.]+)s/it\]", tail))
    if m:
        last = m[-1]
        info.update(step=int(last.group(1)), total=int(last.group(2)),
                    elapsed=last.group(3), eta=last.group(4), speed=last.group(5))
        info["done"] = info["step"] >= info["total"] > 0
    if "VAE Decoding" in tail[-600:]:
        info["phase"] = "VAE 解码"
    elif "Encoding Text Prompt" in tail[-1500:]:
        info["phase"] = "文本编码"
    elif m:
        info["phase"] = "采样中" if not info["done"] else "采样完成"
    return info


def done_blocks():
    out = {}
    for name, side in BLOCKS:
        hits = sorted(OUT_DIR.glob(f"batch_{name}_{side}_*.mp4"))
        if hits:
            f = hits[-1]
            out[f"{name}_{side}"] = (f.stat().st_size / 2**20, f.stat().st_mtime)
    return out


def preview_files_today():
    today = date.today()
    res = []
    for f in WAN_OUT.glob("*.mp4"):
        t = datetime.fromtimestamp(f.stat().st_mtime)
        if t.date() == today:
            res.append((t, f.name, f.stat().st_size / 2**20))
    return sorted(res)


def queue_state():
    try:
        with urllib.request.urlopen(QUEUE_URL, timeout=4) as r:
            q = json.loads(r.read().decode("utf-8"))
        return len(q.get("queue_running") or []), len(q.get("queue_pending") or [])
    except Exception:
        return None, None


def assemble_state():
    sbs = {}
    for n in range(1, 11):
        p = OUT_DIR / f"storyboard{n:02d}_15s.mp4"
        sbs[n] = p.exists() and (p.stat().st_size / 2**20, p.stat().st_mtime) or None
    full = OUT_DIR / "storyboard10_full_150s.mp4"
    return sbs, (full.exists() and (full.stat().st_size / 2**20, full.stat().st_mtime) or None)


def log_timeline():
    today = date.today()
    rows = []
    for f in sorted(WAN_OUT.glob("comfy_magi2_*.log")):
        st = datetime.fromtimestamp(f.stat().st_mtime)
        if st.date() != today:
            continue
        name = f.name
        m = re.search(r"(\d{8})_(\d{2})(\d{2})(\d{2})", name)
        if not m:
            continue
        start = datetime(int(m.group(1)[:4]), int(m.group(1)[4:6]), int(m.group(1)[6:]), int(m.group(2)), int(m.group(3)))
        info = parse_log(f)
        rows.append({"start": start.strftime("%H:%M"), "end": st.strftime("%H:%M"),
                     "min": round((st - start).total_seconds() / 60, 1),
                     "total": info["total"], "step": info["step"], "done": info["done"]})
    return rows


def watchdog_tail(n=6):
    if not WATCH_LOG.exists():
        return []
    try:
        lines = WATCH_LOG.read_text(encoding="utf-8", errors="ignore").strip().splitlines()
    except Exception:
        return []
    return lines[-n:]


def main():
    now = datetime.now()
    done = done_blocks()
    prev = preview_files_today()
    qrun, qpend = queue_state()
    lg = newest_log()
    info = parse_log(lg)
    sbs, full = assemble_state()

    n_done = len(done)
    # 当前块: 本轮从 START_IDX 起逐块跑, 已产出 n_prev 个 preview, 正在跑的那个是下一个
    start_idx = int(os.environ.get("COMPASS_START", "0"))
    alive = False
    if lg:
        ago = (datetime.now() - datetime.fromtimestamp(lg.stat().st_mtime)).total_seconds()
        alive = (qrun == 1) or ago < 240
    # 逐块 preview→精修→落盘, 已落盘 n_done 块, 正在做的是第 n_done 块
    idx = max(start_idx, n_done)
    idx = max(0, min(idx, 19))

    # 补精修阶段(后台 _refine_backlog.py 在跑): 进度看它自己的日志, 当前 = 第一个没落盘的块
    rlog = _USER_DIR / "refine_backlog.log"
    refining = False
    if rlog.exists():
        rt = rlog.read_text(encoding="utf-8", errors="ignore")
        refining = ("elapsed" not in rt[-300:]) and \
                   (datetime.now() - datetime.fromtimestamp(rlog.stat().st_mtime)).total_seconds() < 900
    if refining:
        m2 = list(re.finditer(r"(\d+)/(\d+) \[(\d+:\d+)<(\d+:\d+), ([0-9.]+)s/it\]", rt[-2000:]))
        if m2:
            l2 = m2[-1]
            info.update(step=int(l2.group(1)), total=int(l2.group(2)), elapsed=l2.group(3),
                        eta=l2.group(4), speed=l2.group(5), phase="补精修")
        keys = [f"{n}_{s}" for n, s in BLOCKS]
        miss = [i for i, k in enumerate(keys) if k not in done]
        if miss:
            idx = miss[0]
    cur = BLOCKS[idx]
    cur_key = f"{cur[0]}_{cur[1]}"

    steps_left = max(0, (info["total"] or STEPS_PREVIEW) - info["step"])
    per_step = float(info["speed"] or 27.5)
    cur_left = steps_left * per_step / 60 + (3 if not info["done"] else 0)
    remain_blocks = max(0, 20 - n_done - 1)
    eta_min = cur_left + remain_blocks * (MIN_PER_PREVIEW + MIN_PER_REFINER)
    pct = int(round(n_done / 20 * 100))

    R = 78
    circ = 2 * 3.14159 * R


    def chip(name, side):
        key = f"{name}_{side}"
        if key in done:
            mb, mt = done[key]
            return (f'<div class="cell ok"><span class="tag">{side}</span>'
                    f'<span class="main">{mb:.1f} MB</span>'
                    f'<span class="sub">{datetime.fromtimestamp(mt):%H:%M}</span></div>')
        if key == cur_key:
            return (f'<div class="cell run"><span class="tag">{side}</span>'
                    f'<span class="main">{info["step"]}/{info["total"] or STEPS_PREVIEW}</span>'
                    f'<span class="sub">{esc(info["phase"] or "渲染中")}</span></div>')
        return (f'<div class="cell todo"><span class="tag">{side}</span>'
                f'<span class="main">待渲</span><span class="sub">&nbsp;</span></div>')

    rows_html = []
    for n in range(1, 11):
        name = f"ST{n:02d}"
        sb = sbs.get(n)
        sb_html = (f'<span class="sb ok">15s {sb[0]:.1f}MB</span>' if sb
                   else '<span class="sb">15s 未拼</span>')
        rows_html.append(
            f'<div class="row"><div class="rname"><span class="stname">{name}</span>{sb_html}</div>'
            f'<div class="cells">{chip(name, "A")}{chip(name, "B")}</div></div>')

    tl = log_timeline()
    maxmin = max([r["min"] for r in tl] + [50])
    tl_html = "".join(
        f'<div class="tl"><span class="tlt">{esc(r["start"])}→{esc(r["end"])}</span>'
        f'<span class="tlbar"><i style="width:{max(6, r["min"] / maxmin * 100):.0f}%"></i></span>'
        f'<span class="tlm">{r["total"]} 步 · {r["min"]:.0f} 分 · {esc(str(r["step"]))}/{r["total"]}</span></div>'
        for r in tl)

    wd_html = "".join(f"<li>{esc(x)}</li>" for x in watchdog_tail())
    qtxt = "队列离线" if qrun is None else f"运行 {qrun} · 排队 {qpend}"

    html_doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="120">
<title>Magi-2 出片罗盘</title>
<style>
:root{{--bg:#0b0f14;--card:#141b23;--line:#22303d;--txt:#d8e2ec;--dim:#7f93a8;
--ok:#3ddc84;--run:#ffb020;--todo:#3a4a5a;--accent:#5ac8fa}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--txt);
font-family:"Noto Sans SC","Microsoft YaHei",system-ui,sans-serif}}
header{{position:sticky;top:0;z-index:9;background:rgba(11,15,20,.92);
backdrop-filter:blur(8px);border-bottom:1px solid var(--line);padding:14px 22px;
display:flex;align-items:center;gap:18px}}
h1{{font-size:17px;margin:0;font-weight:600;letter-spacing:.5px}}
h1 small{{color:var(--dim);font-weight:400;margin-left:8px;font-size:12px}}
.badge{{margin-left:auto;font-size:12px;color:var(--dim);border:1px solid var(--line);
border-radius:20px;padding:5px 12px}}
.wrap{{padding:22px;max-width:1180px;margin:0 auto}}
.top{{display:grid;grid-template-columns:230px 1fr;gap:22px;margin-bottom:22px}}
.ring{{background:var(--card);border:1px solid var(--line);border-radius:16px;
padding:18px;display:flex;flex-direction:column;align-items:center;justify-content:center}}
.ring svg{{width:180px;height:180px}}
.ring .num{{position:absolute;text-align:center}}
.rlabel{{margin-top:10px;color:var(--dim);font-size:13px}}
.cur{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px 22px}}
.cur h2{{margin:0 0 12px;font-size:15px;font-weight:600;color:var(--accent)}}
.kv{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}}
.kv div{{background:#101821;border:1px solid var(--line);border-radius:10px;padding:11px 13px}}
.kv b{{display:block;font-size:19px;margin-bottom:3px}}
.kv span{{color:var(--dim);font-size:12px}}
.bar{{height:9px;background:#101821;border:1px solid var(--line);border-radius:6px;overflow:hidden;margin-top:14px}}
.bar i{{display:block;height:100%;background:linear-gradient(90deg,#ffb020,#ff7a45);
width:{info["step"] / max(1, info["total"] or STEPS_PREVIEW) * 100:.1f}%}}
.grid{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px 18px}}
.grid h2{{margin:0 0 12px;font-size:15px;font-weight:600;color:var(--accent)}}
.row{{display:grid;grid-template-columns:150px 1fr;align-items:center;gap:12px;
padding:7px 0;border-bottom:1px dashed #1b2530}}
.row:last-child{{border-bottom:0}}
.rname{{display:flex;flex-direction:column;gap:3px}}
.stname{{font-size:14px;font-weight:600}}
.sb{{font-size:11px;color:var(--todo)}}
.sb.ok{{color:var(--ok)}}
.cells{{display:grid;grid-template-columns:1fr 1fr;gap:10px}}
.cell{{border:1px solid var(--line);border-radius:10px;padding:8px 12px;background:#101821;
display:grid;grid-template-columns:auto 1fr auto;gap:8px;align-items:center}}
.cell .tag{{font-size:11px;color:var(--dim);border:1px solid var(--line);border-radius:6px;
padding:1px 6px}}
.cell .main{{font-size:13px}}
.cell .sub{{font-size:11px;color:var(--dim)}}
.cell.ok{{border-color:#1f5138;background:#0e1b15}} .cell.ok .main{{color:var(--ok)}}
.cell.run{{border-color:#5a4114;background:#1b1509}} .cell.run .main{{color:var(--run)}}
.cell.todo{{opacity:.55}}
.two{{display:grid;grid-template-columns:1fr 1fr;gap:22px;margin-top:22px}}
.panel{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px 18px}}
.panel h2{{margin:0 0 12px;font-size:15px;font-weight:600;color:var(--accent)}}
.tl{{display:grid;grid-template-columns:98px 1fr 150px;gap:10px;align-items:center;
padding:5px 0;font-size:12px}}
.tlt{{color:var(--dim)}}
.tlbar{{height:8px;background:#101821;border:1px solid var(--line);border-radius:5px;overflow:hidden}}
.tlbar i{{display:block;height:100%;background:#2d6cdf}}
.tlm{{color:var(--dim);text-align:right}}
ul.log{{margin:0;padding-left:18px;font-size:12px;color:var(--dim);line-height:1.8}}
.foot{{margin-top:22px;color:#4d5f70;font-size:11px;text-align:center}}
</style></head><body>
<header><h1>Magi-2 出片罗盘<small>10 分镜 × 2 块 = 20 块 · 每块 10 秒</small></h1>
<span class="badge">{qtxt}</span><span class="badge">刷新 {now:%H:%M:%S}</span></header>
<div class="wrap">
<div class="top">
  <div class="ring">
    <div style="position:relative;display:flex;align-items:center;justify-content:center">
      <svg viewBox="0 0 180 180">
        <circle cx="90" cy="90" r="{R}" fill="none" stroke="#1b2530" stroke-width="12"/>
        <circle cx="90" cy="90" r="{R}" fill="none" stroke="url(#g)" stroke-width="12"
         stroke-dasharray="{circ * pct / 100:.1f} {circ:.1f}"
         transform="rotate(-90 90 90)"/>
        <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stop-color="#3ddc84"/><stop offset="1" stop-color="#5ac8fa"/>
        </linearGradient></defs>
      </svg>
      <div class="num"><div style="font-size:34px;font-weight:700">{n_done}<span
       style="font-size:17px;color:var(--dim)">/20</span></div>
       <div style="font-size:12px;color:var(--dim)">已出片</div></div>
    </div>
    <div class="rlabel">15 秒拼片 {sum(1 for v in sbs.values() if v)}/10 · 150 秒总片 {"已出" if full else "未出"}</div>
  </div>
  <div class="cur">
    <h2>当前：{esc(cur_key)}　{esc(info["phase"] or "等待中")}</h2>
    <div class="kv">
      <div><b>{info["step"]}/{info["total"] or STEPS_PREVIEW}</b><span>采样步数</span></div>
      <div><b>{esc(info["speed"] or "-")}s</b><span>单步耗时</span></div>
      <div><b>{esc(info["eta"] or "-")}</b><span>本块剩余</span></div>
      <div><b>{eta_min / 60:.1f}h</b><span>全部预计</span></div>
    </div>
    <div class="bar"><i></i></div>
    <div style="margin-top:10px;font-size:12px;color:var(--dim)">
      今日已产出 preview {len(prev)} 个 · 当前块已跑 {esc(info["elapsed"] or "-")} ·
      预计完成 {esc((now).strftime("%m-%d"))} {esc((datetime.fromtimestamp(now.timestamp() + eta_min * 60)).strftime("%H:%M"))}
    </div>
  </div>
</div>
<div class="grid"><h2>20 块进度</h2>{"".join(rows_html)}</div>
<div class="two">
  <div class="panel"><h2>今日渲染时间线</h2>{"".join(tl_html) or '<span class="sb">今天还没有日志</span>'}</div>
  <div class="panel"><h2>守护日志</h2><ul class="log">{wd_html or "<li>暂无</li>"}</ul></div>
</div>
<div class="foot">由 tools/_compass.py 生成 · 每 120 秒自刷新 · 数据源：ComfyUI/output/magi2 + WanGP/outputs + 8181 队列</div>
</div></body></html>"""

    HTML_OUT.parent.mkdir(parents=True, exist_ok=True)
    HTML_OUT.write_text(html_doc, encoding="utf-8")
    print(f"[compass] {now:%H:%M:%S} 出片 {n_done}/20 当前 {cur_key} "
          f"{info['step']}/{info['total'] or STEPS_PREVIEW} -> {HTML_OUT.name}")


if __name__ == "__main__":
    main()
