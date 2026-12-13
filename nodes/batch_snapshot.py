# -*- coding: utf-8 -*-
"""
BatchFolder 的 JSON 快照层（纯标准库，不依赖 comfy，便于单测）。

动机：批渲是「起跑时列目录、轮到某份时才现读盘」。若中途有人把期号目录改名/搬家
（BSAI第081期 -> BSAI第083期），后几份就会在轮到它时报「JSON 文件不存在」，
前面已烧掉的几小时白费。这里在开跑前把整批 JSON 一次性拷到本地缓存目录，
之后全程只读缓存，跟源目录此后怎么动都无关。
"""

import hashlib
import json
import re
import shutil
import time
from pathlib import Path

_UNSAFE = re.compile(r"[^\w\u4e00-\u9fff\-]+")


def cache_dir_for(root: Path, cache_root: Path) -> Path:
    """同一来源文件夹 -> 同一缓存子目录（改名换路径会另开一个，互不覆盖）。"""
    tag = _UNSAFE.sub("_", root.name).strip("_")[:40] or "folder"
    h = hashlib.sha1(str(root).lower().encode("utf-8")).hexdigest()[:8]
    return Path(cache_root) / f"{tag}-{h}"


def snapshot_plan(plan, root: Path, cache_root: Path):
    """
    plan: [(Path, prefix), ...]
    返回 (cache_dir, new_plan, manifest, bad)
      new_plan: 指向缓存副本的同名文件列表；bad 非空即调用方应整批中止。
    全部拷成功才算过：任何一份读不到（源目录被挪、OneDrive 没下载完）立刻暴露。
    """
    cdir = cache_dir_for(root, cache_root)
    cdir.mkdir(parents=True, exist_ok=True)

    new_plan, manifest, bad = [], [], []
    for p, pre in plan:
        dst = cdir / p.name
        try:
            if not p.is_file():
                raise FileNotFoundError("源文件不存在")
            src_size = p.stat().st_size
            shutil.copy2(p, dst)                      # copy2 保留 mtime, 便于追溯
            dst_size = dst.stat().st_size
            if dst_size != src_size:
                raise RuntimeError(f"快照大小不一致 {dst_size}!={src_size}")
            sha = hashlib.sha256(dst.read_bytes()).hexdigest()
            new_plan.append((dst, pre))
            manifest.append({
                "name": p.name,
                "prefix": pre,
                "source": str(p),
                "cache": str(dst),
                "size": dst_size,
                "sha256": sha,
                "source_mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(p.stat().st_mtime)),
            })
        except Exception as e:                        # noqa: BLE001
            bad.append(f"{p.name}: {e}")
            print(f"[BatchFolder] 快照失败 {p.name}: {e}")

    try:
        (cdir / "_manifest.json").write_text(
            json.dumps({"root": str(root), "cache": str(cdir),
                        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
                        "files": manifest}, ensure_ascii=False, indent=2),
            encoding="utf-8")
    except Exception as e:                            # noqa: BLE001
        print(f"[BatchFolder] 快照清单落盘失败: {e}")

    return cdir, new_plan, manifest, bad
