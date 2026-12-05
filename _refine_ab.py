# -*- coding: utf-8 -*-
"""同一 preview 用两套 refiner 参数各出一片, 判断"半透明层"是 refiner 造成的还是 preview 就有的。

用法: python _refine_ab.py <块名> <preview 时间戳前缀>
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nodes.bridge import build_refiner_config, find_wangp, run_queue  # noqa

ROOT = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig")
PREVIEW_DIR = ROOT / "WanGP" / "outputs"
OUT = ROOT / "ComfyUI" / "output" / "magi2"
PROMPTS = Path(__file__).resolve().parent / "_prompts_storyboard10.txt"

ARMS = [
    ("R5", 5, 2.0, 5.0),    # 官方默认
    ("R12", 12, 3.0, 3.0),  # 候选加固: 多步 / 更强 text 引导 / 更保守 flow
]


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
    cands = [c for c in sorted(PREVIEW_DIR.glob(f"{hint}*.mp4")) if "context" in c.name]
    if not cands:
        raise SystemExit("没有 preview")
    preview = cands[-1]
    caption = load_prompts()[block]
    print(f"[AB] {block} <- {preview.name}", flush=True)
    cfgs, tags = [], []
    for tag, steps, g, flow in ARMS:
        cfgs.append(build_refiner_config(str(preview), caption, steps=steps,
                                         seed=42, guidance=g, flow_shift=flow))
        tags.append(tag)
        print(f"  arm {tag}: steps={steps} g={g} flow={flow}", flush=True)
    ok, outs, log = run_queue(find_wangp(str(ROOT)), cfgs, OUT, profile=4,
                              log_cb=lambda s: print(s[-100:], flush=True))
    print("ok=", ok, "outs=", outs, flush=True)
    for tag, src in zip(tags, outs or []):
        dst = OUT / f"refine_{block}_{tag}.mp4"
        p = Path(src)
        if p.resolve() != dst.resolve():
            p.replace(dst)
        print("OUT=", dst, flush=True)


if __name__ == "__main__":
    main()
