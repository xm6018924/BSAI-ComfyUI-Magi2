# -*- coding: utf-8 -*-
"""补渲分镜的 _B 段: 用同分镜 _A 段成片的末帧做起始图, 保持一致衔接。

用法: python _render_missing_b.py ST08_B [ST09_B ...]
       先 100 步 preview, 再 noise=100 的 5 步精修, 直接落 batch_<块>_00001_.mp4
"""
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nodes.bridge import (build_preview_config, build_refiner_config,
                          default_output_dir, find_wangp, run_job, run_queue)  # noqa
from nodes.batch import _last_frame  # noqa

ROOT = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig")
OUT = ROOT / "ComfyUI" / "output" / "magi2"
PROMPTS = Path(__file__).resolve().parent / "_prompts_storyboard10.txt"


def blocks(path):
    t = Path(path).read_text(encoding="utf-8")
    out = {}
    for part in re.split(r"(?m)^### ", t):
        if not part.strip():
            continue
        name, _, body = part.partition("\n")
        out[name.strip()] = body.strip()
    return out


def short_caption(body):
    m = re.search(r"(?ms)^>>>REFINE\s*$\s*(.+)$", body)
    return (m.group(1).strip() if m else body.strip())


def main():
    names = sys.argv[1:]
    if not names:
        raise SystemExit("用法: _render_missing_b.py ST08_B [ST09_B ...]")
    # 精修起始噪声 = 100(低噪声只锐化不重画)
    os.environ["MAGI2_REFINER_NOISE"] = "100"

    wangp = find_wangp(str(ROOT))
    bs = blocks(PROMPTS)

    for name in names:
        body = bs[name]
        grp = re.sub(r"_[AB]$", "", name)
        a_file = OUT / f"batch_{grp}_A_00001_.mp4"
        start_img = None
        if a_file.is_file():
            png = OUT / f"_chain_{name}.png"
            start_img = str(_last_frame(a_file, png, wangp))
            print(f"[{name}] 起始图 <- {a_file.name} 末帧", flush=True)

        cfg = build_preview_config(prompt=body, resolution="896x512", steps=100, seed=42,
                                   video_length=125, guidance=5.0, audio_guidance=7.0,
                                   flow_shift=7.0, image_start=start_img)
        ok, prev, log = run_job(wangp, cfg, str(default_output_dir(wangp)), profile=4,
                                log_cb=lambda s: None)
        print(f"[{name}] preview ok={ok} {prev}", flush=True)
        if not ok:
            print((log or "")[-1500:], flush=True)
            continue

        rcfg = build_refiner_config(str(prev), short_caption(body), steps=5, seed=42,
                                    guidance=2.0, flow_shift=5.0)
        ok2, outs, rlog = run_queue(wangp, [rcfg], OUT, profile=4, log_cb=lambda s: None)
        print(f"[{name}] refine ok={ok2} {outs}", flush=True)
        if not ok2 or not outs:
            print((rlog or "")[-1500:], flush=True)
            continue
        dst = OUT / f"batch_{name}_00001_.mp4"
        p = Path(outs[0])
        if p.resolve() != dst.resolve():
            if dst.exists():
                dst.unlink()
            p.replace(dst)
        print(f"[{name}] DONE -> {dst} {dst.stat().st_size/2**20:.1f}MB", flush=True)


if __name__ == "__main__":
    main()
