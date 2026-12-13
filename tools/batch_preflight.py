# -*- coding: utf-8 -*-
"""
batch_preflight.py — 开跑前预检（可脱离 ComfyUI 单独运行）

用途：在点 Queue 之前，先确认这一轮要跑的份数全都读得到；目录被改名/搬家时
自动在有界候选根内定位（同级 -> 配置根 -> 可选 deep），并校验内容指纹。

用法：
  python batch_preflight.py --folder "C:\\Users\\...\\BSAI第080期\\...\\分镜11-19_JSON"
  python batch_preflight.py --folder "..." --expect 分镜14_*.json --mode roots
  python batch_preflight.py --folder "..." --json-out preflight.json

退出码：0=可直接跑；4=已定位到新目录且覆盖完整；5=仍缺文件/无法定位。
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nodes"))

from batch_paths import (  # noqa: E402
    expected_from_ancestors, md5_of, norm_path, resolve_batch_root, script_names,
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", required=True, help="批处理节点里填的 folder（可以是已失效的旧路径）")
    ap.add_argument("--expect", action="append", default=[], help="期望的 JSON 文件名/通配，可重复")
    ap.add_argument("--mode", default="auto", choices=["auto", "roots", "deep"], help="扫描范围")
    ap.add_argument("--json-out", default="", help="把结果写成 JSON 文件")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    root = norm_path(a.folder)
    expect = set()
    if a.expect:
        for pat in a.expect:
            expect |= {p.name for p in root.parent.glob(pat)} if root.parent.is_dir() else set()
            expect |= {Path(pat).name}
    if not expect:
        expect = script_names(root) if root.is_dir() else expected_from_ancestors(root)

    resolved, info = resolve_batch_root(root, expect, scan_mode=a.mode)
    files = []
    ok_all = True
    if resolved is not None:
        for name in sorted(expect):
            p = resolved / name
            row = {"name": name, "path": str(p), "exists": p.is_file()}
            if p.is_file():
                row["size"] = p.stat().st_size
                row["md5"] = md5_of(p)
                try:
                    json.loads(p.read_text(encoding="utf-8"))
                    row["json_ok"] = True
                except Exception as e:  # noqa: BLE001
                    row["json_ok"] = False
                    row["json_err"] = str(e)[:120]
                    ok_all = False
            else:
                ok_all = False
            files.append(row)

    result = {
        "requested": str(root),
        "resolved": str(resolved) if resolved else None,
        "drift": bool(info.get("drift")),
        "partial": bool(info.get("partial")) or (resolved is None),
        "expected": len(expect),
        "missing": info.get("missing", []),
        "files": files,
        "info": info,
    }

    if not a.quiet:
        print(f"请求目录: {result['requested']}")
        print(f"实际目录: {result['resolved']}" + ("   [已发生漂移]" if result["drift"] else ""))
        print(f"期望 {result['expected']} 份，缺失 {len(result['missing'])} 份")
        for row in files:
            flag = "OK " if row["exists"] and row.get("json_ok") else "FAIL"
            print(f"  [{flag}] {row['name']}  {row.get('size', '-')}B")
        if not ok_all:
            print("→ 阻塞：有文件读不到或 JSON 解析失败，先修好再 Queue")
        elif result["drift"]:
            print(f"→ 可用：请把 folder 改成 {result['resolved']}")
        else:
            print("→ 可用：路径与内容都对得上")

    if a.json_out:
        Path(a.json_out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    if not ok_all or resolved is None:
        return 5
    return 4 if result["drift"] else 0


if __name__ == "__main__":
    sys.exit(main())
