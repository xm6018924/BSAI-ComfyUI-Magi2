# BSAI-ComfyUI-Magi2

**把 Mantis / MAGI-2 的两段式视频生成（preview → 1080p refiner，带音轨）接进 ComfyUI 工作流。**

在 24 GB 显存的单卡上，一条 10 秒 1080p 带音轨的片子约 1 小时 33 分。

![输出样帧](assets/preview_1080p_frame.jpg)

---

## 前置：需要先装 WanGP

这个插件**不是**一个独立运行的模型包，它依赖已有的 WanGP 环境。

原因是硬约束：ComfyUI 跑 Python 3.13 + torch 2.11，WanGP 跑 3.11 + torch 2.10，
而 triton-windows、flash-attn、mmgp 三个包都锁死了 torch 版本。两个环境无法在同一个
进程里共存，`import` WanGP 的模型会直接崩。

所以插件只做调度：写配置 → 起 WanGP 子进程 → 盯日志 → 把 mp4 收回来。
模型始终在 WanGP 自己的 venv 里跑。

准备工作：

1. 装好 WanGP（含 `.venv`），并确认 `wgp.py` 可运行
2. 打 MoE kernel 补丁：`shared/kernels/expert_dense_triton.py` 里
   `small_smem = major == 12` 改成 `major == 12 or major < 9`。
   不打这个补丁，Ada / Ampere 会在专家流式阶段崩 `out of shared memory`。
3. 下好权重到 `WanGP/ckpts`：
   - `magi2_preview_nvfp4.safetensors`（66.9 GB）
   - `magi2_refiner_int8_convrot.safetensors`（7.91 GB）
   - `Qwen3.5-27B/`（25 GB）
   - `stable-audio-open-1.0/`（4.5 GB）
   - `Wan2.2_VAE.safetensors`（fp16 版 1.31 GB 即可）

## 安装

```powershell
cd ComfyUI\custom_nodes
git clone https://github.com/xm6018924/BSAI-ComfyUI-Magi2.git
```

重启 ComfyUI，节点菜单里搜 `BSAI Magi2`。

装好后先拖一个 **BSAI Magi2 Check** 出来跑一次，它会检查 WanGP 路径、补丁状态、
权重是否齐全、GPU 信息。全绿再往下。

## 四个节点

| 节点 | 作用 | 实测耗时 |
|---|---|---|
| **BSAI Magi2 Check** | 环境自检，不生成 | 秒级 |
| **BSAI Magi2 Preview** | 896×512 / 12.5 fps 预览 | 1h17m（100 步） |
| **BSAI Magi2 Refiner** | 把预览精修到 1904×1088 / 25 fps | 15m31s（5 步） |
| **BSAI Magi2 Batch** | 多段提示词一次跑完 | 约 1h45m × 段数 |

### Batch：一次运行连渲全部段

把整份分镜脚本粘进 `script`，节点自动按段切分、逐段 preview → refiner、落盘到
`ComfyUI/output/magi2/batch_<段名>_00001_.mp4`。不用一段一段点了。

段落按下列任意一种写法分隔（按优先级依次尝试，命中哪种用哪种）：

```
### A1_race_00_10          ← 井号 + 段名
[分镜1]：高层公寓-晨间捣蛋   ← 方括号 + 分镜/镜头/SEG/SHOT/字母数字编号
分镜1：高层公寓-晨间捣蛋      ← 中文编号 + 冒号
-------------------------  ← 单独一行的 --- / === / *** / ___
```

`[分镜1]：标题` 这种写法会把标题并入该段正文，段名自动变成 `分镜01`
（数字补零，保证文件按顺序排）。正文里的 `@图54` 这类引用默认会被剥掉——
模型没有图片输入通道，留着只是噪声。

| 参数 | 默认 | 说明 |
|---|---|---|
| `auto_segment_seconds` | true | 按每段脚本里的 `0-3秒`、`3-6秒` 时间码自动决定该段渲几秒。脚本写 15 秒就渲 15 秒（189 帧），关掉则统一用 `segment_seconds` |
| `segment_seconds` | 10 | 固定时长模式用；也是 auto 模式找不到时间码时的回退值 |
| `steps` | 100 | 低于 60 步画面接近全黑 |
| `skip_existing` | true | 目标文件已存在就跳过 —— 中途挂了直接再点一次运行即可续跑 |
| `only_segments` | 空 | 只跑部分段，如 `1-3` 或 `A1,A2` |
| `dry_run` | false | 只解析分段、打印清单，不渲染。先开这个确认切段对不对 |
| `strip_at_refs` | true | 去掉正文里的 `@图12` 引用标记 |
| `allow_single_segment` | false | 确实只有一段时才勾。不勾且切不出多段会直接报错，不会白跑一小时 |

帧数按 `秒 × 12.5` 换算后对齐到 `4n+1`（模型要求），上限 249 帧 ≈ 19.9 秒。
125 帧（10 秒）是模型的训练长度，别的帧数（比如 15 秒的 189 帧）没验证过，
结构可能不稳——批量跑之前建议先用 `only_segments=1` 试一段。

跑起来后进度打在 ComfyUI 控制台；6 段大约 9 小时，中途关掉 ComfyUI 已完成的段不会丢。

> **手改工作流 JSON 的坑**：前端会在 `seed` 后面自动挂一个 `control_after_generate`
> 下拉（`fixed` / `random` / `increment` / `decrement`），它同样占 `widgets_values` 的一位。
> 漏写这一位，`wanGP_dir` 之后的所有参数会整体错一位，报
> `preview_resolution: 5 not in [...]` 和 `refiner_flow_shift 无法转 float: ''`。

### Preview 参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `prompt` | 示例 | 画面 + 声音一起描述，模型是音视频联合生成 |
| `resolution` | 896x512 | 还有 1280x720、1920x1088 可选 |
| `steps` | 100 | 4 步够试构图，出片直接上 100 |
| `seed` | 42 | |
| `wanGP_dir` | 空 | 留空自动探测，找不到时手填 WanGP 根目录 |
| `free_vram_first` | true | 启动前卸掉 ComfyUI 常驻模型，让出显存 |
| `guidance` | 5.0 | |
| `audio_guidance` | 7.0 | 音频引导强度 |
| `flow_shift` | 7.0 | |

### Refiner 参数

输入既可以**连线**（接 Preview 的 `video_path`），也可以**手填路径**，连线优先。

| 参数 | 默认 | 说明 |
|---|---|---|
| `steps` | 5 | 官方值，别乱改 |
| `guidance` | 2.0 | 官方值 |
| `flow_shift` | 5.0 | 官方值 |

## 现成工作流

`workflows/` 下有三个，直接拖进 ComfyUI：

- **BSAI_Magi2_一键连渲多段.json** — 已填好 6 段提示词，点一次运行从第一段跑到最后一段。
- **BSAI_Magi2_快速验证_12步.json** — 4/12 步链路验证。第一次装完先跑这个。
- **BSAI_Magi2_两段式_1080p.json** — 单段完整两段式，Check → Preview → Refiner → SaveVideo。

## 时间花在哪

23 分钟的固定开销（装载 7 分 + 文本编码 6 分 + 音频 VAE 16 分）与步数无关。
所以 4 步要 24m47s，100 步要 1h17m21s —— **试构图用 4 步，真要出片直接上 100 步，
别在中间步数上纠结。**

## 已知限制

- 进度条不会动。模型在子进程里跑，进度只打在 ComfyUI 控制台日志里，画布上的
  执行进度是空的。这是子进程方案绕不过去的代价。
- 跑 refiner 前要清场。别的进程占着 14 GB 显存时，refiner 会顶满 24 GB、
  单步从 113 秒劣化到 145 秒。`free_vram_first` 只能卸 ComfyUI 自己的模型。
- 输出是 1904×1088，不是 1920×1088。右侧对齐裁掉 16 px，上游行为。
- 音轨经重编码有损失：mean −29.7 dB / max −8.9 dB，preview 原始是 −24.4 / −0.2。
  要发布成品得再过一遍响度归一化。
- 只测过单卡 24 GB（RTX 4090）。更大显存更快，更小的卡跑不动。

## 实测环境

| 项 | 值 |
|---|---|
| GPU | RTX 4090 24 GB (sm_89) |
| CPU / RAM | i9-14900K / 127.8 GB |
| OS | Windows 11 |
| ComfyUI | 0.46.0（Python 3.13.12） |
| WanGP | v20.30（Python 3.11.9 / torch 2.10.0+cu130 / mmgp 4.7.0） |

## License

Apache-2.0。WanGP 与 Mantis / MAGI-2 权重遵循其各自许可。
