# -*- coding: utf-8 -*-
"""静态校验: 按前端映射规则把 widgets_values 摊到参数上, 逐个比对 object_info 约束。
不提交任务, 不占 GPU。
用法: python _verify_wf.py <workflow.json>
"""
import json
import sys
import urllib.request

HOST = "http://127.0.0.1:8181"
NODE = "BSAI_Magi2_Batch"
NAMES = [
    "script", "segment_seconds", "steps", "seed", "control_after_generate",
    "wanGP_dir", "free_vram_first", "preview_resolution", "guidance",
    "audio_guidance", "flow_shift", "refiner_steps", "refiner_guidance",
    "refiner_flow_shift", "output_dir", "profile", "skip_existing",
    "only_segments", "dry_run", "strip_at_refs", "allow_single_segment",
    "auto_segment_seconds",
]

info = json.load(urllib.request.urlopen(f"{HOST}/object_info/{NODE}", timeout=30))[NODE]
spec = {}
for group in ("required", "optional"):
    for k, v in (info.get("input", {}).get(group) or {}).items():
        spec[k] = v

print("object_info 参数顺序:")
print("  " + ", ".join(spec.keys()))
missing = [n for n in NAMES if n not in spec and n != "control_after_generate"]
extra = [k for k in spec if k not in NAMES]
print(f"  JSON 侧缺 {missing or '无'}; object_info 多出 {extra or '无'}")

path = sys.argv[1]
wf = json.load(open(path, encoding="utf-8"))
node = next(n for n in wf["nodes"] if n.get("type") == NODE)
vals = node["widgets_values"]
print(f"\nwidgets_values: {len(vals)} 项, 期望 {len(NAMES)}")

ok = True
if len(vals) != len(NAMES):
    print(f"  !! 数量不符, 期望 {len(NAMES)}")
    ok = False

for name, v in zip(NAMES, vals):
    if name == "control_after_generate":
        good = isinstance(v, str) and v in ("fixed", "random", "increment", "decrement")
        print(f"  {'OK ' if good else 'BAD'} {name:<22} {v!r}")
        ok &= good
        continue

    t = spec.get(name, [None])[0]
    good = True
    note = ""
    if isinstance(t, list):                     # combo
        good = v in t
        note = f"可选 {t}"
    elif t == "INT":
        good = isinstance(v, int) and not isinstance(v, bool)
        note = "整数"
    elif t == "FLOAT":
        good = isinstance(v, (int, float)) and not isinstance(v, bool)
        note = "数值"
    elif t == "BOOLEAN":
        good = isinstance(v, bool)
        note = "布尔"
    elif t == "STRING":
        good = isinstance(v, str)
        note = "字符串"
    show = repr(v)
    if len(show) > 60:
        show = show[:60] + "..."
    print(f"  {'OK ' if good else 'BAD'} {name:<22} {show:<65} {note}")
    ok &= good

print("\n结果:", "全部对齐" if ok else "仍有错位/越界")
