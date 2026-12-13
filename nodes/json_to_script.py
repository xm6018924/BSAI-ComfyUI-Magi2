# -*- coding: utf-8 -*-
"""
Magi2 JsonToScript 节点
=======================

把官方结构化 T2V JSON（global_layer / dynamic_layer）直接编译成
BSAI_Magi2_Batch 能吃的纯文本渲染稿：

  - 复用插件根目录 _compile_storyboards.py 的 compile_caption / build_refine_caption
  - 输出 ``### 段头`` + ``>>>REFINE`` 短稿，接到 Batch 节点的 script_in 即可
  - 一块 10 秒一个 JSON；duration 超过 10 秒自动拆 A/B 两块（B 块只用前 5 秒）

节点不做渲染，只做 JSON -> 纯文本脚本 的编译。
"""

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import _compile_storyboards as _compiler  # noqa: E402
import re  # noqa: E402

# 全局稿里写死的 "10-second take / whole ten seconds" 是整片口径;
# 按分镜切块后必须改成本块时长, 否则模型会按 10 秒的节奏去演 3 秒的镜头。
_LEN_PAT = re.compile(r"(10-second|10 second|ten seconds|ten-second|10s take)", re.I)


def _retime(cap: str, seconds: float) -> str:
    sec = f"{seconds:.1f}".rstrip("0").rstrip(".")
    cap = re.sub(r"the whole ten seconds", f"the whole {sec} seconds", cap, flags=re.I)
    cap = re.sub(r"whole ten seconds", f"whole {sec} seconds", cap, flags=re.I)
    return _LEN_PAT.sub(f"{sec}-second", cap)


class Magi2JsonToScript:
    """官方 JSON -> Batch 纯文本脚本。"""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "json_text": (
                    "STRING",
                    {
                        "multiline": True,
                        "default": "",
                        "tooltip": "官方 T2V JSON（global_layer / dynamic_layer）；与 json_path 二选一，填了路径就读文件",
                    },
                ),
                "json_path": (
                    "STRING",
                    {
                        "default": "",
                        "tooltip": "可选：JSON 文件路径；非空时忽略 json_text",
                    },
                ),
                "name_prefix": (
                    "STRING",
                    {
                        "default": "ST01",
                        "tooltip": "段名前缀，输出块名如 ST01_A / ST01_B",
                    },
                ),
            },
            "optional": {},
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("script", "report")
    FUNCTION = "run"
    CATEGORY = "BSAI/Magi2"
    OUTPUT_NODE = False

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        # 纯编译节点，输入没变就允许复用缓存
        return float("nan")

    def run(self, json_text="", json_path="", name_prefix="ST01"):
        # 1. 取 JSON 文本（路径优先）
        raw = ""
        src_label = ""
        p = (json_path or "").strip().strip('"')
        if p:
            fp = Path(p).expanduser()
            if not fp.is_file():
                raise RuntimeError(f"JSON 文件不存在: {p}")
            raw = fp.read_text(encoding="utf-8")
            src_label = str(fp)
        else:
            raw = (json_text or "").strip()
            if not raw:
                raise RuntimeError("json_text 与 json_path 都为空：请粘贴官方 JSON 或填文件路径")
            src_label = f"inline {len(raw)} chars"

        # 2. 解析 + 基础 schema 校验
        try:
            data = json.loads(raw)
        except Exception as e:
            raise RuntimeError(f"JSON 解析失败: {e}")
        if not isinstance(data, dict) or "global_layer" not in data or "dynamic_layer" not in data:
            raise RuntimeError("JSON 缺少 global_layer / dynamic_layer，不是官方 T2V 结构化稿")

        g = data["global_layer"]
        dur = float(g.get("video_metadata", {}).get("duration") or _compiler.BLOCK)
        block = _compiler.BLOCK

        prefix = (name_prefix or "ST01").strip() or "ST01"

        # 自动分块: JSON 里几个 timeline_segment(几个分镜)就是几块。
        # 只有单个分镜(或分镜时间码缺失)时才退回"按时长切 10s 一块"的老逻辑。
        segs = data["dynamic_layer"].get("timeline_segments") or []
        shots = []
        for s in segs:
            b0, b1 = _compiler.parse_range(
                (s.get("segment_basic_info") or {}).get("timestamp_range"))
            if b1 > b0:
                shots.append((b0, b1))

        spans = []   # (块名, 起始秒, 结束秒, 是否被硬切拆开)
        if len(shots) >= 2:
            for i, (s0, s1) in enumerate(shots, 1):
                if s1 - s0 <= block + 1e-6:
                    spans.append((f"{prefix}_S{i:02d}", s0, s1, False))
                else:                      # 单个分镜超过 10s -> 再拆 A/B
                    k = int(-(-(s1 - s0) // block))
                    step = (s1 - s0) / k
                    for j in range(k):
                        tag = f"{prefix}_S{i:02d}_{'AB'[j] if j < 2 else j + 1}"
                        spans.append((tag, s0 + step * j, s0 + step * (j + 1), False))
            mode = f"按分镜自动分块({len(shots)} 个分镜)"
        else:
            n_blocks = 1 if dur <= block + 1e-6 else 2
            spans.append((f"{prefix}_A", 0.0, min(block, dur), False))
            if n_blocks == 2:
                spans.append((f"{prefix}_B", block, dur, True))
            mode = f"按时长切块({dur:g}s)"

        # 3. 逐块编译（对齐 _compile_storyboards.main 的 A/B 切分）
        blocks = []
        report_lines = [f"来源: {src_label}", f"时长: {dur:g}s, 块数: {len(spans)}, {mode}"]

        for idx, (tag, b0, b1, _) in enumerate(spans, 1):
            seg = b1 - b0
            n_blocks = len(spans)
            cap = _compiler.compile_caption(
                data, idx, n_blocks, b0, b1, dur, src_key=prefix
            )
            ref = _compiler.build_refine_caption(
                data, idx, b0, b1, src_key=prefix
            )
            # 显式写块时长, Batch 节点靠 'x-y秒' 时间码定这一块渲几秒
            cap = _retime(cap, seg)
            ref = _retime(ref, seg) if ref else ref
            head = f"### {tag}\nBlock duration 0-{seg:.2f}秒 ({seg:.2f}s, one unbroken take).\n"
            section = head + cap
            if ref:
                section += f"\n\n>>>REFINE\n{ref}"
            blocks.append(section)
            report_lines.append(
                f"  {tag}: {b0:.2f}-{b1:.2f}s ({seg:.2f}s) 长稿 {len(cap)} 字符 | 短稿 {len(ref)} 字符")

        script = "\n\n".join(blocks) + "\n"
        report_lines.append(f"脚本总字符: {len(script)}")
        report = "\n".join(report_lines)
        print("[Magi2-JSON] " + report.replace("\n", " | "))
        return (script, report)
