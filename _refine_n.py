# -*- coding: utf-8 -*-
"""用指定 refiner 起始噪声档位(0-999)精修同一 preview, 验证"叠影是不是插值初始 latent 留下的"。

用法: python _refine_n.py <块名> <preview 前缀> <noise> [steps] [tag]
"""
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nodes.bridge import build_refiner_config, find_wangp, run_queue  # noqa

ROOT = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig")
PREVIEW_DIR = ROOT / "WanGP" / "outputs"
OUT = ROOT / "ComfyUI" / "output" / "magi2"
PROMPTS = Path(__file__).resolve().parent / "_prompts_storyboard10.txt"


def load_prompts():
    text = PROMPTS.read_text(encoding="utf-8")
    blocks = {}
    for part in re.split(r"(?m)^### ", text):
        if not part.strip():
            continue
        name, _, body = part.partition("\n")
        blocks[name.strip()] = body.strip()
    return blocks


def main():
    block = sys.argv[1]
    hint = sys.argv[2]
    noise = sys.argv[3]
    steps = int(sys.argv[4]) if len(sys.argv) > 4 else 5
    tag = sys.argv[5] if len(sys.argv) > 5 else f"N{noise}"
    os.environ["MAGI2_REFINER_NOISE"] = str(noise)

    cands = [c for c in sorted(PREVIEW_DIR.glob(f"{hint}*.mp4")) if "context" in c.name]
    preview = cands[-1]
    caption = load_prompts()[block]
    print(f"[N] {block} noise={noise} steps={steps} preview={preview.name}", flush=True)
    cfg = build_refiner_config(str(preview), caption, steps=steps, seed=42,
                              guidance=2.0, flow_shift=5.0)
    ok, outs, log = run_queue(find_wangp(str(ROOT)), [cfg], OUT, profile=4,
                              log_cb=lambda s: print(s[-100:], flush=True))
    print("ok=", ok, "outs=", outs, flush=True)
    if outs:
        dst = OUT / f"refine_{block}_{tag}.mp4"
        p = Path(outs[0])
        if p.resolve() != dst.resolve():
            p.replace(dst)
        print("OUT=", dst, flush=True)


if __name__ == "__main__":
    main()
