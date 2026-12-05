# -*- coding: utf-8 -*-
"""一次装载, 批量精修指定 preview -> 直接落到 batch_<块>_00001_.mp4。

用法: python _refine_batch_files.py ST03_A:<preview前缀> ST03_B:<preview前缀> ...
"""
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nodes.bridge import build_refiner_config, find_wangp, run_queue  # noqa

ROOT = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig")
OUT = ROOT / "ComfyUI" / "output" / "magi2"
PROMPTS = Path(__file__).resolve().parent / "_prompts_storyboard10.txt"


def short_caption(block):
    text = PROMPTS.read_text(encoding="utf-8")
    for part in re.split(r"(?m)^### ", text):
        name, _, body = part.partition("\n")
        if name.strip() == block:
            m = re.search(r"(?ms)^>>>REFINE\s*$\s*(.+)$", body)
            return (m.group(1).strip() if m else body.strip())
    raise SystemExit(f"没找到块 {block}")


def main():
    specs = [a.split(":", 1) for a in sys.argv[1:]]
    cfgs, names = [], []
    for block, hint in specs:
        cands = [c for c in sorted((ROOT / "WanGP" / "outputs").glob(f"{hint}*.mp4")) if "context" in c.name]
        pre = cands[-1]
        print(f"[batch-refine] {block} <- {pre.name}", flush=True)
        cfgs.append(build_refiner_config(str(pre), short_caption(block), steps=5, seed=42,
                                         guidance=2.0, flow_shift=5.0))
        names.append(block)
    ok, outs, log = run_queue(find_wangp(str(ROOT)), cfgs, OUT, profile=4,
                              log_cb=lambda s: print(s[-100:], flush=True))
    print("ok=", ok, "outs=", len(outs), flush=True)
    for name, o in zip(names, outs):
        dst = OUT / f"batch_{name}_00001_.mp4"
        p = Path(o)
        if p.resolve() != dst.resolve():
            if dst.exists():
                dst.unlink()
            p.replace(dst)
        print("OUT=", dst, flush=True)


if __name__ == "__main__":
    main()
