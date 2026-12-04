# -*- coding: utf-8 -*-
"""
比对文本编码器 safetensors 的键名/形状, 不加载权重本体。
只读文件头(前 8 字节长度 + JSON header), 15GB 的文件也是秒级。

用法:
    python _compare_te_keys.py <基准.int8.safetensors> <候选.nvfp4.safetensors>
"""

import json
import struct
import sys
from collections import Counter
from pathlib import Path


def read_header(path):
    p = Path(path)
    with open(p, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        head = json.loads(f.read(n).decode("utf-8"))
    tensors = {k: v for k, v in head.items() if k != "__metadata__"}
    meta = head.get("__metadata__") or {}
    return tensors, meta


def dtype_stats(t):
    return Counter(v.get("dtype", "?") for v in t.values())


def strip_prefix(k):
    # 前缀按长度从长到短剥, 循环两遍, 避免 "model." 先吃掉 "model.language_model." 只剩半截
    prefixes = ("model.language_model.", "model.model.", "language_model.",
                "text_encoder.", "transformer.", "model.")
    for _ in range(2):
        for p in prefixes:
            if k.startswith(p):
                k = k[len(p):]
                break
    return k


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    a_path, b_path = sys.argv[1], sys.argv[2]

    ta, ma = read_header(a_path)
    tb, mb = read_header(b_path)
    print(f"[A 基准] {Path(a_path).name}: {len(ta)} 个张量, dtype={dict(dtype_stats(ta))}")
    print(f"[B 候选] {Path(b_path).name}: {len(tb)} 个张量, dtype={dict(dtype_stats(tb))}")
    if mb:
        print(f"[B metadata] { {k: str(v)[:60] for k, v in list(mb.items())[:8]} }")

    ka, kb = set(ta), set(tb)
    same = ka & kb
    only_a = ka - kb
    only_b = kb - ka
    print(f"\n完全同名: {len(same)}  ({len(same) / max(1, len(ka)):.1%} of A)")
    print(f"只在 A: {len(only_a)}   只在 B: {len(only_b)}")

    # 归一化前缀后再比
    na = {strip_prefix(k): k for k in ka}
    nb = {strip_prefix(k): k for k in kb}
    nsame = set(na) & set(nb)
    print(f"去掉常见前缀后同名: {len(nsame)}  ({len(nsame) / max(1, len(na)):.1%} of A)")

    shape_diff = [(k, ta[k].get("shape"), tb[k].get("shape")) for k in same
                  if ta[k].get("shape") != tb[k].get("shape")]
    print(f"同名但形状不同: {len(shape_diff)}")
    for k, s1, s2 in shape_diff[:10]:
        print(f"  {k}: {s1} -> {s2}")

    print("\n[A 独有样例 10 条]")
    for k in sorted(only_a)[:10]:
        print("  -", k)
    print("\n[B 独有样例 10 条]")
    for k in sorted(only_b)[:10]:
        print("  -", k)

    # 关键判断: 有多少 B 的键能在 A 里找到(S 前缀归一化后)
    hit = len(nsame)
    verdict = ("可直接换用(键名一致)" if hit >= 0.98 * len(na) else
               "键名基本一致但缺 " + str(len(na) - hit) + " 个, 需补映射" if hit >= 0.7 * len(na) else
               "键名体系不同, WanGP 加载器不能直接读")
    print(f"\n判定: {verdict}")

    md = Path(r"C:\BSAI\_upgrade_tmp\nvfp4_te_keydiff.md")
    lines = [f"# 文本编码器键名比对", "",
             f"- A 基准: `{a_path}` — {len(ta)} 张量, {dict(dtype_stats(ta))}",
             f"- B 候选: `{b_path}` — {len(tb)} 张量, {dict(dtype_stats(tb))}",
             f"- 完全同名 {len(same)} / 归一化后同名 {len(nsame)} / 形状不同 {len(shape_diff)}",
             f"- **判定: {verdict}**", "", "## B 独有键(前 30)", "```"]
    lines += [k for k in sorted(only_b)[:30]]
    lines += ["```", "", "## A 独有键(前 30)", "```"]
    lines += [k for k in sorted(only_a)[:30]]
    lines += ["```", "", "## 形状不同", "```"]
    lines += [f"{k}: {s1} -> {s2}" for k, s1, s2 in shape_diff[:30]]
    lines += ["```"]
    md.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n写报告: {md}")


if __name__ == "__main__":
    main()
