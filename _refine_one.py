# -*- coding: utf-8 -*-
"""单个 preview 补精修, 可改步数/guidance/flow_shift, 用于定位 refiner 是否引入重影。

用法:
    python _refine_one.py <块名> <preview 文件路径或时间戳前缀> [steps] [guidance] [flow_shift] [后缀]

例:
    python _refine_one.py ST03_A "2026-12-04-23h27m38s" 5 2.0 5.0 base
"""
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nodes.bridge import build_refiner_config, find_wangp, run_queue  # noqa: E402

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
    block = sys.argv[1] if len(sys.argv) > 1 else "ST03_A"
    hint = sys.argv[2] if len(sys.argv) > 2 else ""
    steps = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    guidance = float(sys.argv[4]) if len(sys.argv) > 4 else 2.0
    flow = float(sys.argv[5]) if len(sys.argv) > 5 else 5.0
    tag = sys.argv[6] if len(sys.argv) > 6 else "test"

    cands = sorted(PREVIEW_DIR.glob(f"{hint}*.mp4")) if hint else []
    cands = [c for c in cands if "context" in c.name]
    if not cands:
        raise SystemExit(f"没找到 preview: {hint}")
    preview = cands[-1]
    caption = load_prompts()[block]
    print(f"[refine] block={block} preview={preview.name} steps={steps} g={guidance} flow={flow}")

    cfg = build_refiner_config(str(preview), caption, steps=steps, guidance=guidance, flow_shift=flow)
    ok, outs, log = run_queue(find_wangp(str(ROOT)), [cfg], OUT, profile=4,
                              log_cb=lambda s: print(s[-120:], flush=True))
    print("ok=", ok, "outs=", outs)
    if outs:
        src = Path(outs[0])
        dst = OUT / f"refine_{block}_{tag}.mp4"
        if src.resolve() != dst.resolve():
            Path(src).replace(dst)
        print("OUT=", dst)


if __name__ == "__main__":
    main()

