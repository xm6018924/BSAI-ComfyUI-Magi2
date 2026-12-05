# WanGP 本地补丁说明（不在版本控制内，升级会覆盖）

WanGP 目录 `C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP` 不是 git 仓库，下面这处补丁是手改的，
WanGP 升级（换 version 20.41 以上）后必须重新打上，否则叠影的调参手段全部失效。

## 改动位置

`WanGP\models\magi2\magi2_model.py` → `Magi2Refiner._refine()`，`md = self.model_def` 之后：

1. `[BSAI patch] refiner 起始噪声档位`：允许用环境变量 `MAGI2_REFINER_NOISE`（0-999 的 sigma 索引）
   覆盖 `md["refiner_noise"]`（默认 220 → σ0.8389）。
2. `[BSAI patch] noise 文件开关`：读 `C:\BSAI\_upgrade_tmp\magi2_refiner_noise.txt`，
   内容是纯数字时优先生效 —— 这样不用重启 ComfyUI 就能改档位（批次在 ComfyUI 进程里跑，
   改环境变量对已启动的进程无效）。
3. `[BSAI patch] 时序插值方式`：读 `C:\BSAI\_upgrade_tmp\magi2_refiner_tup.txt`，
   内容 `trilinear`（默认）或 `nearest`，决定 `F.interpolate` 在时间轴上的模式。

## 为什么

refiner 把 preview 的 32 个 latent 帧在时间轴插值成 63 帧（输出 25fps）。
`trilinear` 会把相邻两帧按比例混合，运动部位在成片里留下一圈半透明重边（叠影）；
把起始噪声从 220 档抬到 400 档（σ≈0.70），模型才会重画中间帧而不是保留这层混合。

`nearest`（直接复制帧）虽然物理上不会产生混合帧，但模型训练分布里没有这种输入，
实测会把衣服和手臂画糊，**不要用**，只在对照实验里开。

## 现行生产参数

- `magi2_refiner_noise.txt` = `400`
- `magi2_refiner_tup.txt` = `trilinear`
- refiner: 5 步 / guidance 2.0 / flow_shift 5.0，喂 `>>>REFINE` 短稿（见 `_prompts_storyboard10.txt`）

## 回滚

删掉 `magi2_refiner_noise.txt` / `magi2_refiner_tup.txt` 即回到官方默认（220 档 + trilinear），
代码补丁本身不改变默认行为。
