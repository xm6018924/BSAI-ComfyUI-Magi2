# -*- coding: utf-8 -*-
"""18 秒连续镜头 -> 两个 10 秒块(第二块用第一块末帧续写) -> 拼成 18 秒成片。

MAGI-2 preview 单次被模型锁死在 125 帧(10s), 所以超长镜头只能切块:
  block1: 0-10s  -> preview -> refiner -> 249 帧 1080p
  block2: 10-18s -> 取 block1 preview 末帧当 image_start 续写 -> refiner
拼接: block1 全部 + block2 前 N 帧, 凑满 18s。

用法:
    python _timeline_run.py --dry     # 只切块打印 prompt
    python _timeline_run.py           # 真渲
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2")
sys.path.insert(0, str(BASE))
from nodes.bridge import (build_preview_config, build_refiner_config,  # noqa: E402
                          run_job, find_wangp, default_output_dir)

WANGP = find_wangp("")
OUT = Path(r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\output\magi2")
SRC = BASE / "_user_script_en.txt"
STATUS = BASE / "_timeline_status.txt"
FFDIR = WANGP / "ffmpeg_bins"
FFMPEG = FFDIR / "ffmpeg.exe"
FFPROBE = FFDIR / "ffprobe.exe"

TOTAL_SECONDS = 18.0
BLOCK_SECONDS = 10.0
FPS = 25.0
SEED = 42

HEADS = ["Overall Requirements", "Scene", "People", "Timeline",
         "Final Scene Requirements", "Forbidden"]
TC = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*[–\-—~]\s*(\d+(?:\.\d+)?)\s*s?\s*$")


def log(msg):
    line = f"[{time.strftime('%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(STATUS, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def split_sections(text):
    lines = text.split("\n")
    pos = {}
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s in HEADS and s not in pos:
            pos[s] = i
    order = sorted(pos.items(), key=lambda kv: kv[1])
    secs = {}
    for k, (name, start) in enumerate(order):
        end = order[k + 1][1] if k + 1 < len(order) else len(lines)
        secs[name] = "\n".join(lines[start + 1:end]).strip()
    return secs


def parse_timeline(block):
    entries, cur = [], None
    for ln in block.split("\n"):
        m = TC.match(ln)
        if m:
            cur = [float(m.group(1)), float(m.group(2)), []]
            entries.append(cur)
        elif cur is not None and ln.strip():
            cur[2].append(ln.strip())
    return [(a, b, " ".join(t)) for a, b, t in entries]


def chunk(entries, limit):
    blocks, cur = [], []
    for e in entries:
        if cur and (e[1] - cur[0][0]) > limit:
            blocks.append(cur)
            cur = []
        cur.append(e)
    if cur:
        blocks.append(cur)
    return blocks


def tc(sec):
    """秒 -> MAGI-2 caption 的 00:00.0 时间码。"""
    sec = max(0.0, sec)
    m = int(sec // 60)
    return f"{m:02d}:{sec - m * 60:04.1f}"


GROUND_LOCK = ("camera locked at ground-level pedestrian eye level for the whole shot, "
               "no rising, no flying, no aerial or rooftop overview")


META_CUT = re.compile(r"using the uploaded original as the motion reference[^.]*\.?", re.I)
META_HEAD = re.compile(r"^Create an? \d+(?:\.\d+)?-second[^.]*\.\s*", re.I)


def build_caption(secs, block, idx=1, n_blocks=1):
    """把自由格式脚本编译成 MAGI-2 要的 caption 格式(context/aesthetics/subjects/timeline)。

    自由格式段落会让模型丢约束, 官方要求结构化 caption, 所以这里做一次编译。
    overall 里的元指令(18 秒/1080p/用原片做运动参考)不进 caption, 只把约束并进 forbidden。
    """
    a0 = block[0][0]
    scene = " ".join(secs.get("Scene", "").split())
    overall = " ".join(secs.get("Overall Requirements", "").split())
    forbid = " ".join(secs.get("Forbidden", "").split())
    forbid = META_CUT.sub("", forbid)

    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", scene) if s.strip()]
    context = sents[0] if sents else (scene[:160] or "a lived-in city street")
    style = next((s for s in sents if re.search(r"anime|style|painted|cel shading|linework", s, re.I)), "")
    light = next((s for s in sents if re.search(r"light|sun|sky|cloud|shadow", s, re.I)), "")
    aesthetics = (f"style={style or 'refined anime hand-painted background, clean linework, soft cel shading'}; "
                  f"mood=lived-in, warm, orderly; color={light or 'golden late-afternoon light, blue sky with white clouds'}")

    body = (f"A continuous {BLOCK_SECONDS:g}-second walk along this street, {GROUND_LOCK}. "
            f"People are already walking on the sidewalk in the very first frame, mid-stride; "
            f"each weight-bearing foot plants on the pavement with a contact shadow, no floating, no foot-sliding.")
    if idx > 1:
        body += (" This shot continues the previous frame directly: the street, the people and the light "
                 "are already established, so no rebuilding, no re-assembly, no reintroduction of the scene.")

    audio = ("language=None; ambience=light street ambience, footsteps on pavement, "
             "distant traffic, soft pedestrian chatter")

    subjects = [
        " - subject 1 | adult pedestrian, near-to-mid shot (sidewalk) :: gender=male; age_group=adult; clothing=casual coat",
        " - subject 2 | adult pedestrian, mid distance (sidewalk) :: gender=female; age_group=adult; clothing=light jacket",
        " - subject 3 | adult pedestrian waiting to cross (crosswalk) :: gender=male; age_group=adult; clothing=neutral shirt",
    ]

    lines = [f"context: {context}", "", body, "",
             f"aesthetics: {aesthetics}", "", f"audio: {audio}", "", "subjects:"]
    lines += subjects
    lines += ["", "timeline:"]
    for j, (a, b, t) in enumerate(block):
        desc = " ".join(t.split())
        if not re.search(r"camera|shot|frame", desc, re.I):
            desc += " " + GROUND_LOCK + "."
        if idx < n_blocks and j == len(block) - 1:
            desc += (" The shot ends while still inside the tunnel at ground level: "
                     "no bloom, no white flash, no overexposure, no fade to black.")
        lines.append(f" - {tc(a - a0)}-{tc(b - a0)} {desc}")

    extra = ("white flash, overexposure, bloom before the transition, aerial shots, rooftop overview, "
             "camera rising or descending, scene rebuilt from black")
    forb = (forbid + ", " + extra) if forbid else extra
    lines += ["", f"forbidden: {forb[:700]}"]
    return "\n".join(lines).strip()


def probe_frames(path):
    r = subprocess.run([str(FFPROBE), "-v", "error", "-select_streams", "v:0",
                        "-count_frames", "-show_entries", "stream=nb_read_frames",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return int(r.stdout.strip() or 0)


def grab_frame(video, idx, dst):
    n = probe_frames(video)
    if n <= 0:
        raise RuntimeError(f"读不到帧数: {video}")
    idx = max(0, min(idx, n - 1))
    subprocess.run([str(FFMPEG), "-y", "-v", "error", "-i", str(video),
                    "-vf", f"select=eq(n\\,{idx})", "-frames:v", "1", str(dst)],
                   check=True)
    log(f"取第 {idx} 帧 (共 {n}) -> {dst.name}")
    return dst


def luma_series(video):
    """逐帧 YAVG 亮度, 用来判定过曝 / 黑帧。"""
    safe = str(Path(video)).replace("\\", "/").replace(":", "\\:")
    r = subprocess.run([str(FFPROBE), "-v", "error", "-f", "lavfi",
                        "-i", f"movie='{safe}',signalstats",
                        "-show_entries", "frame_tags=lavfi.signalstats.YAVG",
                        "-of", "csv=p=0"], capture_output=True, text=True)
    vals = []
    for line in r.stdout.splitlines():
        line = line.strip().rstrip(",")
        if not line:
            continue
        try:
            vals.append(float(line.split(",")[0]))
        except ValueError:
            pass
    return vals


def find_safe_cut(video, want, lo=45.0, hi=205.0, stable=10):
    """从 want 往前找亮度稳定的一段, 避开过曝/黑帧再续写。

    块1 结尾如果冲成纯白或掉黑, 直接拿它做 image_start 会让块2 从废帧里"开窗"。
    这里回退到一个稳定帧, 牺牲几帧长度换掉整段畸形。
    """
    lum = luma_series(video)
    if not lum:
        log("质检: 亮度序列读不到, 用原切点")
        return want
    top = min(want, len(lum) - 1)
    seg = lum[max(0, top - stable):top + 1]
    if seg and all(lo <= v <= hi for v in seg):
        return top
    for n in range(top, stable, -1):
        seg = lum[n - stable:n + 1]
        if seg and all(lo <= v <= hi for v in seg):
            log(f"质检: 第 {top} 帧亮度 {lum[top]:.0f} 越界, 回退到安全帧 {n} (亮度 {lum[n]:.0f})")
            return n
    log("质检: 整段无稳定帧, 保留原切点")
    return top


def concat(b1, b2, dst, take1, take2):
    """b1 取前 take1 帧 + b2 取前 take2 帧, 音频同步截断。"""
    fc = (f"[0:v]trim=end_frame={take1},setpts=PTS-STARTPTS[v0];"
          f"[0:a]atrim=end={take1 / FPS:.4f},asetpts=PTS-STARTPTS[a0];"
          f"[1:v]trim=end_frame={take2},setpts=PTS-STARTPTS[v1];"
          f"[1:a]atrim=end={take2 / FPS:.4f},asetpts=PTS-STARTPTS[a1];"
          f"[v0][v1]concat=n=2:v=1:a=0[v];"
          f"[a0][a1]concat=n=2:v=0:a=1[a]")
    subprocess.run([str(FFMPEG), "-y", "-v", "error", "-i", str(b1), "-i", str(b2),
                    "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                    "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                    str(dst)], check=True)
    log(f"拼接完成: {dst.name}  {take1}+{take2}={take1 + take2} 帧 "
        f"({(take1 + take2) / FPS:.2f}s)")


def main():
    argv = sys.argv[1:]
    dry = "--dry" in argv
    turbo = "--turbo" in argv
    decoder = "turbo" if turbo else "wan"
    ref_video = None
    if "--ref-video" in argv:
        j = argv.index("--ref-video")
        if j + 1 < len(argv):
            ref_video = Path(argv[j + 1])
            if not ref_video.is_file():
                raise RuntimeError(f"参考视频不存在: {ref_video}")
    text = SRC.read_text(encoding="utf-8")
    secs = split_sections(text)
    entries = parse_timeline(secs.get("Timeline", ""))
    if not entries:
        raise RuntimeError("Timeline 里没找到 '0-3s' 这类时间码")
    blocks = chunk(entries, BLOCK_SECONDS)
    log(f"Timeline {len(entries)} 条, 切成 {len(blocks)} 块: "
        + ", ".join(f"{b[0][0]:g}-{b[-1][1]:g}s" for b in blocks))
    prompts = []
    for i, b in enumerate(blocks, 1):
        p = build_caption(secs, b, i, len(blocks))
        prompts.append(p)
        (BASE / f"_prompt_block{i}.txt").write_text(p, encoding="utf-8")
        log(f"块{i}: {b[0][0]:g}-{b[-1][1]:g}s, caption {len(p)} 字符")
    if dry:
        for i, p in enumerate(prompts, 1):
            print(f"\n=============== 块{i} ===============\n{p}")
        return

    tmp = default_output_dir(WANGP)
    OUT.mkdir(parents=True, exist_ok=True)
    finals = []
    prev_video = None
    take1 = None
    for i, b in enumerate(blocks, 1):
        cfg_kw = dict(prompt=prompts[i - 1], resolution="896x512", steps=100,
                      seed=SEED, video_length=125, guidance=5.0,
                      audio_guidance=7.0, flow_shift=7.0, video_decoder=decoder)
        cfg = build_preview_config(**cfg_kw)
        if i == 1 and ref_video is not None:
            frame = grab_frame(ref_video, 0, BASE / "_startframe_ref.png")
            cfg["image_start"] = str(frame.resolve())
            cfg["image_prompt_type"] = "S"
            log(f"块1: 用参考视频首帧对齐 -> {frame.name}")
        if prev_video is not None:
            frame = grab_frame(prev_video, take1, BASE / f"_startframe_block{i}.png")
            cfg["image_start"] = str(frame.resolve())
            cfg["image_prompt_type"] = "S"
            log(f"块{i}: 用块{i - 1}第 {take1} 帧续写 -> {frame.name}")
        log(f"块{i}: preview 开始 ({b[0][0]:g}-{b[-1][1]:g}s)")
        ok, prev, log1 = run_job(WANGP, cfg, tmp, profile=4,
                                 log_cb=lambda m: None)
        if not ok:
            log(f"块{i} preview 失败:\n{log1[-1200:]}")
            return
        log(f"块{i}: preview 完成 -> {Path(prev).name}")
        if i == 1:
            cut_p = find_safe_cut(prev, 124)
            take1 = min(cut_p * 2, 249)
            log(f"块1: 安全切点 preview 第 {cut_p} 帧 -> refiner 第 {take1} 帧 ({take1 / FPS:.2f}s)")
        cr = build_refiner_config(preview_video=str(prev), prompt=prompts[i - 1],
                                  steps=5, seed=SEED, guidance=2.0, flow_shift=5.0,
                                  video_decoder=decoder)
        log(f"块{i}: refiner 开始")
        ok, fin, log2 = run_job(WANGP, cr, tmp, profile=4,
                                log_cb=lambda m: None)
        if not ok:
            log(f"块{i} refiner 失败:\n{log2[-1200:]}")
            return
        dst = OUT / f"timeline18_block{i}.mp4"
        if dst.exists():
            dst.unlink()
        Path(fin).replace(dst)
        log(f"块{i}: 完成 {dst.name} {dst.stat().st_size / 2**20:.1f} MB")
        prev_video = Path(prev)
        finals.append(dst)

    if len(finals) < 2:
        log("块数不足 2, 不拼接")
        return
    total = int(round(TOTAL_SECONDS * FPS))
    b1_frames = probe_frames(finals[0])
    b2_frames = probe_frames(finals[1])
    take2 = min(total - take1, b2_frames)
    if take1 + take2 < total:
        log(f"注意: 总长不足 {TOTAL_SECONDS:g}s, 实测 {(take1 + take2) / FPS:.2f}s "
            f"(块1 {b1_frames} 帧只取 {take1}, 块2 {b2_frames} 帧只取 {take2})")
    concat(finals[0], finals[1], OUT / "timeline18_final.mp4", take1, take2)
    log("全部完成 -> timeline18_final.mp4")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        log("异常: " + traceback.format_exc()[-1800:])
        sys.exit(1)
