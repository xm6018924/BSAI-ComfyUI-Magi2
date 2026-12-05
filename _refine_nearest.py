import sys, re
sys.path.insert(0, r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2")
from pathlib import Path
from nodes.bridge import build_refiner_config, find_wangp, run_queue
ROOT = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig")
pre = ROOT/"WanGP"/"outputs"/"2026-12-05-14h07m58s_seed42_context A single continuous take inside the high-.mp4"
t = open(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\_prompts_storyboard10.txt", encoding="utf-8").read()
blk = [p for p in re.split(r"(?m)^### ", t) if p.startswith("ST03_A")][0]
cap = re.search(r"(?ms)^>>>REFINE\s*$\s*(.+)$", blk).group(1).strip()
cfg = build_refiner_config(str(pre), cap, steps=5, seed=42, guidance=2.0, flow_shift=5.0)
ok, outs, log = run_queue(find_wangp(str(ROOT)), [cfg], ROOT/"ComfyUI"/"output"/"magi2", profile=4,
                          log_cb=lambda s: print(s[-100:], flush=True))
print("ok=", ok, outs, flush=True)
if outs:
    dst = ROOT/"ComfyUI"/"output"/"magi2"/"refine_ST03_A_NEAREST.mp4"
    Path(outs[0]).replace(dst); print("OUT=", dst, flush=True)
