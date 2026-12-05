# -*- coding: utf-8 -*-
"""
把 分镜01~10 的官方 JSON（global_layer / dynamic_layer）
编译成 BSAI_Magi2_Batch 能直接吃的「自动续接」渲染稿。

为什么必须切成 10 秒一块：
  WanGP/models/magi2/infos.py 里写死了 preview = 125 帧 @12.5fps（10 秒），
  refiner = 249 帧 @25fps（10 秒输出），都不许改。
  所以每个 15 秒分镜 = 10 秒块 + 5 秒块（第二块照 10 秒渲，只用前 5 秒）。

编译规则：
  - 只保留模型看得懂的字段，20KB 的 JSON 压到 2KB 上下的 caption，
    字段名严格按官方 caption: context / aesthetics / lighting / setting /
    audio / subjects / objects / timeline / forbidden
  - 实体统一用 <subject N> / <object N> 的 ID，跨块复用时 ID 不变，防止换脸换衣
  - 第二块开头强制「直接延续上一帧」，结尾块强制「不许淡黑/白闪/重建场景」
"""

import json
import os
import re
from pathlib import Path

SRC = Path(r"C:\Users\admin\OneDrive\2025AI-完美工作流\Comfyui-BSAI\BSAI电影工厂专用skill\Magi-2专用SKILL\百声芯\Magi2提示词")
OUT_SCRIPT = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\_prompts_storyboard10.txt")
# 调试用: MAGI2_NO_OVERRIDE=1 关掉分镜03 的投影体降级(保留全息老者为实体人形);
# MAGI2_OUT_SUFFIX=_holo 把结果写到另一个文件, 不动正式稿
NO_OVERRIDE = os.environ.get("MAGI2_NO_OVERRIDE") == "1"
if os.environ.get("MAGI2_OUT_SUFFIX"):
    OUT_SCRIPT = OUT_SCRIPT.with_name(OUT_SCRIPT.stem + os.environ["MAGI2_OUT_SUFFIX"] + ".txt")

BLOCK = 10.0          # 每块 10 秒（模型硬限制）
PREVIEW_FRAMES = 125
# 官方 prompt skill 要求: 时间码独占一行, 动作写下一行。
# 设 False 可退回旧的单行写法 "- 00:00.0-00:03.0 动作"。
TL_SPLIT = True
# 抗叠影模式: 一块 10 秒里只留一个主动作 + 一个连续运镜, 不给模型"多机位/多相位"可叠的材料
ANTI_GHOST = True


def tc(sec):
    sec = max(0.0, float(sec))
    m = int(sec // 60)
    return f"{m:02d}:{sec - m * 60:04.1f}"


_SHOT_LABEL = re.compile(
    r"^\s*(?:(?:an?|the)\s+)?[A-Za-z\-' ]{0,60}"
    r"(?:shot|angle|view|close[\- ]?up|framing|over[\- ]the[\- ]shoulder|establishing)"
    r"[A-Za-z\-' ]{0,30}\s*:\s*", re.I)
_CUT_LABEL = re.compile(r"^\s*(?:cut(?:\s+to|\s+back\s+to)?|match\s+cut)\s+", re.I)
_CAM_WORD = re.compile(r"\b(camera|lens|zoom(?:ing)?|pans?|tilts?|dolly|crane(?:s|d)?|"
                       r"tracking shot|handheld|focus pull|re-?fram(?:e|ing)|push(?:es)? in)\b", re.I)

# 投影类主体(全息/光形)检测: 这类块的透明度措辞会渗到真人身上, 要单独收口
PROJECTION_MARK = re.compile(r"(projected|projection|hologra|made of light|blue-white light)", re.I)

# 透明措辞一律改成不透明/光形正向描述: 模型只吃正向词, "半透明"会被搬到真人身上
_PURIFY = [
    (r"thirty percent translucent", "cut from crisp blue-white light"),
    (r"semi-?transparent", "opaque"),
    (r"a sheer hem", "a plain hem"),
    (r"\bsheer\b", "opaque"),
    (r"\btranslucent\b", "light-formed"),
    (r"a light-formed bust", "a bust of blue-white light"),
    (r"\bthe bust's\b", "the panel's"),
    (r"\bthe bust\b", "the panel portrait"),
    (r"\bthe projected bust\b", "the panel portrait"),
    (r"holographic bust", "projected bust"),
    (r"holographic terminal", "projector terminal"),
    (r"holographic", "projected"),
    (r"a light-formed panel", "a panel of blue-white light"),
    (r"faint rim glow", "crisp bright edge"),
    (r"\bsee-through\b", "opaque"),
    (r"\ba opaque\b", "an opaque"),
    (r"\ba light-formed\b", "a figure of blue-white light"),
]


def purify(text):
    for pat, rep in _PURIFY:
        text = re.sub(pat, rep, text, flags=re.I)
    return text


# 投影老者(全息老板)保留成"实心发光的半身人形", 不降级成平面海报 ——
# 2026-12-05 实测: 叠影的真正来源是精修阶段吃了长结构化稿, 改成精修短稿后用实体投影也干净,
# 所以这里只锁"实心/单个人形/边缘干净", 不靠减少人形来规避。
SUBJECT_OVERRIDE = {
    ("分镜03", "<subject 3>"): dict(
        description="a projected bust of an older man standing inside the tall blue-white panel",
        appearance_details=("drawn in solid sharp blue-white light with clean crisp edges: one head, "
                            "one chest, two arms and two open hands, all of them staying inside the "
                            "bright rectangle of the panel"),
        clothing="a dark high-collared jacket drawn in crisp blue-white light",
    ),
}

TIMELINE_OVERRIDE = {
    ("分镜03", 6.0): (
        "The panel fills out into a tall rectangle of blue-white light and a solid projected bust of "
        "an older man settles inside it, crisp-edged and fully lit; <subject 2> lunges at the bright "
        "panel, passes through the open light beside it, clips <object 2> with his head and yelps; "
        "<subject 1> turns toward the panel and speaks first."),
    ("分镜03", 9.0): (
        "Inside the panel the projected man turns his head and raises one open hand while the summons "
        "plays out through the terminal speaker; <subject 2> pops his head around the table and barks "
        "three times; <subject 1> presses his crown with one hand while her pupils tighten and her "
        "fingertips hover at the panel edge."),
    ("分镜03", 12.0): (
        "<subject 1> sweeps her hand across the panel and its light breaks into settling specks; she "
        "turns and walks toward the hall with her hem swinging, <subject 2> trotting at her ankle."),
}
DESC_OVERRIDE = {
    "分镜03": [
        (r"projects a (?:translucent|holographic|light-formed)?\s*bust[^.;]*?invitation",
         "lights a tall blue-white panel above the table that carries the invitation"),
        (r"holographic terminal", "projector terminal"),
    ],
}


def _ov(table, src_key, key):
    if NO_OVERRIDE:
        return None
    for (sk, k2), v in table.items():
        if src_key.startswith(sk) and k2 == key:
            return v
    return None


def deghost_text(text):
    """剥掉段描写里的机位/景别语言。

    叠影的主要来源之一: 每个 3 秒节拍各带一句"换个机位/推近/过肩", 但 10 秒是一镜到底,
    模型没法切, 只能把两个机位的画面叠在一起。整块只保留 body 里那一条连续机位。
    """
    text = _SHOT_LABEL.sub("", text)
    text = _CUT_LABEL.sub("", text)
    # "The camera cranes in along the corridor, revealing X" -> "revealing X" (只砍机位短语, 保住动作)
    text = re.sub(r"(?:^|[;.]\s+)(?:the\s+)?camera[^,;.]*[,.](?![0-9])", "", text, flags=re.I)
    text = re.sub(r"(?:^|[;.]\s+)(?:the\s+)?camera[^;.]*[;.]", "", text, flags=re.I)
    parts = [p.strip() for p in re.split(r"(?<=[;.])\s+", text) if p.strip()]
    keep = [p for p in parts if not _CAM_WORD.search(p)]
    return " ".join(keep).strip() if keep else text.strip()


def parse_range(s):
    """'00:09.0-00:12.0' -> (9.0, 12.0)"""
    m = re.findall(r"(\d{2}:\d{2}\.\d)", str(s))
    if len(m) < 2:
        return (0.0, 0.0)

    def to_sec(x):
        mm, ss = x.split(":")
        return int(mm) * 60 + float(ss)

    return (to_sec(m[0]), to_sec(m[1]))


def sq(s, limit=None):
    s = " ".join(str(s or "").split())
    if not limit or len(s) <= limit:
        return s
    # 按词边界截断, 不要把单词切成 "re" 这种半截
    head = s[:limit]
    cut = head.rsplit(" ", 1)[0].rstrip(",;:-")
    # 若截断点前有完整句, 收在句号上, 不要留 "against." 这种残句
    if "." in cut[:-1]:
        cut = cut[:cut.rindex(".") + 1]
    else:
        cut = cut + "."
    return cut


def compile_caption(data, block_idx, n_blocks, block_start, block_end, used_end=None, src_key=""):
    """block_idx 从 1 开始；block_start/end 是原始分镜里的绝对秒。"""
    g = data["global_layer"]
    segs = data["dynamic_layer"]["timeline_segments"]

    context = sq(g.get("context"), 180)
    raw_desc = str(g.get("description") or "")
    for pat, rep in DESC_OVERRIDE.get(next((k for k in DESC_OVERRIDE if src_key.startswith(k)), ""), []):
        raw_desc = re.sub(pat, rep, raw_desc, flags=re.I)
    desc = sq(raw_desc, 320)

    a = g.get("aesthetics", {})
    aesthetics = (f"style={sq(a.get('style'))}; contrast={sq(a.get('contrast'))}; "
                  f"saturation={sq(a.get('saturation'))}; color={sq(a.get('color_scheme'))}; "
                  f"mood={sq(a.get('mood_atmosphere'))}")

    li = g.get("lighting_baseline", {})
    lighting = (f"{sq(li.get('conditions'))}; direction={sq(li.get('direction'))}; "
                f"shadows={sq(li.get('shadows'))}; consistency={sq(li.get('source_consistency'))}")

    setting = sq(g.get("environment_baseline", {}).get("background_setting"), 240)

    au = g.get("audio_baseline", {})
    lang = sq(au.get("dialogue", {}).get("language")) or "None"
    ambience = sq(au.get("ambience"), 200)

    # 本块覆盖的段（跨块的段截断到块边界）
    lines_tl = []
    first_cam = ""
    tail_clipped = False
    for s in segs:
        b = s.get("segment_basic_info", {})
        s0, s1 = parse_range(b.get("timestamp_range"))
        if s1 <= block_start or s0 >= block_end:
            continue
        lo = max(s0, block_start)
        hi = min(s1, block_end)
        clipped_tail = hi < s1 - 0.05
        ov = _ov(TIMELINE_OVERRIDE, src_key, round(s0, 1))
        text = ov if ov else sq(b.get("segment_description"), 320)
        if ANTI_GHOST:
            text = deghost_text(text)
        if clipped_tail:
            # 只保留这个节拍最前面的动作，然后明确收尾，避免 1 秒里塞 3 秒的动作
            clauses = [c.strip() for c in re.split(r"(?<=;)\s+", text) if c.strip()]
            text = " ".join(clauses[:2]).rstrip(";, ")
            if not text.endswith("."):
                text += "."
            text += (" The take ends right here, still inside this same beat: the same framing "
                     "and the same motion carry straight on to the last frame.")
            tail_clipped = True
        cam = b.get("camera_delta", {})
        mv = cam.get("camera_movement", {}) or {}
        cam_txt = ""
        if mv:
            cam_txt = (f"camera {sq(mv.get('type'))}, {sq(mv.get('direction'))}, "
                       f"{sq(mv.get('intensity'))}")
        if cam.get("composition") and not ANTI_GHOST:
            cam_txt += f"; composition {sq(cam.get('composition'), 120)}"
        if ANTI_GHOST and cam_txt and not first_cam:
            # 整块只认第一条运镜, 作为唯一一条连续机位; 去掉开头的 "camera" 避免正文重复
            first_cam = re.sub(r"^\s*camera\s+", "", cam_txt).strip()
        bg = sq(b.get("active_background"), 120)
        one = text
        if cam_txt and not ANTI_GHOST:
            one += f" ({cam_txt})"
        if bg:
            one += f" Background: {bg}."
        lines_tl.append((lo - block_start, hi - block_start, one))

    # 块尾收口：A 块若已在上面的节拍里收尾，就不再重复加锚点
    if block_idx < n_blocks and not tail_clipped:
        lines_tl.append((max(0.0, (block_end - block_start) - 1.0), block_end - block_start,
                         "the take ends on this beat, still inside the same continuous motion "
                         "and the same framing."))
    elif block_idx >= n_blocks:
        # B 块只取前 5 秒，剩下 5 秒给模型一个"顺其自然滑走"的指令，避免它自己加戏
        start_extra = max(0.0, (used_end or block_end) - block_start)
        lines_tl.append((start_extra, max(start_extra + 0.1, BLOCK),
                         "the motion simply continues along the same trajectory at the same pace; "
                         "the same subject, the same room and the same light stay in the frame "
                         "to the last moment."))

    # subjects / objects
    subj_lines = []
    has_proj_subject = False
    for s in g.get("alive_subjects_static", []):
        va = dict(s.get("visual_attributes", {}) or {})
        sdesc = sq(s.get("description"), 90)
        so = _ov(SUBJECT_OVERRIDE, src_key, s.get("subject_id"))
        if so:
            has_proj_subject = True
            va.update({k: v for k, v in so.items() if k != "description"})
            sdesc = so.get("description", sdesc)
        bits = []
        for k, label in (("gender", "gender"), ("age_group", "age"), ("ethnicity", "ethnicity"),
                         ("facial_features", "face"), ("clothing", "clothing"),
                         ("appearance_details", "detail")):
            if va.get(k) and str(va.get(k)).lower() not in ("n/a", "none"):
                bits.append(f"{label}={sq(va.get(k), 120)}")
        subj_lines.append(
            f" - {s.get('subject_id')} | {sdesc} :: " + "; ".join(bits)
        )

    obj_lines = []
    for o in g.get("objects_static", []):
        bits = [f"shape={sq(o.get('shape_and_color'), 100)}",
                f"texture={sq(o.get('texture'), 80)}",
                f"size={sq(o.get('relative_size'), 60)}"]
        obj_lines.append(f" - {o.get('object_id')} | {sq(o.get('description'), 80)} :: " + "; ".join(bits))

    # 动作音频（块内的特殊音效）
    sfx = []
    for s in segs:
        s0, s1 = parse_range(s.get("segment_basic_info", {}).get("timestamp_range"))
        if s1 <= block_start or s0 >= block_end:
            continue
        for ev in (s.get("audio", {}) or {}).get("special_audio_events", []) or []:
            sfx.append(f"{sq(ev.get('sound_description'), 70)} at {tc(parse_range(ev.get('timestamp') + '-' + ev.get('timestamp'))[0] - block_start)}")
    audio = f"language={lang}; ambience={ambience}"
    if sfx:
        audio += "; sfx=" + "; ".join(sfx[:6])

    # 正文
    body = f"{desc} A single continuous {BLOCK:g}-second take, one unbroken shot."
    if ANTI_GHOST:
        _allsub = " ".join(str(x.get("description", "")) for x in g.get("alive_subjects_static", []))
        if "woman" in _allsub:
            body += (" The woman appears exactly once in the frame at every moment: one head, one "
                     "pair of arms, one pair of legs, one white dress, one continuous crisp outline.")
        elif "dog" in _allsub.lower():
            body += (" The dog appears exactly once in the frame at every moment: one head, four "
                     "legs, one tail, one red collar with a small brass bell, one continuous crisp "
                     "outline.")
        if first_cam:
            # 大幅运镜会在 40 步采样里留下主体拖影(实测 ST03_A 3.2s 处多出第二个白裙人形),
            # 改成"整段只走一步"的缓移: 画面仍有生命感, 但不给模型留旧位置残影
            body += (" Camera: one single slow drift forward across the whole ten seconds, no "
                     "more than a single step, at the same eye height and the same focal length; "
                     "one framing holds from the first frame to the last.")
    if block_idx > 1:
        body += (" This shot continues the previous frame directly: the room, the light, "
                 "the subjects and the props are already in place in the very first frame.")
    else:
        body += " The action is already underway in the very first frame, mid-motion."

    lines = [f"context: {context}", "", body, "",
             f"aesthetics: {aesthetics}", "",
             f"lighting: {lighting}", "",
             f"setting: {setting}", "",
             f"audio: {audio}", "",
             "subjects:"]
    lines += subj_lines
    if obj_lines:
        lines += ["", "objects:"]
        lines += obj_lines
    lines += ["", "timeline:"]
    for lo, hi, text in lines_tl:
        if hi <= lo:
            continue
        # 官方 SKILL.md 第 5 条: 时间码独占一行, 动作写下一行
        if TL_SPLIT:
            lines.append("")
            lines.append(f"{tc(lo)}-{tc(hi)}")
            lines.append(text)
        else:
            lines.append(f" - {tc(lo)}-{tc(hi)} {text}")

    # 正向连续性声明：模型只吃正向描述，负向词表反而会把缺陷概念写进条件里
    continuity = (
        "continuity: every person in the room is solid and fully opaque — the white silk dress "
        "reads as solid white fabric with a soft matte sheen, her arms, legs, hair and face each "
        "keep one continuous crisp outline, and her body casts one soft shadow on the floor; "
        "the same face, the same hairstyle and the same clothing carry from the first frame to the "
        "last; the room, the furniture and the light keep their exact positions; the take runs "
        "straight through in real time at a natural pace")
    if has_proj_subject or PROJECTION_MARK.search(body + "\n".join(subj_lines)):
        continuity += ("; the older man appears only as a flat lit picture printed inside the "
                       "bright rectangle of the panel, hard clean edges, as flat as a lit poster, "
                       "and that rectangle stands completely separate from the woman")
    lines += ["", continuity]
    return purify("\n".join(lines).strip())


def _first_clause(text, limit=140):
    """取一句里的前 1-2 个小句, 给短稿用。"""
    parts = [c.strip(" ,;") for c in re.split(r"(?<=[;,])\s+", text or "") if c.strip()]
    out = ""
    for c in parts:
        if out and len(out) + len(c) > limit:
            break
        out = f"{out} {c}".strip() if out else c
    out = out.rstrip(";, ")
    return out if out.endswith(".") else out + "."


_TAG = re.compile(r"<\s*(?:subject|object)\s*\d+\s*>|\[\s*(?:subject|object)\s*\d+\s*\]", re.I)
_DANGLE = {"a", "an", "the", "with", "and", "of", "in", "at", "to", "on", "for", "from",
           "by", "as", "than", "into", "over", "under", "his", "her", "their", "its",
           "camera", "right", "left", "one"}


def _clip(text, limit):
    """干净的短句: 去标签、优先按句/分号边界截断、去掉悬空虚词, 以句号收尾。"""
    t = _TAG.sub(" ", str(text or ""))
    t = re.sub(r"[\r\n]+", " ", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ,;.-")
    # 标签被剥掉后留下的 " the terminal on , 唤醒" 这类悬空介词
    t = re.sub(r"\b(?:on|in|at|to|with|by|from|of|and)\s+([,.;])", r"\1", t)
    if len(t) > limit:
        head = t[:limit]
        cut = max(head.rfind(". "), head.rfind("; "), head.rfind(", "))
        t = head[:cut + 1] if cut > limit * 0.45 else head.rsplit(" ", 1)[0]
    words = t.split()
    while words and words[-1].lower().strip(",;.") in _DANGLE:
        words.pop()
    t = " ".join(words).strip(" ,;.-")
    if not t:
        return ""
    return t[0].upper() + t[1:] + "."


def _short_name(desc, fallback="the figure"):
    """给 <subject N> / <object N> 找一个能直接读的短名字, 免得剥标签后句子缺主语。"""
    d = str(desc or "").lower()
    for key, name in (("woman", "the woman"), ("girl", "the girl"), ("man", "the man"),
                      ("dog", "the dog"), ("cat", "the cat"), ("child", "the child"),
                      ("boy", "the boy"), ("terminal", "the terminal"),
                      ("panel", "the panel"), ("table", "the side table"),
                      ("lamp", "the lamp"), ("sofa", "the sofa"), ("door", "the door"),
                      ("phone", "the phone"), ("cup", "the cup"), ("box", "the box")):
        if key in d:
            return name
    words = [w for w in _TAG.sub(" ", str(desc or "")).split()
             if w.lower() not in ("a", "an", "the", "slim", "small", "large", "thin")]
    return "the " + " ".join(words[:2]).strip(" ,.") if words else fallback


def build_refine_caption(data, block_idx, block_start, block_end, src_key=""):
    """refiner 专用短稿: 一段自然语言, 无时间码、无计数句、无 <subject N> 标签。

    2026-12-05 实测: 同一个 preview, 喂长结构化稿精修会出"半透明第二层手臂",
    换这段几十词的整段描述就完全干净 —— 精修只该拿到"这一块整体长什么样、
    在做什么", 不该拿到逐拍互相冲突的时序指令。
    """
    g = data["global_layer"]
    segs = data["dynamic_layer"]["timeline_segments"]

    names = {}
    subs = []
    for s in g.get("alive_subjects_static", []):
        so = _ov(SUBJECT_OVERRIDE, src_key, s.get("subject_id"))
        desc = so.get("description") if so else s.get("description")
        sid = s.get("subject_id") or ""
        names[sid] = _short_name(desc)
        d = _clip(desc, 70).rstrip(".")
        if d:
            subs.append(d[0].lower() + d[1:])
    for o in g.get("objects_static", []):
        names[o.get("object_id") or ""] = _short_name(o.get("description"), "the prop")
    subj_txt = ", ".join(subs)

    def detag(text):
        def rep(m):
            return names.get(m.group(0), names.get(m.group(0).strip("<>[] "), _short_name(m.group(0))))
        return _TAG.sub(rep, str(text or ""))

    beats = []
    for s in segs:
        b = s.get("segment_basic_info", {})
        s0, s1 = parse_range(b.get("timestamp_range"))
        if s1 <= block_start or s0 >= block_end:
            continue
        ov = _ov(TIMELINE_OVERRIDE, src_key, round(s0, 1))
        t = ov if ov else str(b.get("segment_description") or "")
        t = re.sub(r"(?i)\bthe camera[^.;]*[.;]?", " ", detag(t))
        t = _clip(t, 150).rstrip(".")
        if t:
            beats.append(t[0].lower() + t[1:])
    action = _clip("; ".join(beats[:3]), 210)

    setting = _clip(g.get("environment_baseline", {}).get("background_setting"), 90).rstrip(".")
    light = _clip(g.get("lighting_baseline", {}).get("conditions"), 60).rstrip(".")
    a = g.get("aesthetics", {})
    style = str(a.get("style") or "").strip().rstrip(".")
    mood = str(a.get("mood_atmosphere") or "").strip().rstrip(".")

    bits = []
    if subj_txt:
        bits.append(f"{subj_txt}.")
    if action:
        bits.append(action)
    if setting:
        bits.append(f"{setting}.")
    if light:
        bits.append(f"{light}.")
    bits.append("One steady camera, one framing for the whole take, natural real-time motion.")
    look = ". ".join(x for x in (style, mood) if x)
    if look:
        bits.append(f"{look}.")
    return purify(" ".join(x for x in bits if x).strip())


def main():
    files = sorted(SRC.glob("分镜*.json"))
    if not files:
        raise SystemExit(f"没找到分镜 JSON: {SRC}")
    # 先把最难的一块(3 个主体 + 投影面板)排到最前面渲, 好尽早看到它到底干不干净
    if os.environ.get("MAGI2_FIRST"):
        first = os.environ["MAGI2_FIRST"]
        files = ([f for f in files if first in f.name] +
                 [f for f in files if first not in f.name])

    blocks_out = []
    for i, f in enumerate(files, 1):
        data = json.load(open(f, encoding="utf-8"))
        dur = float(data["global_layer"]["video_metadata"]["duration"])
        num = int((re.search(r"分镜(\d+)", f.name) or re.search(r"(\d+)", f.name)).group(1))
        key = f"ST{num:02d}"
        name_a = f"{key}_A"
        name_b = f"{key}_B"

        cap_a = compile_caption(data, 1, 2, 0.0, min(BLOCK, dur), None, f.name)
        ref_a = build_refine_caption(data, 1, 0.0, min(BLOCK, dur), f.name)
        blocks_out.append((name_a, cap_a, ref_a))
        if dur > BLOCK:
            cap_b = compile_caption(data, 2, 2, BLOCK, dur, dur, f.name)
            ref_b = build_refine_caption(data, 2, BLOCK, dur, f.name)
            blocks_out.append((name_b, cap_b, ref_b))

    parts = []
    for i, (name, cap, ref) in enumerate(blocks_out, 1):
        body = f"### {name}\n{cap}"
        if ref:
            body += f"\n\n>>>REFINE\n{ref}"
        parts.append(body)
    text = "\n\n".join(parts) + "\n"
    OUT_SCRIPT.write_text(text, encoding="utf-8")

    print(f"分镜文件: {len(files)}  输出块: {len(blocks_out)}")
    print(f"总字符: {len(text)}  写到: {OUT_SCRIPT}")
    for name, cap, ref in blocks_out:
        print(f"  {name:28s} 长稿 {len(cap):5d} 字符 | 短稿 {len(ref):4d} 字符")


if __name__ == "__main__":
    main()












