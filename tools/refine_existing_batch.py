# -*- coding: utf-8 -*-
"""
Magi-2 批量后续精修 / 放大驱动（纯 Refiner，不重跑 Preview）。

定位：上游主线（H3 Ref2VA 等）已经出片，本脚本把上游目录里的成片逐个喂给
Magi2 Refiner 做 bf16 精修，再 lanczos 强制缩放到 1920×1088，一次装载模型批量排队。

与 Batch / BatchFolder 的区别：那两个节点是 Preview(100 步) -> Refiner 全流程；
本脚本只补 Refiner 这一刀，适合"已有 preview/成片，只想高清精修放大"的场景。

断点续跑：成品已存在则自动跳过；中断后再跑一次即可接着补未完成的段。

用法（在 v36 后端 Python 环境下）:
    python tools/refine_existing_batch.py --input-dir "<上游成片目录>"
    python tools/refine_existing_batch.py --input-dir D:\\...\\src --output-dir D:\\...\\refined \
        --prompts prompts_refine.txt --weight bf16 --dry-run

prompts_refine.txt 可选，按文件名片段给短精修稿，段头写法:
    ### ST01
    短自然语言整段精修稿，不带时间码/分段动作/计数句。
    ### ST02
    ...
没有匹配到的文件用脚本内 DEFAULT_CAPTION 通用短稿。
"""
import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from nodes.bridge import (  # noqa: E402
    build_refiner_config,
    default_output_dir,
    find_wangp,
    run_queue,
)

# 通用精修短稿：refiner 只认短自然语言整段，长稿/时间码会引发叠影
DEFAULT_CAPTION = (
    "Cinematic realistic final shot, cool-blue industrial lighting with festive warm "
    "accents, sharp facial and fabric detail, clean metallic surfaces, natural shallow "
    "depth of field, stable framing, no duplicated limbs, no ghosting."
)

# 排除掉这些后缀，避免把上一轮的精修成品/临时帧再精修一遍
EXCLUDE_MARKS = ("_refined", "_1920x1088", "_dg", "_chain", "_ref_", "_scale")


def find_ffmpeg(wangp: Path):
    cands = []
    if wangp:
        cands.append(str(wangp / "ffmpeg_bins" / "ffmpeg.exe"))
        cands.append(str(wangp / "ffmpeg_bins" / "ffmpeg"))
    env = __import__("os").environ.get("FFMPEG_BIN") or ""
    if env:
        cands.append(env)
    cands.append("ffmpeg")
    for c in cands:
        if c == "ffmpeg" or Path(c).is_file():
            return c
    return None


def load_prompt_map(prompts_path: Path):
    """解析可选短稿映射 txt: `### 文件名片段` 段头 -> 段内短稿。"""
    mapping = []
    if not prompts_path or not prompts_path.is_file():
        return mapping
    text = prompts_path.read_text(encoding="utf-8", errors="replace")
    for part in re.split(r"(?m)^###\s*", text):
        if not part.strip():
            continue
        key, _, body = part.partition("\n")
        key = key.strip()
        body = body.strip()
        if key and body:
            mapping.append((key, body))
    return mapping


def caption_for(stem: str, mapping):
    for key, body in mapping:
        if key and key in stem:
            return body
    return DEFAULT_CAPTION


def looks_already_refined(name: str):
    low = name.lower()
    return any(m in low for m in EXCLUDE_MARKS)


def main():
    ap = argparse.ArgumentParser(description="Magi2 批量后续精修/放大（纯 Refiner）")
    ap.add_argument("--input-dir", default="", help="上游成片目录(留空=WanGP/outputs)")
    ap.add_argument("--output-dir", default="", help="精修成品目录(留空=ComfyUI/output/magi2/refined)")
    ap.add_argument("--prompts", default="", help="可选短稿映射 txt")
    ap.add_argument("--weight", choices=["bf16", "int8", "auto"], default="bf16",
                    help="精修权重档位: bf16=细节最佳, int8=省内存, auto=跟随全局")
    ap.add_argument("--steps", type=int, default=5, help="Refiner 采样步数")
    ap.add_argument("--guidance", type=float, default=2.0)
    ap.add_argument("--flow-shift", type=float, default=5.0, dest="flow_shift")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--profile", type=int, default=4)
    ap.add_argument("--force", action="store_true", help="忽略已存在成品, 强制重精修")
    ap.add_argument("--include-already", action="store_true",
                    help="强制纳入文件名含 _1920x1088 等成品后缀的源片(备份目录待精修片)")
    ap.add_argument("--dry-run", action="store_true", help="只列计划, 不渲染")
    args = ap.parse_args()

    wangp = find_wangp(None)
    print(f"[refine-batch] WanGP: {wangp}")

    in_dir = Path(args.input_dir).expanduser() if args.input_dir.strip() else default_output_dir(wangp)
    if not in_dir.is_dir():
        raise SystemExit(f"上游目录不存在: {in_dir}")

    out_dir = (Path(args.output_dir).expanduser() if args.output_dir.strip()
               else ROOT.parent.parent / "output" / "magi2" / "refined")
    out_dir.mkdir(parents=True, exist_ok=True)

    prompt_map = load_prompt_map(Path(args.prompts).expanduser()) if args.prompts.strip() else []

    def _excluded(name: str) -> bool:
        return (not args.include_already) and looks_already_refined(name)

    srcs = sorted(p for p in in_dir.glob("*.mp4")
                  if not p.name.startswith("_") and not _excluded(p.name))
    if not srcs:
        print("[refine-batch] 上游目录没有待精修的 mp4")
        return

    jobs, skipped = [], []
    for p in srcs:
        dst = out_dir / f"{p.stem}_refined_1920x1088.mp4"
        if dst.exists() and not args.force:
            skipped.append(p.name)
            continue
        jobs.append((p, dst, caption_for(p.stem, prompt_map)))

    print(f"[refine-batch] 上游: {in_dir}")
    print(f"[refine-batch] 成品: {out_dir}")
    print(f"[refine-batch] 待精修 {len(jobs)} 段, 跳过已存在 {len(skipped)} 段")
    for p, dst, cap in jobs:
        print(f"    - {p.name}  ->  {dst.name}")
    if skipped:
        print("    跳过: " + ", ".join(skipped))

    if args.dry_run:
        print("[refine-batch] dry-run, 未渲染")
        return

    cfgs, names = [], []
    for p, dst, cap in jobs:
        cfgs.append(build_refiner_config(
            preview_video=str(p), prompt=cap, steps=args.steps, seed=args.seed,
            guidance=args.guidance, flow_shift=args.flow_shift, weight=args.weight))
        names.append((p, dst))

    t0 = time.time()
    ok, outs, log = run_queue(
        wangp, cfgs, out_dir, profile=args.profile,
        log_cb=lambda s: print(s[-120:], flush=True) if "it/s" not in s else None)

    ffmpeg = find_ffmpeg(wangp)
    done, failed = [], []
    # run_queue 按完成顺序返回, 失败段可能缺项; 这里按长度对齐, 缺项记失败
    for (p, dst), out in zip(names, outs):
        out = Path(out)
        if not out.exists():
            failed.append(p.name)
            continue
        # 末步 lanczos 强制到字面 1920×1088, 音频直通不重编码
        if ffmpeg:
            cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(out),
                   "-vf", "scale=1920:1088:flags=lanczos",
                   "-c:v", "libx264", "-crf", "10", "-preset", "slow",
                   "-c:a", "copy", str(dst)]
            r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=1800)
            if r.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
                print(f"[refine-batch] 缩放失败(保留原片): {p.name} {(r.stderr or '')[-300:]}")
                dst = out
            else:
                out.unlink(missing_ok=True)
        else:
            dst = out
        done.append(dst.name)
        print(f"[refine-batch] OK -> {dst.name} ({dst.stat().st_size/2**20:.1f} MB)")

    if len(outs) < len(names):
        ok_names = {Path(o).name for o in outs}
        for p, _ in names:
            if p.name not in ok_names:
                failed.append(p.name)

    print("\n==== 汇总 ====")
    print(f"完成 {len(done)}: " + (", ".join(done) or "-"))
    print(f"失败 {len(failed)}: " + ("; ".join(failed) or "-"))
    print(f"用时 {(time.time()-t0)/60:.1f} 分钟")
    if log:
        print(log[-1200:])


if __name__ == "__main__":
    main()
