# 官方 Magi-2 prompt skill（本地快照）

上游仓库：https://github.com/SandAI-org/magi-skills
上游路径：`skills/magi2-prompt-guide-skill/`
抓取时间：2026-12-04 10:19（建仓 2026-12-03，首个提交 “Add MAGI-2 prompt guide skill”）

抓取方式（本机 github.com:443 不通，走 jsDelivr 镜像）：

```
https://cdn.jsdelivr.net/gh/SandAI-org/magi-skills@main/skills/magi2-prompt-guide-skill/<path>
```

## 文件对照

| 本地文件名 | 上游路径 | 说明 |
| --- | --- | --- |
| `SKILL.md` | `SKILL.md` | 入口：基础/高级两种写法、时间轴、主体/物件/禁止清单规则 |
| `references_advanced-structure.md` | `references/advanced-structure.md` | 高级结构模板 |
| `references_creative-modes.md` | `references/creative-modes.md` | 按题材选方法；含“续接要先记录末帧状态”一节 |
| `references_troubleshooting.md` | `references/troubleshooting.md` | 提交前检查 + 10 类症状诊断修正表 |
| `references_examples.zh-CN.md` | `references/examples.zh-CN.md` | 中文范例 |
| `references_examples.en.md` | `references/examples.en.md` | 英文范例 |
| `agents_openai.yaml` | `agents/openai.yaml` | agents 描述 |

## 与本地 `magi2-t2v-prompt` / `magi2-i2v-prompt` 的已知差距

1. 时间轴排版：官方要求每段时间码独占一行、动作写在下一行；本仓编译产物 `_prompts_storyboard10.txt` 目前是单行 `- 00:00.0-00:03.0 动作`。
2. 缺 `troubleshooting.md` 这份诊断表（本地两个 skill 都没有）。
3. 缺 `creative-modes.md`；其中 continuation 段的“先继承末帧位置/朝向/姿态/手持物/运动相位/光影”与 `nodes/batch.py` 的 `chain_segments` 做法一致。

未合并进本地 skill，仅作对照快照保留。
