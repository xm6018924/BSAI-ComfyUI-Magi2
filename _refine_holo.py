import sys
sys.path.insert(0, r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2")
from pathlib import Path
from nodes.bridge import build_refiner_config, find_wangp, run_queue
from _refine_sc import short_caption
ROOT = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig")
pre = ROOT/"WanGP"/"outputs"/"2026-12-05-13h05m23s_seed42_context A single continuous take inside the high-.mp4"
cap = open(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\_prompts_storyboard10_holo.txt", encoding="utf-8").read()
import re
blk = [p for p in re.split(r"(?m)^### ", cap) if p.startswith("ST03_A")]
cap = re.search(r"(?ms)^>>>REFINE\s*$\s*(.+)$", blk[0]).group(1).strip()
print("CAP:", cap, flush=True)
cfg = build_refiner_config(str(pre), cap, steps=5, seed=42, guidance=2.0, flow_shift=5.0)
ok, outs, log = run_queue(find_wangp(str(ROOT)), [cfg], ROOT/"ComfyUI"/"output"/"magi2", profile=4,
                          log_cb=lambda s: print(s[-100:], flush=True))
print("ok=", ok, outs, flush=True)
if outs:
    dst = ROOT/"ComfyUI"/"output"/"magi2"/"refine_ST03_A_HOLO.mp4"
    Path(outs[0]).replace(dst); print("OUT=", dst, flush=True)
