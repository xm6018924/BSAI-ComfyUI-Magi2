# -*- coding: utf-8 -*-
"""
Magi2 批次节点
==============

一次运行, 把一整份"多段提示词"按 10 秒一段自动跑完:
preview(896x512 / 100 步) -> refiner(1080p / 5 步) -> 存到 ComfyUI/output/magi2

段落分隔规则(三种都认):
  1) 行首 "### 段名"     —— 推荐, 可自定义每段文件名
  2) 单独一行 "---"      —— 自动命名 SEG01 / SEG02 ...
  3) 都没有             —— 整份当一段

断点续跑: 目标文件已存在则跳过(可直接再点一次运行接着跑)。
中断: ComfyUI 点 Cancel 会在当前段结束后停下, 已完成的段保留。
"""

import os
import re
import shutil
from pathlib import Path

import comfy.model_management as mm
import folder_paths

from .bridge import (
    build_preview_config,
    build_refiner_config,
    default_output_dir,
    find_wangp,
    run_job,
    run_queue,
)
from .nodes import _scale_video

PREVIEW_RES = ["896x512", "1280x720"]

TIP_SCRIPT = (
    "分镜脚本。分几个镜头就写几段, 块数自动等于分镜数, 逐块续接渲染。\n"
    "支持的段头写法(任选一种, 全文统一):\n"
    "  ### 分镜01            <- 井号\n"
    "  [分镜1]：标题          <- 方括号\n"
    "  分镜1：标题            <- 中文前缀+冒号\n"
    "  1. 标题 / 1、标题       <- 纯编号(序号要从 1 开始递增)\n"
    "  ---                   <- 单独一行分隔线, 自动命名 SEG01/SEG02\n"
    "每段里写 '0-20秒' 这类时间码就按它定时长(上限 19.9s), 没写就用 segment_seconds。\n"
    "某段写到超过 19.9s 会自动拆成 _A/_B 两块续接。"
)


def _emit(line: str):
    if not line:
        return
    low = line.lower()
    if any(k in low for k in ("error", "traceback", "out of memory", "exception",
                              "it/s", "s/it", "saving", "vae decoding")):
        print(f"[WanGP] {line}")


def _group_key(name: str) -> str:
    """ST01_A / ST01_B -> ST01, 用来判断哪些段属于同一条长镜头。"""
    return re.sub(r"[_\-.](?:A|B)$", "", str(name), flags=re.I)


def _last_frame(video, dst, wangp=None):
    """抽上一段 preview 的最后一帧, 当作下一段的 image_start。"""
    import subprocess
    from .refvideo import grab_frame, find_ffmpeg

    dur = 10.0
    try:
        ff = Path(find_ffmpeg(wangp))
        probe = ff.with_name("ffprobe.exe" if ff.suffix.lower() == ".exe" else "ffprobe")
        r = subprocess.run([str(probe), "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", str(video)],
                           capture_output=True, text=True, encoding="utf-8", errors="ignore")
        dur = float((r.stdout or "").strip() or dur)
    except Exception:
        pass
    # ffmpeg 偶尔写出的 PNG 还没落稳就被 WanGP 读 -> "broken data stream"。
    # 抽完先自检能不能完整解码, 不行就重抽(最多 3 次), 仍不行则抛异常由调用方退回纯文本。
    import time as _time
    last_err = None
    for attempt in range(3):
        try:
            p = grab_frame(video, dst, time_sec=max(0.0, dur - 0.08 - 0.04 * attempt), wangp=wangp)
            from PIL import Image
            with Image.open(p) as im:
                im.load()
            return p
        except Exception as e:  # noqa: BLE001
            last_err = e
            _time.sleep(0.5)
    raise RuntimeError(f"末帧 PNG 自检失败: {last_err}")



def _safe_name(name: str, idx: int) -> str:
    name = (name or "").strip().strip("#").strip()
    name = re.sub(r"[\\/:*?\"<>|\s]+", "_", name)
    name = name.strip("._")
    if not name:
        name = f"SEG{idx:02d}"
    return name[:60]


# 段头识别: 按优先级依次尝试, 前一种命中就不看后面的
_PAT_HASH = re.compile(r"(?m)^[ \t]*#{2,}[ \t]*(?P<id>.+?)[ \t]*$")
_PAT_BRACKET = re.compile(
    r"(?m)^[ \t]*[\[【][ \t]*"
    r"(?P<id>(?:分镜|镜头|段落?|SEG(?:MENT)?|SHOT|SCENE)[ \t]*\d{1,3}|[A-Za-z]{1,3}\d{1,3})"
    r"[ \t]*[\]】][ \t]*[：:]?[ \t]*(?P<title>[^\n]*)$"
)
_PAT_CN = re.compile(
    r"(?m)^[ \t]*(?P<id>(?:分镜|镜头|段落?)[ \t]*\d{1,3})[ \t]*[：:][ \t]*(?P<title>[^\n]*)$"
)
_PAT_RULE = re.compile(r"(?m)^[ \t]*(?:-{3,}|={3,}|\*{3,}|_{3,})[ \t]*$")
# '1. xxx' / '2、xxx' / '01）xxx' 这种纯编号分镜(至少两段且序号递增才认, 免得把正文里的
# 小数/序号当段头, 例如 '3.5秒后' 不能被切开)
_PAT_NUM = re.compile(
    r"(?m)^[ \t]*(?:第[ \t]*)?(?P<id>\d{1,2})[ \t]*[.、)）](?!\d)[ \t]*(?P<title>[^\n]*)$")
_AT_REF = re.compile(r"@图[ \t]*\d+")
_TIME_RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*[-~—]\s*(\d+(?:\.\d+)?)\s*秒")


def _name_from_id(raw: str, idx: int) -> str:
    """'分镜1' -> '分镜01'; 'A1' -> 'A1'; '' -> 'SEG01'。数字补零保证文件名排序正确。"""
    raw = (raw or "").strip()
    m = re.fullmatch(r"([^\d]{0,8}?)[ \t]*(\d{1,3})", raw)
    if m:
        prefix = m.group(1).strip() or "SEG"
        return _safe_name(f"{prefix}{int(m.group(2)):02d}", idx)
    return _safe_name(raw, idx)


def _slice(text, matches, keep_title):
    """按段头位置切片; keep_title 时把段头行标题并入该段正文。"""
    out = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end():end].strip()
        title = (m.groupdict().get("title") or "").strip()
        if title and keep_title:
            body = f"{title}\n{body}".strip()
        if body:
            out.append((_name_from_id(m.groupdict().get("id"), i + 1), body))
    return out


def parse_script(script: str, strip_at_refs: bool = True):
    """把整份脚本拆成 [(段名, 提示词), ...]。

    段头依次尝试:  '### 名字' / '[分镜1]：标题' / '分镜1：标题' / 单独一行 --- === *** ___
    都不命中则整份算 1 段(段名 SEG01), 由调用方决定是否允许。
    """
    text = (script or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return []

    for pattern, keep_title in ((_PAT_HASH, False), (_PAT_BRACKET, True), (_PAT_CN, True)):
        matches = list(pattern.finditer(text))
        if matches:
            segs = _slice(text, matches, keep_title)
            if segs:
                return _clean(segs, strip_at_refs)

    rules = list(_PAT_RULE.finditer(text))
    if rules:
        parts = [p.strip() for p in _PAT_RULE.split(text) if p.strip()]
        if len(parts) > 1:
            segs = [(f"SEG{i:02d}", p) for i, p in enumerate(parts, 1)]
            return _clean(segs, strip_at_refs)

    nums = list(_PAT_NUM.finditer(text))
    if len(nums) >= 2:
        try:
            seq = [int(m.group("id")) for m in nums]
        except Exception:
            seq = []
        if len(seq) >= 2 and seq[0] in (0, 1) and all(b > a for a, b in zip(seq, seq[1:])):
            segs = _slice(text, nums, True)
            if len(segs) >= 2:
                return _clean(segs, strip_at_refs)

    return _clean([("SEG01", text.strip())], strip_at_refs)


_RULE_LINE = re.compile(r"(?m)^[ \t]*(?:-{3,}|={3,}|\*{3,}|_{3,})[ \t]*$")


def _clean(segs, strip_at_refs):
    """剥掉段正文里的 @图N 引用标记和单独成行的分隔线(--- / === / *** / ___)。
    分隔线在 '### 段名' 分段时不会被吃掉, 留在正文里会被当成提示词噪声。"""
    out = []
    for name, body in segs:
        b = _RULE_LINE.sub("", body or "")
        if strip_at_refs:
            b = _AT_REF.sub("", b)
        b = re.sub(r"\n{3,}", "\n\n", b).strip()
        out.append((name, b))
    return out


_REFINE_MARK = re.compile(r"(?m)^[ \t]*(?:>>>|>>)[ \t]*REFINE[ \t]*$")


def split_refine(prompt: str):
    """把一段拆成 (preview 提示词, refiner 提示词)。

    refiner 是 5 步低噪精修, 只认短的自然语言整段描述。把 preview 那种带时间码、
    分段动作、计数句的长稿喂给它, 它的注意力会在互相冲突的时序描述之间来回, 同一具
    身体被画到几个稍有偏差的位置上 —— 这就是叠影/重影的实际来源(2026-12-05 实测:
    同一 preview、同参数, 长稿叠影, 短稿干净)。

    段内用独占一行的 '>>>REFINE' 分隔: 上面给 preview, 下面给 refiner。
    """
    m = _REFINE_MARK.search(prompt or "")
    if not m:
        return prompt, ""
    return prompt[:m.start()].rstrip(), prompt[m.end():].strip()


def detect_seconds(prompt: str):
    """从 '0-3秒' '3-6秒' 这类时间码推断这段脚本自身写到了第几秒。"""
    ends = [float(m.group(2)) for m in _TIME_RANGE.finditer(prompt or "")]
    return max(ends) if ends else 0.0


MAX_FRAMES = 249          # 模型上限约 19.9s
MAX_SECONDS = 19.9


def frames_for(seconds: float) -> int:
    """秒 -> 合法帧数。模型要求 4n+1 帧, 上限 249; 125 帧(10s)是训练长度。"""
    n = int(round(float(seconds) * 12.5))
    n = max(1, min(n, MAX_FRAMES))
    k = max(0, int(round((n - 1) / 4)))
    return min(4 * k + 1, MAX_FRAMES)



def parse_only(only: str, total: int):
    """'1-3,5' 或 'A1,A2' -> 允许渲染的索引/名字集合。空 = 全部。"""
    only = (only or "").strip()
    if not only:
        return None
    picked = set()
    for chunk in re.split(r"[,，;；\s]+", only):
        if not chunk:
            continue
        m = re.fullmatch(r"(\d+)\s*[-~]\s*(\d+)", chunk)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            picked.update(range(a, b + 1))
        elif chunk.isdigit():
            picked.add(int(chunk))
        else:
            picked.add(chunk)  # 名字, 后面按前缀匹配
    return picked


# 分镜写超长(> 模型单块上限 19.9s)时, 自动切成 _A/_B/... 多块续接
_PART_LETTERS = "ABCDEFGHIJKLMNOP"
CONT_SUFFIX = ("\n\nThis block continues the exact same take: it starts on the final frame of "
               "the previous block and carries the same action forward, same framing, same "
               "camera height, same lens, same light, same wardrobe and the same subject, "
               "already in mid-motion on the very first frame.")


def autoblock(segs, seg_seconds: float, auto: bool, limit: float = MAX_SECONDS):
    """按脚本自动定块数: 一个分镜 = 一块; 分镜写到超过单块上限才拆成 _A/_B/...。

    返回 (新 segs, 每秒数覆盖表 {块名: 秒})。
    """
    out, sec_of = [], {}
    for i, (name, body) in enumerate(segs, 1):
        d = detect_seconds(body)
        target = d if (auto and d > 0) else float(seg_seconds)
        target = min(target, limit * 8)  # 防手抖写出 999 秒
        already = bool(re.search(r"[_\-.][A-Z]$", name))
        if target <= limit + 1e-6 or already:
            out.append((name, body))
            sec_of[name] = target
            continue
        k = int(-(-target // limit))  # ceil
        part = target / k
        for j in range(k):
            suffix = "_" + (_PART_LETTERS[j] if j < len(_PART_LETTERS) else str(j + 1))
            out.append((name + suffix, body if j == 0 else (body + CONT_SUFFIX)))
            sec_of[name + suffix] = part
    return out, sec_of


class Magi2Batch:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "script": ("STRING", {"multiline": True, "default": TIP_SCRIPT,
                                      "tooltip": "分镜脚本: 几个分镜就是几块, 块数自动等于分镜数, 默认逐块续接"}),
                "segment_seconds": ("FLOAT", {"default": 10.0, "min": 2.0, "max": 20.0,
                                              "step": 0.5, "tooltip": "每段时长(秒), 10s=125 帧"}),
                "steps": ("INT", {"default": 100, "min": 1, "max": 200, "step": 1,
                                  "tooltip": "preview 采样步数, 少于 60 步画面会接近全黑"}),
                # control_after_generate: 让前端在 seed 后面固定挂一个
                # random/fixed/increment/decrement 下拉。不显式声明前端也会自动注入,
                # 但那样 widgets_values 会多一位, 手写工作流 JSON 极易整体错位。
                "seed": ("INT", {"default": 42, "min": 0, "max": 2**31 - 1,
                                 "control_after_generate": True}),
                "wanGP_dir": ("STRING", {"default": "", "tooltip": "留空自动探测"}),
                "free_vram_first": ("BOOLEAN", {"default": True}),
            },
            "optional": {
                "preview_resolution": (PREVIEW_RES, {"default": "896x512"}),
                "guidance": ("FLOAT", {"default": 5.0, "min": 0.0, "max": 20.0, "step": 0.1}),
                "audio_guidance": ("FLOAT", {"default": 7.0, "min": 0.0, "max": 20.0, "step": 0.1}),
                "flow_shift": ("FLOAT", {"default": 7.0, "min": 0.0, "max": 20.0, "step": 0.1}),
                "refiner_steps": ("INT", {"default": 5, "min": 1, "max": 20, "step": 1}),
                "refiner_guidance": ("FLOAT", {"default": 2.0, "min": 0.0, "max": 10.0, "step": 0.1}),
                "refiner_flow_shift": ("FLOAT", {"default": 5.0, "min": 0.0, "max": 10.0, "step": 0.1}),
                "output_dir": ("STRING", {"default": "", "tooltip": "留空 = ComfyUI\\output\\magi2"}),
                "profile": ("INT", {"default": 4, "min": 1, "max": 5, "step": 1}),
                "skip_existing": ("BOOLEAN", {"default": True,
                                              "tooltip": "目标文件已存在则跳过, 可断点续跑"}),
                "only_segments": ("STRING", {"default": "", "tooltip": "只跑指定段: 1-3,5 或 A1,A2; 留空=全部"}),
                "dry_run": ("BOOLEAN", {"default": False, "tooltip": "只解析不渲染, 检查分段是否正确"}),
                "strip_at_refs": ("BOOLEAN", {"default": True,
                                              "tooltip": "去掉正文里的 '@图12' 这类引用标记(模型不认识, 是噪声)"}),
                "allow_single_segment": ("BOOLEAN", {"default": False,
                                                     "tooltip": "确实只有一段时才勾; 否则切不开会直接报错, 不会白跑一小时"}),
                "auto_segment_seconds": ("BOOLEAN", {"default": True,
                                                     "tooltip": "按每段脚本里的 '0-3秒 3-6秒' 时间码自动决定该段渲几秒; 关掉则统一用 segment_seconds"}),
                "ref_video": ("STRING", {"default": "",
                                         "tooltip": "参考视频(原片)路径或已抽好的图片; 只作用于第一段的起始图, 留空=不用"}),
                "chain_segments": ("BOOLEAN", {"default": True,
                                               "tooltip": "自动续接(默认开): 每一块都用前一块的末帧当起始图, 整片串成一条连续镜头; 分镜本来就是硬切时可关掉"}),
                "script_in": ("STRING", {"forceInput": True,
                                         "tooltip": "由 JsonToScript 节点编译好的脚本；连线后覆盖手填的 script"}),
                "phase": (["both", "preview_only", "refiner_only"],
                          {"default": "both",
                           "tooltip": "both=Preview→Refiner 两段式全流程；preview_only=只批量出预览，不精修；"
                                      "refiner_only=不跑 Preview，只对 source_dir 里已有的预览批量精修"}),
                "source_dir": ("STRING", {"default": "",
                                          "tooltip": "仅精修模式：待精修预览所在目录，留空=WanGP\\outputs"}),
            },
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("video_paths", "report")
    FUNCTION = "run"
    CATEGORY = "BSAI/Magi2"
    OUTPUT_NODE = True

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")

    def run(self, script, segment_seconds, steps, seed, wanGP_dir, free_vram_first,
            preview_resolution="896x512", guidance=5.0, audio_guidance=7.0, flow_shift=7.0,
            refiner_steps=5, refiner_guidance=2.0, refiner_flow_shift=5.0,
            output_dir="", profile=4, skip_existing=True, only_segments="", dry_run=False,
            strip_at_refs=True, allow_single_segment=False, auto_segment_seconds=True,
            ref_video="", chain_segments=True, script_in="",
            phase="both", source_dir=""):

        # 连线编译稿优先, 其次控件手填文本
        script = (script_in or script or "")
        raw_len = len((script or "").strip())
        segs = parse_script(script, strip_at_refs=strip_at_refs)
        if not segs:
            raise RuntimeError("没解析到任何段落, 检查 script 是否为空")

        # preview 吃长稿, refiner 只吃段内的短稿(见 split_refine 注释)
        refine_map = {}
        fixed = []
        for n, p in segs:
            prev_p, ref_p = split_refine(p)
            fixed.append((n, prev_p))
            if ref_p:
                refine_map[n] = ref_p
        segs = fixed

        # 命中显式段头(### / [分镜1] / 分镜1： / --- / 编号)时, 单段是刻意的一块;
        # 只有长稿且完全没命中段头模式, 才按"段头没识别出来"拦下来。
        has_header = any(p.search(script or "") for p in
                          (_PAT_HASH, _PAT_BRACKET, _PAT_CN, _PAT_RULE, _PAT_NUM))

        if len(segs) == 1 and not allow_single_segment and raw_len > 600 and not has_header:
            msg = (
                f"只解析出 1 段(脚本 {raw_len} 字符)。如果脚本本来就只有一段, "
                f"请勾上 allow_single_segment; 否则是段头没被识别。\n"
                f"支持的段头写法: '### 名字' / '[分镜1]：标题' / '分镜1：标题' / 单独一行 --- === *** ___"
            )
            if not dry_run:
                raise RuntimeError(msg)
            print(f"[Batch] 警告: {msg}")

        wangp = find_wangp(wanGP_dir)
        out_root = Path(output_dir.strip()) if output_dir.strip() else \
            Path(folder_paths.get_output_directory()) / "magi2"
        out_root.mkdir(parents=True, exist_ok=True)
        tmp_out = str(default_output_dir(wangp))

        auto = bool(auto_segment_seconds)

        # 自动分块: 脚本里几个分镜就是几块; 单个分镜写到超过单块上限才自动拆 _A/_B
        segs, sec_of = autoblock(segs, segment_seconds, auto)

        def seg_span(prompt, name=None):
            """这一段该渲几秒 / 几帧。auto 时以段内 '0-3秒 3-6秒' 的最大时间码为准。"""
            sec = float(segment_seconds)
            if name in sec_of:
                sec = sec_of[name]
            elif auto:
                d = detect_seconds(prompt)
                if d > 0:
                    sec = min(d, MAX_SECONDS)
            frames = frames_for(sec)
            return (frames / 12.5), frames

        only = parse_only(only_segments, len(segs))
        lines = []
        paths = []

        lines.append(f"WanGP: {wangp}")
        lines.append(f"输出: {out_root}")
        mode = f"自动(按脚本时间码, 上限 {MAX_SECONDS:g}s)" if auto else f"固定 {segment_seconds:g}s"
        lines.append(f"共 {len(segs)} 段, 每段时长: {mode}, preview {preview_resolution} {steps} 步")

        def picked(i, name):
            if only is None:
                return True
            if (i + 1) in only:
                return True
            return any(isinstance(o, str) and (name == o or name.startswith(o)) for o in only)

        todo = [(i, n, p) for i, (n, p) in enumerate(segs) if picked(i, n)]
        lines.append("本次计划: " + ", ".join(n for _, n, _ in todo))

        # 参考视频: magi2 preview 只有 "TS"(文本+起始图)两条通道, 没有视频条件,
        # 所以只能抽一帧当第一段的 image_start, 让首帧构图/影调跟原片对齐。
        ref_img = ""
        _rv = (ref_video or "").strip().strip('"')
        if _rv:
            v = Path(_rv).expanduser()
            if v.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp") and v.is_file():
                ref_img = str(v)
                lines.append(f"参考图: {v.name}")
            elif v.is_file():
                try:
                    from .refvideo import grab_frame
                    dst = out_root / f"_ref_{_safe_name(v.stem, 0)}.png"
                    ref_img = str(grab_frame(v, dst, time_sec=0.0, wangp=wangp))
                    lines.append(f"参考视频: {v.name} -> 首帧 {Path(ref_img).name}")
                except Exception as e:
                    lines.append(f"参考视频抽帧失败(忽略): {e}")
            else:
                lines.append(f"参考视频不存在, 忽略: {v}")

        # 每段的实际时长/帧数; 非 125 帧的单独提示(模型是在 125 帧上训的)
        spans = {}
        for _, n, p in todo:
            sec, fr = seg_span(p, n)
            spans[n] = (sec, fr)
            if auto and detect_seconds(p) <= 0:
                lines.append(f"提示: {n} 没找到 '0-3秒' 这类时间码, 回落 {segment_seconds:g}s")
        odd = [(n, s, f) for n, (s, f) in spans.items() if f != 125]
        if odd:
            desc = ", ".join(f"{n}={s:g}s/{f}帧" for n, s, f in odd[:6])
            lines.append(f"注意: 以下段不是 125 帧(模型训练长度), 可能不稳: {desc}")
            print(f"[Batch] 注意: 非 125 帧的段 -> {desc}")

        if dry_run:
            for i, n, p in todo:
                sec, fr = spans[n]
                lines.append(f"\n[{i+1}] {n}  ({len(p)} 字符, {sec:g}s / {fr} 帧)")
                lines.append("    " + p[:120].replace("\n", " ") + ("..." if len(p) > 120 else ""))
            report = "\n".join(lines)
            print(report)
            return ("", report)

        if free_vram_first:
            try:
                mm.unload_all_models()
                mm.soft_empty_cache()
            except Exception as e:
                print(f"[Batch] 释放显存失败(忽略): {e}")

        try:
            from comfy.utils import ProgressBar
            pbar = ProgressBar(len(todo) * 2)
        except Exception:
            pbar = None

        done, skipped, failed = [], [], []

        work = []
        for i, name, prompt in todo:
            target_glob = list(out_root.glob(f"batch_{name}_*.mp4"))
            if skip_existing and target_glob:
                skipped.append(name)
                lines.append(f"\n[{i+1}/{len(segs)}] {name} 已存在, 跳过 -> {target_glob[0].name}")
                continue
            work.append((i, name, prompt))

        previews = {}
        # 参考帧只喂给排在最前面的那一段(通常是 01 段), 后面各段靠自己的前后关系
        ref_target = work[0][1] if (work and ref_img) else None

        # [BSAI patch] 跳过已存在块会让 chain 失效(只剩 B 段时 use_chain=False, B 变成全新镜头)。
        # 这里补一条"磁盘续接": 优先用脚本里排在前面那一块的成片末帧, 没有就退回同组 _A 段的。
        pre_start = {}
        if chain_segments:
            order = [n for n, _ in segs]   # 用整份脚本的顺序, 不受 only_segments 影响
            pos = {n: k for k, n in enumerate(order)}
            for i, name, prompt in work:
                prev_n = None
                k = pos[name]
                if k > 0:
                    prev_n = order[k - 1]          # 脚本顺序里的前一块(哪怕这次不渲)
                else:
                    same = [(j, n) for j, n, _ in todo
                            if _group_key(n) == _group_key(name) and j < i]
                    if same:
                        prev_n = same[-1][1]       # 只单独渲 _B 时, 退回同组 _A
                if not prev_n or prev_n in [n for _, n, _ in work]:
                    continue                       # 本次会先渲它, 交给队列内续接, 不必从磁盘取
                cand = sorted(out_root.glob(f"batch_{prev_n}_*.mp4"))
                if not cand:
                    continue
                try:
                    pre_start[name] = str(_last_frame(
                        cand[0], out_root / f"_chain_{_safe_name(name, 0)}.png", wangp))
                    lines.append(f"续接(磁盘): {name} 起始图 <- {prev_n} 成片末帧")
                except Exception as e:
                    lines.append(f"续接(磁盘)抽帧失败 {name}: {e}")

        def _one_preview(i, name, prompt):
            seg_sec, seg_frames = spans[name]
            cfg = build_preview_config(
                prompt=prompt, resolution=preview_resolution, steps=steps, seed=seed,
                video_length=seg_frames, guidance=guidance,
                audio_guidance=audio_guidance, flow_shift=flow_shift,
                image_start=(ref_img if name == ref_target else pre_start.get(name)))
            ok, prev, lg = run_job(wangp, cfg, tmp_out, profile=profile, log_cb=_emit,
                                   interrupt_cb=lambda: mm.processing_interrupted())
            if ok:
                previews[name] = Path(prev)
            else:
                failed.append(name)
                lines.append(f"    {name} preview 失败:\n{lg[-600:]}")
            if pbar:
                pbar.update(1)
            return ok

        finals = {}
        saved = {}

        def _move_out(name, fin):
            # 与独立 Refiner 节点对齐: 原生 1904x1088 出片后 lanczos 补缩到 1920x1088
            fin = Path(_scale_video(str(fin), 1920, 1088, wangp=wangp, suffix="1920x1088"))
            dst = out_root / f"batch_{name}_00001_.mp4"
            try:
                if dst.exists():
                    dst.unlink()
                shutil.move(str(fin), str(dst))
            except Exception as e:
                lines.append(f"    移动文件失败({e}), 保留在 {fin}")
                dst = Path(fin)
            return dst

        def _refine_and_save(name, prompt):
            """preview 一出来就精修落盘: 每块约 55 分钟就有成品, 中途崩了不丢前面的块。"""
            cfg = build_refiner_config(
                preview_video=str(previews[name]), prompt=refine_map.get(name) or prompt,
                steps=refiner_steps,
                seed=seed, guidance=refiner_guidance, flow_shift=refiner_flow_shift,
                weight="bf16")
            ok, fin, lg = run_job(wangp, cfg, tmp_out, profile=profile, log_cb=_emit,
                                  interrupt_cb=lambda: mm.processing_interrupted())
            if not ok:
                failed.append(name)
                lines.append(f"    {name} refiner 失败(保留 preview 待补):\n{lg[-600:]}")
                return None
            dst = _move_out(name, Path(fin))
            finals[name] = dst
            saved[name] = dst
            done.append(name)
            paths.append(str(dst))
            size_mb = dst.stat().st_size / 2**20 if dst.exists() else 0
            lines.append(f"    {name} 完成 -> {dst.name} ({size_mb:.1f} MB)")
            print(f"[Batch] {name} 完成 -> {dst}")
            return dst

        # ------------------------------------------------------------------
        # 仅预览 / 仅精修 两条独立分支: 命中即提前返回, 默认 both 走下面的两段式流程
        # ------------------------------------------------------------------
        if phase == "preview_only":
            cfgs_p = []
            for i, name, prompt in work:
                seg_sec, seg_frames = spans[name]
                cfgs_p.append(build_preview_config(
                    prompt=prompt, resolution=preview_resolution, steps=steps, seed=seed,
                    video_length=seg_frames, guidance=guidance,
                    audio_guidance=audio_guidance, flow_shift=flow_shift,
                    image_start=(ref_img if name == ref_target else pre_start.get(name))))
            lines.append(f"\n[仅预览] 合并提交 {len(work)} 段 preview 打包成一次任务队列(模型只装载一次), 跑完不精修")
            print(f"[Batch:仅预览] 合并提交 {len(work)} 段 preview")
            ok1, prevs, log1 = run_queue(wangp, cfgs_p, tmp_out, profile=profile,
                                         log_cb=_emit,
                                         interrupt_cb=lambda: mm.processing_interrupted())
            if ok1 and len(prevs) == len(work):
                for (i, name, prompt), pv in zip(work, prevs):
                    previews[name] = Path(pv)
                    dst = out_root / f"preview_{name}_00001_.mp4"
                    shutil.copy2(str(pv), str(dst))
                    paths.append(str(dst))
                    lines.append(f"    {name} 预览 -> {dst.name}")
                    if pbar:
                        pbar.update(1)
                lines.append(f"    仅预览完成: {len(prevs)} 段")
            else:
                lines.append(f"    仅预览只成功 {len(prevs)}/{len(work)}")
                for (i, name, prompt), pv in zip(work, prevs):
                    previews[name] = Path(pv)
                    if pbar:
                        pbar.update(1)
            lines.append("\n==== 汇总 ====")
            lines.append(f"仅预览 {len(previews)}: " + (", ".join(previews.keys()) or "-"))
            report = "\n".join(lines)
            print(report)
            return ("\n".join(paths), report)

        if phase == "refiner_only":
            src_dir = Path(source_dir.strip()) if source_dir.strip() else Path(tmp_out)
            if not src_dir.is_dir():
                raise RuntimeError(f"仅精修: 源目录不存在: {src_dir}")
            exclude = ("_refined", "_1920x1088", "_dg", "_chain", "_ref_", "_scale")
            cands = sorted(p for p in src_dir.glob("*.mp4")
                           if not p.name.startswith("_")
                           and not any(m in p.name.lower() for m in exclude))
            generic = ("Cinematic realistic final shot, cool-blue lighting with festive warm accents, "
                       "sharp facial and fabric detail, clean metallic surfaces, natural shallow "
                       "depth of field, stable framing, no duplicated limbs, no ghosting.")

            def _refine_cap(stem: str) -> str:
                for n, cap in refine_map.items():
                    if n in stem:
                        return cap
                return generic

            ref_work = []
            for p in cands:
                stem = re.sub(r"^preview_", "", p.stem)
                stem = re.sub(r"_00001_$", "", stem)
                ref_work.append((p, stem, _refine_cap(p.stem)))
            if not ref_work:
                raise RuntimeError(f"仅精修: 源目录没有待精修 mp4: {src_dir}")

            lines.append(f"\n[仅精修] 源目录: {src_dir}  待精修 {len(ref_work)} 段")
            cfgs_r = [build_refiner_config(
                preview_video=str(p), prompt=cap, steps=refiner_steps, seed=seed,
                guidance=refiner_guidance, flow_shift=refiner_flow_shift, weight="bf16")
                for p, _, cap in ref_work]
            print(f"[Batch:仅精修] 合并提交 {len(ref_work)} 段 refiner")
            ok2, fins, log2 = run_queue(wangp, cfgs_r, tmp_out, profile=profile,
                                        log_cb=_emit,
                                        interrupt_cb=lambda: mm.processing_interrupted())
            for (p, stem, cap), fin in zip(ref_work, fins):
                fin = Path(fin)
                if not fin.exists():
                    failed.append(stem)
                    lines.append(f"    {stem} refiner 失败")
                    continue
                name = _safe_name(stem, 0)
                dst = _move_out(name, fin)
                finals[name] = dst
                saved[name] = dst
                done.append(name)
                paths.append(str(dst))
                size_mb = dst.stat().st_size / 2**20 if dst.exists() else 0
                lines.append(f"    {name} 精修完成 -> {dst.name} ({size_mb:.1f} MB)")
                print(f"[Batch] {name} 精修完成 -> {dst}")
                if pbar:
                    pbar.update(1)

            lines.append("\n==== 汇总 ====")
            lines.append(f"仅精修完成 {len(done)}: " + (", ".join(done) or "-"))
            if failed:
                lines.append(f"失败 {len(failed)}: " + ("; ".join(failed) or "-"))
            report = "\n".join(lines)
            print(report)
            return ("\n".join(paths), report)

        # 续接判定: 只要一次渲多块就整片顺序续接(上一块末帧 -> 下一块起始图)。
        # 早期只在同组 _A/_B 之间续, 跨分镜的接缝(SB02/SB03/SB08...)因此各渲各的,
        # 出来就是每 10 秒换一个镜头。整片是一条连续镜头时, 必须连跨分镜也接上。
        use_chain = bool(chain_segments and len(work) > 1)

        if work and use_chain:
            lines.append("\n自动续接: 逐段顺序渲, 上一段末帧喂下一段当起始图, 每块渲完立刻精修落盘")
            print("[Batch] 自动续接模式: 逐段顺序渲染 + 逐块落盘")
            order = [n for n, _ in segs]   # 用整份脚本的顺序, 不受 only_segments 影响
            pos = {n: k for k, n in enumerate(order)}
            for i, name, prompt in work:
                if mm.processing_interrupted():
                    break
                seg_sec, seg_frames = spans[name]
                start_img = ref_img if name == ref_target else pre_start.get(name)
                # 脚本顺序里的前一块; 只有它本次也渲了(在同一队列里), 才用它的末帧
                k = pos[name]
                prev_name = order[k - 1] if k > 0 else None
                prev_out = (finals.get(prev_name) or previews.get(prev_name)) if prev_name else None
                if prev_out is not None:
                    try:
                        start_img = str(_last_frame(
                            prev_out, out_root / f"_chain_{_safe_name(name, 0)}.png", wangp))
                        lines.append(f"    {name} 起始图 <- {prev_name} 末帧 {Path(start_img).name}")
                    except Exception as e:
                        lines.append(f"    {name} 续接抽帧失败(退回上一次的图/纯文本): {e}")
                cfg = build_preview_config(
                    prompt=prompt, resolution=preview_resolution, steps=steps, seed=seed,
                    video_length=seg_frames, guidance=guidance,
                    audio_guidance=audio_guidance, flow_shift=flow_shift,
                    image_start=start_img)
                ok, prev, lg = run_job(wangp, cfg, tmp_out, profile=profile, log_cb=_emit,
                                       interrupt_cb=lambda: mm.processing_interrupted())
                if ok:
                    previews[name] = Path(prev)
                    lines.append(f"    {name} preview 完成: {Path(prev).name}")
                else:
                    failed.append(name)
                    lines.append(f"    {name} preview 失败:\n{lg[-600:]}")
                if pbar:
                    pbar.update(1)
                if not ok:
                    continue
                # 立刻精修 + 落盘, 成品就是下一块续接的起点
                fin = _refine_and_save(name, prompt)
                if pbar:
                    pbar.update(1)

        if work and not use_chain:
            cfgs_p = []
            for i, name, prompt in work:
                seg_sec, seg_frames = spans[name]
                cfgs_p.append(build_preview_config(
                    prompt=prompt, resolution=preview_resolution, steps=steps, seed=seed,
                    video_length=seg_frames, guidance=guidance,
                    audio_guidance=audio_guidance, flow_shift=flow_shift,
                    image_start=(ref_img if name == ref_target else pre_start.get(name))))
            lines.append(f"\n合并提交: {len(work)} 段 preview 打包成一次任务队列(模型只装载一次)")
            print(f"[Batch] 合并提交 {len(work)} 段 preview")
            ok1, prevs, log1 = run_queue(wangp, cfgs_p, tmp_out, profile=profile,
                                         log_cb=_emit,
                                         interrupt_cb=lambda: mm.processing_interrupted())
            if ok1 and len(prevs) == len(work):
                for (i, name, prompt), p in zip(work, prevs):
                    previews[name] = Path(p)
                    if pbar:
                        pbar.update(1)
                lines.append(f"    合并 preview 全部完成: {len(prevs)} 段")
            else:
                lines.append(f"    合并 preview 只成功 {len(prevs)}/{len(work)}, 回退逐段重跑")
                print(f"[Batch] 合并 preview 部分失败({len(prevs)}/{len(work)}), 回退逐段")
                if not mm.processing_interrupted():
                    for i, name, prompt in work:
                        if mm.processing_interrupted():
                            break
                        _one_preview(i, name, prompt)

        # refiner 与落盘对两种 preview 路径(合并提交 / 逐段续接)都要跑
        ref_work = [(i, n, p) for (i, n, p) in work if n in previews and n not in saved]
        if ref_work:
            cfgs_r = [build_refiner_config(
                preview_video=str(previews[n]), prompt=refine_map.get(n) or p, steps=refiner_steps,
                seed=seed, guidance=refiner_guidance, flow_shift=refiner_flow_shift,
                weight="bf16")
                for (i, n, p) in ref_work]
            lines.append(f"\n合并提交: {len(ref_work)} 段 refiner 打包成一次任务队列")
            print(f"[Batch] 合并提交 {len(ref_work)} 段 refiner")
            ok2, fins, log2 = run_queue(wangp, cfgs_r, tmp_out, profile=profile,
                                        log_cb=_emit,
                                        interrupt_cb=lambda: mm.processing_interrupted())
            if ok2 and len(fins) == len(ref_work):
                for (i, n, p), f in zip(ref_work, fins):
                    finals[n] = Path(f)
                    if pbar:
                        pbar.update(1)
                lines.append(f"    合并 refiner 全部完成: {len(fins)} 段")
            else:
                lines.append(f"    合并 refiner 只成功 {len(fins)}/{len(ref_work)}, 回退逐段")
                for (i, n, p) in ref_work:
                    if mm.processing_interrupted():
                        break
                    cfg = build_refiner_config(
                        preview_video=str(previews[n]), prompt=refine_map.get(n) or p,
                        steps=refiner_steps,
                        seed=seed, guidance=refiner_guidance, flow_shift=refiner_flow_shift,
                        weight="bf16")
                    ok, fin, lg = run_job(wangp, cfg, tmp_out, profile=profile, log_cb=_emit,
                                          interrupt_cb=lambda: mm.processing_interrupted())
                    if ok:
                        finals[n] = Path(fin)
                    else:
                        failed.append(n)
                        lines.append(f"    {n} refiner 失败:\n{lg[-600:]}")
                    if pbar:
                        pbar.update(1)

        if work:
            for i, name, prompt in work:
                if name in saved:
                    continue          # 续接模式下已经边渲边落了
                fin = finals.get(name)
                if fin is None:
                    if name not in failed:
                        failed.append(name)
                    continue
                dst = _move_out(name, fin)
                try:
                    if name in previews and previews[name].exists():
                        previews[name].unlink()
                except Exception:
                    pass
                done.append(name)
                paths.append(str(dst))
                size_mb = dst.stat().st_size / 2**20 if dst.exists() else 0
                lines.append(f"    {name} 完成 -> {dst.name} ({size_mb:.1f} MB)")
                print(f"[Batch] {name} 完成 -> {dst}")

        lines.append("\n==== 汇总 ====")
        lines.append(f"完成 {len(done)}: " + (", ".join(done) or "-"))
        lines.append(f"跳过 {len(skipped)}: " + (", ".join(skipped) or "-"))
        lines.append(f"失败 {len(failed)}: " + (", ".join(failed) or "-"))

        report = "\n".join(lines)
        print(report)
        return ("\n".join(paths), report)
