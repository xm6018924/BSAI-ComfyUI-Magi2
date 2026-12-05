import sys, os
sys.path.insert(0, r'C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2')
from pathlib import Path
from nodes.bridge import build_refiner_config, find_wangp, run_queue
ROOT = Path(r'C:\BSAI\ComfyUI-BSAI_pro_v36_lig')
pre = sorted((ROOT/'WanGP'/'outputs').glob('2026-12-04-23h27m38s*.mp4'))[0]
cap = '''A young woman in a white silk slip dress stands at a glass wall at night, seen from behind, city lights far below, a small dog asleep at her feet. Cool blue moonlight, one warm lamp in the corner, steady camera, natural cinematic photograph.'''
cfg = build_refiner_config(str(pre), cap, steps=5, seed=42, guidance=2.0, flow_shift=5.0)
ok, outs, log = run_queue(find_wangp(str(ROOT)), [cfg], ROOT/'ComfyUI'/'output'/'magi2', profile=4,
                          log_cb=lambda s: print(s[-100:], flush=True))
print('ok=', ok, 'outs=', outs, flush=True)
if outs:
    dst = ROOT/'ComfyUI'/'output'/'magi2'/'refine_ST03_A_SHORTCAP.mp4'
    p = Path(outs[0]); p.replace(dst) if p != dst else None
    print('OUT=', dst, flush=True)
