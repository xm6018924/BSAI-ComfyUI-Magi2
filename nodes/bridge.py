# -*- coding: utf-8 -*-
"""
WanGP 子进程桥接层
==================

ComfyUI 的 Python(3.13 / torch 2.11) 与 WanGP 的 venv(3.11 / torch 2.10) 不兼容,
triton-windows / flash-attn / mmgp 都锁死了 torch 版本, 不能在 ComfyUI 进程内 import。

所以这里把 WanGP 当成一个"渲染后端": 节点写一个 process JSON, 起子进程跑
`wgp.py --process`, 通过日志文件和输出目录通信, 结束后把 mp4 交回节点。

这样做的代价是慢一点、拿不到逐帧进度条; 好处是完全复用已经验证过的那条链路。
"""

import json
import os
import subprocess
import threading
import time
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _apply_weight_override(cfg, weight):
    """把节点上选的精修权重档位写成本次任务的局部 overrides, 不动全局 wgp_config。

    weight: ``auto`` 跟随全局配置; ``bf16`` 16-bit 精修(细节最佳); ``int8`` 量化精修(省内存)。
    仅 transformer 权重档位被覆盖, 文本编码器仍走全局设置。
    """
    if not weight or weight == "auto":
        return
    if weight not in ("bf16", "int8"):
        print(f"[Magi2] 忽略未知权重档位 {weight!r}, 跟随全局配置")
        return
    cfg["overrides"] = f"transformer_quantization='{weight}'"

# WanGP 安装位置候选：显式参数 / 环境变量 WANGP_HOME / 相对插件根的整合包内 WanGP。
# 不内置任何本机盘符；找不到时由节点手填或设置 WANGP_HOME。
def _relative_wangp_candidates() -> list[str]:
    here = Path(__file__).resolve()
    plugin = here.parent.parent          # custom_nodes/<插件>/
    comfy = plugin.parent.parent         # ComfyUI/
    integra = comfy.parent               # 整合包根
    return [str(integra / "WanGP"), str(comfy / "WanGP")]


def find_wangp(explicit: str = "") -> Path:
    """定位 WanGP 根目录(含 wgp.py 的那一层)。"""
    tried = []

    candidates = []
    if explicit and str(explicit).strip():
        candidates.append(explicit)
    env = os.environ.get("WANGP_HOME", "")
    if env:
        candidates.append(env)
    here = Path(__file__).resolve()
    # 本插件若被放在 WanGP\plugins 下, 往上找
    for up in (here.parent, here.parent.parent, here.parent.parent.parent):
        candidates.append(str(up / "WanGP"))
    candidates.extend(_relative_wangp_candidates())

    for c in candidates:
        if not c:
            continue
        p = Path(c)
        tried.append(str(p))
        if (p / "wgp.py").is_file():
            return p

    raise RuntimeError(
        "找不到 WanGP(需要含 wgp.py 的目录)。\n"
        "已在以下位置查找:\n  " + "\n  ".join(dict.fromkeys(tried)) + "\n"
        "请在节点里填写 wanGP_dir, 或设置环境变量 WANGP_HOME。"
    )


def wangp_python(wangp: Path) -> Path:
    py = wangp / ".venv" / "Scripts" / "python.exe"
    if not py.is_file():
        raise RuntimeError(f"WanGP 的 venv 不完整, 找不到: {py}\n请先按文档建好 .venv。")
    return py


def default_output_dir(wangp: Path) -> Path:
    # 与 CLI 脚本保持一致: 默认放 WanGP\outputs
    return wangp / "outputs"


def _snapshot_mp4(folder: Path):
    if not folder.is_dir():
        return set()
    return {p.name for p in folder.glob("*.mp4")}


def _newest_new_mp4(folder: Path, before: set):
    if not folder.is_dir():
        return None
    fresh = [p for p in folder.glob("*.mp4") if p.name not in before]
    if not fresh:
        return None
    return max(fresh, key=lambda p: p.stat().st_mtime)


def build_preview_config(prompt, resolution="896x512", steps=100, seed=42,
                         video_length=125, guidance=5.0, audio_guidance=7.0,
                         flow_shift=7.0, video_decoder="wan", image_start=None,
                         weight="auto"):
    cfg = {
        "model_type": "magi2",
        "prompt": prompt,
        # 默认的 'PG' 会把 prompt 里每个换行当成一个独立任务；'FG' 表示
        # 整段换行文本属于同一个 prompt，否则多行提示词会被拆成 N 个任务后报错
        "multi_prompts_gen_type": "FG",
        "resolution": resolution,
        "video_length": int(video_length),
        "num_inference_steps": int(steps),
        "guidance_scale": float(guidance),
        "audio_guidance_scale": float(audio_guidance),
        "flow_shift": float(flow_shift),
        "seed": int(seed),
    }
    if str(video_decoder).lower() == "turbo":
        # SandAI 蒸馏解码器: 1080p 解码约快 2 倍, 代价是平滑区域有淡淡 crosshatch。
        # 编码(start image / refiner 控制视频)仍然走 Wan2.2 VAE, 不受此影响。
        cfg["video_decoder"] = "turbo"
    if image_start:
        # magi2 preview 的 image_prompt_types_allowed 是 "TS":
        # 只有文本和起始图两条通道, 没有视频条件, 所以"参考视频"只能落成一张起始帧。
        p = Path(str(image_start)).expanduser()
        if p.is_file():
            cfg["image_start"] = str(p.resolve())
            cfg["image_prompt_type"] = "S"
    _apply_weight_override(cfg, weight)
    return cfg


def build_refiner_config(preview_video: str, prompt, resolution="1920x1088",
                         steps=5, seed=42, guidance=2.0, flow_shift=5.0,
                         video_decoder="wan", weight="auto"):
    cfg = {
        "model_type": "magi2_refiner",
        "prompt": prompt,
        "multi_prompts_gen_type": "FG",
        "resolution": resolution,
        "video_length": 249,
        "num_inference_steps": int(steps),
        "guidance_scale": float(guidance),
        "flow_shift": float(flow_shift),
        "sample_solver": "unipc",
        "seed": int(seed),
        "video_guide": str(Path(preview_video).resolve()),
        "video_prompt_type": "V",
        "audio_prompt_type": "K",
    }
    if str(video_decoder).lower() == "turbo":
        cfg["video_decoder"] = "turbo"
    _apply_weight_override(cfg, weight)
    return cfg


def run_job(wangp: Path, config: dict, output_dir: Path = None,
            profile: int = 4, log_cb=None, interrupt_cb=None,
            poll_seconds: float = 1.0):
    """
    跑一次 WanGP --process。

    返回 (ok, video_path_or_None, log_text)
    """
    wangp = Path(wangp)
    py = wangp_python(wangp)
    outdir = Path(output_dir) if output_dir else default_output_dir(wangp)
    if not outdir.is_absolute():
        # wgp.py 会把相对 output-dir 解析到 WanGP 根下, 落点偏出 outputs;
        # 统一按 WanGP\outputs 拼, 出片检测才找得到
        outdir = default_output_dir(wangp) / outdir
    outdir.mkdir(parents=True, exist_ok=True)

    cfg_path = wangp / "comfy_magi2_generated.json"
    try:
        # 把 NVMe 迁移目录 / ComfyUI models 等候选路径补进 wgp 的 checkpoints_paths
        from .model_paths import ensure_checkpoints_paths
        ensure_checkpoints_paths(wangp)
    except Exception as e:
        print(f"[Magi2] 补齐权重路径失败(忽略): {e}")
    cfg_path.write_text(json.dumps(config, ensure_ascii=False, indent=4), encoding="utf-8")

    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = outdir / f"comfy_magi2_{stamp}.log"

    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["HF_ENDPOINT"] = env.get("HF_ENDPOINT", "https://hf-mirror.com")
    env["HF_HUB_DISABLE_XET"] = "1"
    env["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
    env.setdefault("TRITON_CACHE_DIR", str(wangp / "triton_cache"))

    cmd = [str(py), "wgp.py", "--process", str(cfg_path),
           "--profile", str(profile), "--verbose", "2",
           "--output-dir", str(outdir)]

    before = _snapshot_mp4(outdir)

    proc = subprocess.Popen(
        cmd, cwd=str(wangp),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        env=env, creationflags=CREATE_NO_WINDOW,
    )

    lines = []
    interrupted = False
    offset = 0
    log_path.touch(exist_ok=True)

    def _pump():
        # 读线程负责把子进程输出落到日志文件; 主线程只 tail 文件, 不会被管道阻塞
        try:
            with open(log_path, "ab") as f:
                while True:
                    chunk = proc.stdout.read1(65536)
                    if not chunk:
                        break
                    f.write(chunk)
                    f.flush()
        except Exception:
            pass

    reader = threading.Thread(target=_pump, daemon=True)
    reader.start()

    try:
        while True:
            if log_path.is_file():
                with open(log_path, "rb") as f:
                    f.seek(offset)
                    fresh = f.read()
                    offset = f.tell()
                if fresh:
                    text = fresh.decode("utf-8", errors="replace")
                    for ln in text.splitlines():
                        if ln.strip():
                            lines.append(ln.rstrip())
                            if log_cb:
                                log_cb(ln.rstrip())

            if interrupt_cb and interrupt_cb():
                interrupted = True
                proc.terminate()
                break

            if proc.poll() is not None:
                break

            time.sleep(poll_seconds)
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass

    code = proc.wait()
    log_text = "\n".join(lines[-400:])

    if interrupted:
        return False, None, log_text + "\n[已中断]"

    if code != 0:
        return False, None, log_text + f"\n[子进程退出码 {code}]"

    video = _newest_new_mp4(outdir, before)
    if video is None:
        return False, None, log_text + "\n[未找到新生成的 mp4]"

    return True, video, log_text


def run_queue(wangp: Path, configs: list, output_dir: Path = None,
              profile: int = 4, log_cb=None, interrupt_cb=None,
              poll_seconds: float = 2.0):
    """把 N 个 config 打包成 list 一次提交, 模型只在开头装载一次。

    wgp.py 的 _parse_settings_json 接受 list 并转成多任务队列, 同一模型的排队任务
    会复用已装载的权重(卸载时只 unload_all 一次, 留给下一个同模型任务)。
    refiner 是另一个模型, 所以要和 preview 分两批。

    返回 (ok, [video_path, ...], log_text); 输出按任务完成顺序排列, 数量可能少于
    configs(某段失败时), 由调用方按长度对齐。
    """
    wangp = Path(wangp)
    py = wangp_python(wangp)
    outdir = Path(output_dir) if output_dir else default_output_dir(wangp)
    if not outdir.is_absolute():
        # wgp.py 会把相对 output-dir 解析到 WanGP 根下, 落点偏出 outputs;
        # 统一按 WanGP\outputs 拼, 出片检测才找得到
        outdir = default_output_dir(wangp) / outdir
    outdir.mkdir(parents=True, exist_ok=True)

    cfg_path = wangp / "comfy_magi2_queue.json"
    try:
        from .model_paths import ensure_checkpoints_paths
        ensure_checkpoints_paths(wangp)
    except Exception as e:
        print(f"[Magi2] 补齐权重路径失败(忽略): {e}")
    cfg_path.write_text(json.dumps(configs, ensure_ascii=False, indent=2), encoding="utf-8")

    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_path = outdir / f"comfy_magi2_{stamp}.log"

    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["HF_ENDPOINT"] = env.get("HF_ENDPOINT", "https://hf-mirror.com")
    env["HF_HUB_DISABLE_XET"] = "1"
    env["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
    env.setdefault("TRITON_CACHE_DIR", str(wangp / "triton_cache"))

    cmd = [str(py), "wgp.py", "--process", str(cfg_path),
           "--profile", str(profile), "--verbose", "2",
           "--output-dir", str(outdir)]

    before = _snapshot_mp4(outdir)

    proc = subprocess.Popen(
        cmd, cwd=str(wangp),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        env=env, creationflags=CREATE_NO_WINDOW,
    )

    lines = []
    interrupted = False
    offset = 0
    log_path.touch(exist_ok=True)

    def _pump():
        try:
            with open(log_path, "ab") as f:
                while True:
                    chunk = proc.stdout.read1(65536)
                    if not chunk:
                        break
                    f.write(chunk)
                    f.flush()
        except Exception:
            pass

    reader = threading.Thread(target=_pump, daemon=True)
    reader.start()

    try:
        while True:
            if log_path.is_file():
                with open(log_path, "rb") as f:
                    f.seek(offset)
                    fresh = f.read()
                    offset = f.tell()
                if fresh:
                    text = fresh.decode("utf-8", errors="replace")
                    for ln in text.splitlines():
                        if ln.strip():
                            lines.append(ln.rstrip())
                            if log_cb:
                                log_cb(ln.rstrip())

            if interrupt_cb and interrupt_cb():
                interrupted = True
                proc.terminate()
                break

            if proc.poll() is not None:
                break

            time.sleep(poll_seconds)
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass

    code = proc.wait()
    log_text = "\n".join(lines[-600:])

    fresh_videos = [p for p in outdir.glob("*.mp4") if p.name not in before]
    fresh_videos.sort(key=lambda p: p.stat().st_mtime)

    if interrupted:
        return False, fresh_videos, log_text + "\n[已中断]"
    if code != 0 and not fresh_videos:
        return False, fresh_videos, log_text + f"\n[子进程退出码 {code}]"
    if not fresh_videos:
        return False, fresh_videos, log_text + "\n[未找到新生成的 mp4]"

    return True, fresh_videos, log_text
