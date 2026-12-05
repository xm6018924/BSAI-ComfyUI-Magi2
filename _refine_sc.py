# -*- coding: utf-8 -*-
"""用 _prompts_storyboard10.txt 里该块的 >>>REFINE 短稿精修同一个 preview, 验证叠影是否根治。

用法: python _refine_sc.py <块名> <preview 前缀> [tag]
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
        if name.strip() != block:
            continue
        m = re.search(r"(?ms)^>>>REFINE\s*$\s*(.+)$", body)
        if not m:
            raise SystemExit(f"{block} 没有 >>>REFINE 短稿")
        return m.group(1).strip()
    raise SystemExit(f"没找到块 {block}")


def main():
    block = sys.argv[1]
    hint = sys.argv[2]
    tag = sys.argv[3] if len(sys.argv) > 3 else "SC"
    cands = [c for c in sorted((ROOT / "WanGP" / "outputs").glob(f"{hint}*.mp4")) if "context" in c.name]
    preview = cands[-1]
    cap = short_caption(block)
    print(f"[SC] {block} preview={preview.name}\n[SC] caption={cap}", flush=True)
    cfg = build_refiner_config(str(preview), cap, steps=5, seed=42, guidance=2.0, flow_shift=5.0)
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
