# -*- coding: utf-8 -*-
"""快速验证一块提示词: 直接调 WanGP 渲一段 preview (默认 40 步 / flow_shift 5),
用来判断改稿后还有没有叠影, 不占 ComfyUI 队列。

用法: python _quicktest.py [块名] [步数] [flow_shift]
"""

import sys
import time
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nodes.bridge import build_preview_config, find_wangp, run_job, default_output_dir  # noqa: E402

PROMPTS = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\_prompts_storyboard10.txt")
OUT = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\outputs")


def blocks():
    t = PROMPTS.read_text(encoding="utf-8")
    out = {}
    for part in re.split(r"(?m)^### ", t):
        if not part.strip():
            continue
        name, _, body = part.partition("\n")
        out[name.strip()] = body.strip()
    return out


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "ST05_A"
    steps = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    fs = float(sys.argv[3]) if len(sys.argv) > 3 else 5.0
    b = blocks()
    if name not in b:
        raise SystemExit(f"没有块 {name}; 现有: {list(b)[:6]}...")
    wangp = find_wangp(None)
    print(f"WanGP={wangp} 块={name} steps={steps} flow_shift={fs} 字符={len(b[name])}", flush=True)
    cfg = build_preview_config(prompt=b[name], resolution="896x512", steps=steps, seed=42,
                               video_length=125, guidance=5.0, audio_guidance=7.0,
                               flow_shift=fs, image_start=None)
    t0 = time.time()
    ok, path, log = run_job(wangp, cfg, str(default_output_dir(wangp)), profile=4,
                            log_cb=lambda s: print(s, flush=True) if "s/it" in s else None)
    print(f"ok={ok} 用时={time.time()-t0:.0f}s", flush=True)
    if ok:
        print(f"OUT={path}", flush=True)
    else:
        print((log or "")[-2000:], flush=True)


if __name__ == "__main__":
    main()
