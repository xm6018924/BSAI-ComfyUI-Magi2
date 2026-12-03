# -*- coding: utf-8 -*-
"""离线测 parse_script: python _test_parse.py <脚本.txt>
不需要 ComfyUI 在跑, 用假模块顶掉 comfy / folder_paths。
"""
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

mm = types.ModuleType("comfy.model_management")
mm.unload_all_models = lambda: None
mm.soft_empty_cache = lambda: None
mm.processing_interrupted = lambda: False
comfy = types.ModuleType("comfy")
comfy.model_management = mm
sys.modules["comfy"] = comfy
sys.modules["comfy.model_management"] = mm
sys.modules["comfy.utils"] = types.SimpleNamespace(ProgressBar=None)
sys.modules["folder_paths"] = types.SimpleNamespace(get_output_directory=lambda: ".")

from nodes.batch import parse_script, detect_seconds  # noqa: E402

text = Path(sys.argv[1]).read_text(encoding="utf-8")
segs = parse_script(text, strip_at_refs=True)

print(f"总字符 {len(text)}  ->  切出 {len(segs)} 段\n")
for i, (name, body) in enumerate(segs, 1):
    sec = detect_seconds(body)
    print(f"[{i:02d}] {name:<12} {len(body):>5} 字符  脚本时长 {sec:g}s")
    print("      " + body[:90].replace("\n", " ") + ("..." if len(body) > 90 else ""))
print("\n预计产物:", ", ".join(f"batch_{n}_00001_.mp4" for n, _ in segs[:4]), "...")
