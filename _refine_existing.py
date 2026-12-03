# -*- coding: utf-8 -*-
"""
补 refiner: 把已经渲好的 preview 成片直接精修到 1080p, 不重跑 100 步采样。

用在这里是因为 Batch 节点在续接模式下漏跑了 refiner —— preview 已经花掉
近两小时, 重渲不值当, 直接对现成 preview 补一刀精修即可。
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nodes.bridge import build_refiner_config, find_wangp, run_queue  # noqa: E402

OUT = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\output\magi2")
PREVIEW_DIR = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\outputs")
PROMPTS = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\_prompts_storyboard10.txt")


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
    # name, preview 文件名前缀
    jobs = [
        ("ST01_A", "2026-12-03-17h40m58s_seed42"),
        ("ST01_B", "2026-12-03-18h35m29s_seed42"),
    ]
    prompts = load_prompts()
    wangp = find_wangp(None)
    print("WanGP:", wangp)

    cfgs, names = [], []
    for name, prefix in jobs:
        hits = list(PREVIEW_DIR.glob(prefix + "*.mp4"))
        if not hits:
            print(f"[MISS] {name} <- {prefix}")
            continue
        dst_final = OUT / f"batch_{name}_00001_.mp4"
        if dst_final.exists():
            print(f"[SKIP] {name} 已有成品")
            continue
        cfgs.append(build_refiner_config(str(hits[0]), prompts[name], steps=5,
                                         seed=42, guidance=2.0, flow_shift=5.0))
        names.append((name, hits[0]))
        print(f"[PLAN] {name} <- {hits[0].name}")

    if not cfgs:
        print("没有要精修的段")
        return

    ok, outs, log = run_queue(wangp, cfgs, OUT, profile=4,
                              log_cb=lambda s: print(s) if "it/s" not in s else None)
    print("run_queue ok:", ok, "outs:", len(outs))
    tail = log[-1200:] if log else ""
    print(tail)

    for (name, _src), o in zip(names, outs):
        o = Path(o)
        if not o.exists():
            print(f"[FAIL] {name}: 输出不存在 {o}")
            continue
        dst = OUT / f"batch_{name}_00001_.mp4"
        if dst.exists():
            dst.unlink()
        o.replace(dst)
        print(f"[OK] {name} -> {dst.name}  {dst.stat().st_size/2**20:.1f} MB")


if __name__ == "__main__":
    main()
