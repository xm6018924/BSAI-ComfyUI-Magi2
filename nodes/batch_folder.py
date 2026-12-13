# -*- coding: utf-8 -*-
"""
BSAI_Magi2_BatchFolder — 文件夹批量续渲

一个 folder 里放多少份结构化分镜 JSON 都行：节点自己排序、逐份编译、逐份渲染，
一份的分镜块在自己的 run 内续接，跑完自动接下一份 JSON，直到文件夹清空为止。

为什么不复用 Batch 的跨份续接: Batch 的续接是按队列位置取上一块末帧(order[k-1])，
把两份不同场景的 JSON 塞进同一个 script 里，第二份的首帧会接成第一份的末帧。
这里每份 JSON 单独调一次 Batch.run()，续接的局部状态天然隔离，跨份不会串。
"""

import json
import re
import time
from pathlib import Path

import comfy.model_management as mm
import comfy.utils

from .batch import PREVIEW_RES, Magi2Batch, parse_script
from .json_to_script import Magi2JsonToScript
from .batch_snapshot import snapshot_plan

# 【兜底】目录改名/搬家时的有界扫描定位；模块缺失就退回原行为，不影响正常跑批
try:
    from .batch_paths import expected_from_ancestors, relocate_one, resolve_batch_root
except Exception as _e:  # noqa: BLE001
    print(f"[BatchFolder] 路径兜底模块不可用({_e})，按原逻辑运行")
    expected_from_ancestors = relocate_one = resolve_batch_root = None

_NUM_PAT = re.compile(r"分镜\s*0*(\d+)")
_ANY_NUM = re.compile(r"(\d+)")


def _resolve_dir(raw: str) -> Path:
    p = Path(str(raw or "").strip().strip('"').strip("'")).expanduser()
    if not p.is_absolute():
        p = (Path.cwd() / p).resolve()
    return p


def _sort_key(p: Path):
    m = _NUM_PAT.search(p.stem) or _ANY_NUM.search(p.stem)
    return (int(m.group(1)) if m else 10 ** 9, p.stem.lower())


def _prefix_for(p: Path, idx: int, rule: str) -> str:
    if rule == "按序号":
        return f"ST{idx:02d}"
    m = _NUM_PAT.search(p.stem) or _ANY_NUM.search(p.stem)
    if rule == "按文件名编号" and m:
        return f"ST{int(m.group(1)):02d}"
    if rule == "按文件名":
        stem = re.sub(r"[^\w\-]+", "_", p.stem, flags=re.U).strip("_")
        return stem[:24] or f"ST{idx:02d}"
    return f"ST{idx:02d}"


class Magi2BatchFolder:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "folder": ("STRING", {"default": "", "tooltip": "分镜 JSON 所在文件夹(绝对路径); 里面放多少份都行"}),
                "file_filter": ("STRING", {"default": "", "tooltip": "只跑文件名含该子串的稿, 留空=全部"}),
                "prefix_rule": (["按文件名编号", "按序号", "按文件名"], {"default": "按文件名编号",
                                                                  "tooltip": "块名前缀规则: 分镜11_xxx.json -> ST11"}),
                "segment_seconds": ("FLOAT", {"default": 10.0, "min": 2.0, "max": 20.0, "step": 0.5,
                                              "tooltip": "每段时长(秒), 10s=125 帧; auto_segment_seconds 开时以脚本时间码为准"}),
                "steps": ("INT", {"default": 100, "min": 1, "max": 200, "step": 1,
                                  "tooltip": "preview 采样步数, 少于 60 步画面会接近全黑"}),
                "seed": ("INT", {"default": 42, "min": 0, "max": 2 ** 31 - 1,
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
                "skip_existing": ("BOOLEAN", {"default": False,
                                              "tooltip": "整块已存在则跳过; 续接时开着会让前块被跳过而断链, 批量整片请关掉"}),
                "dry_run": ("BOOLEAN", {"default": False,
                                        "tooltip": "只列文件与分块计划, 不渲染; 先把这一轮看过再关掉开跑"}),
                "strip_at_refs": ("BOOLEAN", {"default": True,
                                              "tooltip": "去掉正文里 '@图12' 这类引用标记(模型不认识, 是噪声)"}),
                "allow_single_segment": ("BOOLEAN", {"default": False,
                                                     "tooltip": "只有一段的稿子才勾; 否则切不开会直接报错, 不会白跑一小时"}),
                "auto_segment_seconds": ("BOOLEAN", {"default": True,
                                                     "tooltip": "按每块脚本里的时间码决定该块渲几秒"}),
                "chain_segments": ("BOOLEAN", {"default": True,
                                               "tooltip": "同一份 JSON 内逐块续接(前块末帧->后块首帧); 跨份永远不接"}),
                "resume_skip_done": ("BOOLEAN", {"default": True,
                                                 "tooltip": "某份的分镜块已全部存在就整份跳过(断点续跑用); 只跳过整份, 不跳过单块以免断链"}),
                "stop_on_error": ("BOOLEAN", {"default": False,
                                              "tooltip": "某份失败就整批停; 不勾则记失败、继续跑下一份"}),
                "max_files": ("INT", {"default": 0, "min": 0, "max": 999, "step": 1,
                                      "tooltip": "只跑前 N 份, 0=全部; 用来先试一条"}),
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

    # ------------------------------------------------------------------ 主流程

    def run(self, folder, file_filter="", prefix_rule="按文件名编号",
            segment_seconds=10.0, steps=100, seed=42, wanGP_dir="", free_vram_first=True,
            preview_resolution="896x512", guidance=5.0, audio_guidance=7.0, flow_shift=7.0,
            refiner_steps=5, refiner_guidance=2.0, refiner_flow_shift=5.0,
            output_dir="", profile=4, skip_existing=False, dry_run=False,
            strip_at_refs=True, allow_single_segment=False, auto_segment_seconds=True,
            chain_segments=True, resume_skip_done=True, stop_on_error=False, max_files=0):

        root = _resolve_dir(folder)
        lines, paths, done, failed = [], [], [], []
        drift = None

        if not root.is_dir():
            # 【兜底】目录被改名/搬家（BSAI第080期 -> BSAI第081期）：先按同级+候选根有界扫描定位
            if resolve_batch_root is not None:
                exp = expected_from_ancestors(root)
                new_root, info = resolve_batch_root(root, exp, scan_mode="auto")
                if new_root is not None:
                    drift = info
                    lines.append(f"[BatchFolder] 路径漂移: {root} 已不存在，定位到 {new_root}"
                                 f"（同名命中 {info.get('hits', 0)} 份）")
                    print(lines[-1])
                    root = new_root
            if not root.is_dir():
                raise RuntimeError(f"文件夹不存在: {root}"
                                   + ("（已尝试同级/候选根扫描，未定位到）" if resolve_batch_root else ""))

        all_json = [p for p in root.glob("*.json") if p.is_file() and not p.name.startswith("_")]
        if file_filter.strip():
            kw = file_filter.strip()
            all_json = [p for p in all_json if kw in p.name]
        files = sorted(all_json, key=_sort_key)
        if max_files and max_files > 0:
            files = files[:max_files]

        if not files:
            raise RuntimeError(f"文件夹里没找到可跑的 JSON: {root}"
                               + (f"（筛选条件: {file_filter}）" if file_filter else ""))

        # 前缀查重: 两份稿撞前缀会互相覆盖块文件, 还会让续接抽错块
        plan = []
        seen = {}
        for idx, p in enumerate(files, 1):
            pre = _prefix_for(p, idx, prefix_rule)
            if pre in seen:
                raise RuntimeError(f"块名前缀冲突: {pre} ← {seen[pre]} 与 {p.name}。"
                                   f"请改名或把 prefix_rule 换成「按序号」")
            seen[pre] = p.name
            plan.append((p, pre))

        # 【兜底】开跑前全量预检：任何一份读不到就当场重新定位，定位不到立刻中止，
        # 绝不像这次一样跑到第 4 份才发现目录被改名，白烧了前 3 份 6 小时。
        if resolve_batch_root is not None and plan and any(not q.is_file() for q, _ in plan):
            new_root, info = resolve_batch_root(root, {q.name for q, _ in plan}, scan_mode="auto")
            if new_root is not None:
                root, drift = new_root, info
                all_json = [q for q in root.glob("*.json") if q.is_file() and not q.name.startswith("_")]
                if file_filter.strip():
                    kw = file_filter.strip()
                    all_json = [q for q in all_json if kw in q.name]
                files = sorted(all_json, key=_sort_key)
                if max_files and max_files > 0:
                    files = files[:max_files]
                plan, seen2 = [], {}
                for idx2, q in enumerate(files, 1):
                    pre2 = _prefix_for(q, idx2, prefix_rule)
                    if pre2 in seen2:
                        raise RuntimeError(f"块名前缀冲突: {pre2} <- {seen2[pre2]} 与 {q.name}")
                    seen2[pre2] = q.name
                    plan.append((q, pre2))
                lines.append(f"[BatchFolder] 预检发现文件不全，已重新定位到 {root}")
                print(lines[-1])
            still = [q.name for q, _ in plan if not q.is_file()]
            if still:
                raise RuntimeError("以下 JSON 读不到，整批中止（避免跑一半才发现）: " + ", ".join(still))

        lines.append(f"[BatchFolder] 文件夹: {root}")
        lines.append(f"[BatchFolder] 命中 {len(plan)} 份 JSON"
                     + (f" (筛选: {file_filter})" if file_filter.strip() else "")
                     + ("  [dry_run]" if dry_run else ""))
        for p, pre in plan:
            lines.append(f"    - {p.name}  ->  块名前缀 {pre}")

        # 【快照】开跑前把整批 JSON 一次性拷到本地缓存，之后全程只读缓存。
        # 源目录中途改名/搬家/同步中断都不影响本批（上次跑到第 7 份才发现文件没了）。
        cache_root = Path(__file__).resolve().parents[3] / "user" / "bsai_magi2_json_cache"
        cdir, cached_plan, manifest, bad = snapshot_plan(plan, root, cache_root)
        if bad:
            raise RuntimeError("JSON 快照失败（源文件读不到，整批中止，一块都不烧）: " + "; ".join(bad))
        plan = cached_plan
        lines.append(f"[BatchFolder] JSON 快照: {cdir}（{len(plan)} 份，{sum(m['size'] for m in manifest) / 1024:.1f} KB，全程只读缓存）")
        print("\n".join(lines))

        t_all = time.time()
        pbar = comfy.utils.ProgressBar(len(plan))
        writer = Magi2JsonToScript()
        runner = Magi2Batch()
        if str(output_dir).strip():
            out_root = _resolve_dir(output_dir)
        else:
            out_root = Path(__file__).resolve().parents[3] / "output" / "magi2"
        lines.append(f"[BatchFolder] 输出目录: {out_root}")

        for i, (p, pre) in enumerate(plan, 1):
            mm.throw_exception_if_processing_interrupted()
            # 【兜底】边跑边改名/移动：这一份失效就按同名+内容再定位，找不到才记失败继续下一份
            if not p.is_file() and relocate_one is not None:
                np, rinfo = relocate_one(p)
                if np is not None:
                    lines.append(f"    [drift] {p.name} 已移位 -> {np}")
                    print(lines[-1])
                    p = np
            head = f"==== [{i}/{len(plan)}] {p.name}  ({pre}) ===="
            print(head)
            lines.append("\n" + head)
            t0 = time.time()
            try:
                script, rep = writer.run(json_text="", json_path=str(p), name_prefix=pre)
                lines.append(rep)
                if not (script or "").strip():
                    raise RuntimeError("编译出来是空稿, 检查 JSON 是否有效")

                # 断点续跑: 整份的分镜块都已存在就跳过(只跳整份, 不跳单块, 免得续接断链)
                names = [n for n, _ in parse_script(script, strip_at_refs=strip_at_refs)]
                hits = [(out_root / f"batch_{n}_00001_.mp4").exists() for n in names]
                if resume_skip_done and names and all(hits):
                    lines.append(f"    [skip] 已全部渲完 ({len(names)} 块): {', '.join(names)}")
                    print(f"[BatchFolder] 跳过(已存在): {p.name}")
                    done.append(p.name + "(已存在)")
                    continue
                if skip_existing and any(hits) and not all(hits):
                    msg = (f"    [warn] skip_existing=True 且本份只渲了一部分({sum(hits)}/{len(hits)} 块): "
                           f"前块会被跳过 -> 后块接不到首帧。整份重渲请关掉 skip_existing。")
                    lines.append(msg)
                    print(f"[BatchFolder] {msg.strip()}")

                vp, rep2 = runner.run(
                    script="", segment_seconds=segment_seconds, steps=steps, seed=seed,
                    wanGP_dir=wanGP_dir, free_vram_first=free_vram_first,
                    preview_resolution=preview_resolution, guidance=guidance,
                    audio_guidance=audio_guidance, flow_shift=flow_shift,
                    refiner_steps=refiner_steps, refiner_guidance=refiner_guidance,
                    refiner_flow_shift=refiner_flow_shift, output_dir=output_dir,
                    profile=profile, skip_existing=skip_existing, only_segments="",
                    dry_run=dry_run, strip_at_refs=strip_at_refs,
                    allow_single_segment=allow_single_segment,
                    auto_segment_seconds=auto_segment_seconds, ref_video="",
                    chain_segments=chain_segments, script_in=script)
                lines.append(rep2)
                if vp:
                    paths.extend([x for x in vp.splitlines() if x.strip()])
                done.append(p.name)
                lines.append(f"    [ok] {p.name} 用时 {(time.time() - t0) / 60:.1f} 分钟")
            except Exception as e:
                failed.append(f"{p.name}: {e}")
                lines.append(f"    [fail] {p.name}: {e}")
                print(f"[BatchFolder] {p.name} 失败: {e}")
                if stop_on_error:
                    raise
            finally:
                pbar.update(1)
                try:
                    import torch
                    torch.cuda.empty_cache()
                except Exception:
                    pass

        dur = (time.time() - t_all) / 60
        lines.append("\n==== BatchFolder 汇总 ====")
        lines.append(f"文件夹: {root}")
        lines.append(f"JSON 快照: {cdir}（全程只读缓存，源目录此后变动不影响本批）")
        if drift:
            lines.append(f"路径漂移: {drift.get('requested')} -> {drift.get('resolved')}")
        lines.append(f"完成 {len(done)}/{len(plan)}: " + (", ".join(done) or "-"))
        lines.append(f"失败 {len(failed)}: " + ("; ".join(failed) or "-"))
        lines.append(f"总用时 {dur:.0f} 分钟" + ("（dry_run 不计渲染时间）" if dry_run else ""))
        report = "\n".join(lines)
        print(report)

        try:
            out_root.mkdir(parents=True, exist_ok=True)
            (out_root / "_batch_folder_report.txt").write_text(
                f"[{time.strftime('%Y-%m-%d %H:%M:%S')}]\n" + report, encoding="utf-8")
            lines.append(f"（报告另存: {out_root / '_batch_folder_report.txt'}）")
        except Exception as e:
            print(f"[BatchFolder] 报告落盘失败: {e}")

        return ("\n".join(paths), report)
