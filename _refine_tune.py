# -*- coding: utf-8 -*-
"""精修参数扫描: 同一 preview + 短稿, 指定 noise 档位 / guidance / steps。

用法: python _refine_tune.py <块名> <preview 前缀> <tag> [noise] [guidance] [steps]
"""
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
    block, hint, tag = sys.argv[1], sys.argv[2], sys.argv[3]
    noise = sys.argv[4] if len(sys.argv) > 4 else ""
    guidance = float(sys.argv[5]) if len(sys.argv) > 5 else 2.0
    steps = int(sys.argv[6]) if len(sys.argv) > 6 else 5
    if noise:
        import os
        os.environ["MAGI2_REFINER_NOISE"] = str(noise)
    cands = [c for c in sorted((ROOT / "WanGP" / "outputs").glob(f"{hint}*.mp4")) if "context" in c.name]
    preview = cands[-1]
    print(f"[tune] {block} noise={noise or 'default'} g={guidance} steps={steps} preview={preview.name}", flush=True)
    cfg = build_refiner_config(str(preview), short_caption(block), steps=steps, seed=42,
                               guidance=guidance, flow_shift=5.0)
    ok, outs, log = run_queue(find_wangp(str(ROOT)), [cfg], OUT, profile=4,
                              log_cb=lambda s: print(s[-100:], flush=True))
    print("ok=", ok, outs, flush=True)
    if outs:
        dst = OUT / f"refine_{block}_{tag}.mp4"
        p = Path(outs[0])
        if p.resolve() != dst.resolve():
            p.replace(dst)
        print("OUT=", dst, flush=True)


if __name__ == "__main__":
    main()
