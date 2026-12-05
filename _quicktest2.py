# -*- coding: utf-8 -*-
"""用外部提示词文件跑 preview (与 _quicktest.py 相同, 但可从任意文件读块)。

用法: python _quicktest2.py <提示词文件> <块名> [步数] [flow_shift]
"""
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nodes.bridge import build_preview_config, find_wangp, run_job, default_output_dir  # noqa


def blocks(path):
    t = Path(path).read_text(encoding="utf-8")
    out = {}
    for part in re.split(r"(?m)^### ", t):
        if not part.strip():
            continue
        name, _, body = part.partition("\n")
        out[name.strip()] = body.strip()
    return out


def main():
    f = sys.argv[1]
    name = sys.argv[2]
    steps = int(sys.argv[3]) if len(sys.argv) > 3 else 40
    fs = float(sys.argv[4]) if len(sys.argv) > 4 else 7.0
    b = blocks(f)
    if name not in b:
        raise SystemExit(f"没有块 {name}; 现有: {list(b)}")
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
