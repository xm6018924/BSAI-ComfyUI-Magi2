# -*- coding: utf-8 -*-
"""
补精修: 把已经渲好的 preview 逐个补 refiner 并落盘成 batch_<块名>_00001_.mp4。

用于续接模式中途被打断、preview 已经产出但没走到 refiner 的情况 —— 重跑 100 步
采样是 47 分钟一块, 直接对现成 preview 补 5 步精修只要 8 分钟左右。

用法:
    python _refine_backlog.py            # 按下面的 JOBS 跑
    python _refine_backlog.py --list     # 只看计划
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nodes.bridge import build_refiner_config, find_wangp, run_queue  # noqa: E402

OUT = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\output\magi2")
PREVIEW_DIR = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\outputs")
PROMPTS = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\_prompts_storyboard10.txt")

# (块名, preview 文件名前缀)
JOBS = [
    ("ST02_A", "2026-12-04-10h36m52s_seed42"),
    ("ST02_B", "2026-12-04-11h31m58s_seed42"),
    ("ST03_A", "2026-12-04-12h24m51s_seed42"),
    ("ST03_B", "2026-12-04-13h19m45s_seed42"),
    ("ST04_A", "2026-12-04-14h13m15s_seed42"),
]


def load_prompts():
    import re
    text = PROMPTS.read_text(encoding="utf-8")
    blocks = {}
    for part in re.split(r"(?m)^### ", text):
        if not part.strip():
            continue
        name, _, body = part.partition("\n")
        blocks[name.strip()] = body.strip()
    return blocks


def main():
    list_only = "--list" in sys.argv
    prompts = load_prompts()
    wangp = find_wangp(None)
    print("WanGP:", wangp, flush=True)

    cfgs, names = [], []
    for name, prefix in JOBS:
        hits = sorted(PREVIEW_DIR.glob(prefix + "*.mp4"))
        if not hits:
            print(f"[MISS] {name} <- {prefix}", flush=True)
            continue
        dst_final = OUT / f"batch_{name}_00001_.mp4"
        if dst_final.exists():
            print(f"[SKIP] {name} 已有成品", flush=True)
            continue
        if name not in prompts:
            print(f"[MISS] {name} 在 _prompts_storyboard10.txt 里找不到", flush=True)
            continue
        cfgs.append(build_refiner_config(str(hits[0]), prompts[name], steps=5,
                                         seed=42, guidance=2.0, flow_shift=5.0))
        names.append((name, hits[0]))
        print(f"[PLAN] {name} <- {hits[0].name}", flush=True)

    if not cfgs:
        print("没有要精修的段", flush=True)
        return
    if list_only:
        print(f"共 {len(cfgs)} 段待精修", flush=True)
        return

    ok, outs, log = run_queue(wangp, cfgs, OUT, profile=4,
                              log_cb=lambda s: print(s, flush=True) if "it/s" not in s else None)
    print(f"run_queue ok={ok} outs={len(outs)}", flush=True)
    if log:
        print(log[-1500:], flush=True)

    for (name, src), o in zip(names, outs):
        o = Path(o)
        if not o.exists():
            print(f"[FAIL] {name}: 输出不存在 {o}", flush=True)
            continue
        dst = OUT / f"batch_{name}_00001_.mp4"
        if dst.exists():
            dst.unlink()
        o.replace(dst)
        print(f"[OK] {name} -> {dst.name}  {dst.stat().st_size/2**20:.1f} MB", flush=True)


if __name__ == "__main__":
    t0 = time.time()
    main()
    print(f"elapsed {time.time() - t0:.0f}s", flush=True)
