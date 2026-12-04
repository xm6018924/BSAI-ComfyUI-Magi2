# -*- coding: utf-8 -*-
"""NVFP4 文本编码器分段并行下载 (可断点续传).

hf-mirror 302 到 xet 签名直链, 签名约 1 小时过期, 故每次请求重新走 302.
后用 _compare_te_keys.py 比对键名.

用法: python _fetch_nvfp4_te.py [--parts 4] [--threads 4]
"""

import argparse
import os
import sys
import time
import threading
from pathlib import Path

import requests

URL = ("https://hf-mirror.com/NeuralDreamer/MAGI-2-Preview-NVFP4-Comfy/resolve/main/"
       "comfyui/text_encoders/qwen3.5-27b-magi2-preview-nvfp4.safetensors")
SIZE = 16_245_589_888
DIR = Path(r"C:\models\magi2\nvfp4_test")
NAME = "qwen3.5-27b-magi2-preview-nvfp4.safetensors"
LOG = Path(r"C:\BSAI\_upgrade_tmp\nvfp4_te_fetch.log")

HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Encoding": "identity"}
CHUNK = 1 << 20
_lock = threading.Lock()


def log(msg):
    line = time.strftime("%H:%M:%S ") + msg
    with _lock:
        print(line, flush=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def ranges(parts):
    step = SIZE // parts
    out = []
    for i in range(parts):
        a = i * step
        b = SIZE - 1 if i == parts - 1 else (i + 1) * step - 1
        out.append((i, a, b))
    return out


def fetch_part(idx, start, end, stop):
    dst = DIR / f"part{idx:02d}"
    total = end - start + 1
    while not stop.is_set():
        have = dst.stat().st_size if dst.exists() else 0
        if have >= total:
            log(f"part{idx:02d} done {total/1e9:.2f}GB")
            return True
        try:
            r = requests.get(URL, headers={**HEADERS,
                                           "Range": f"bytes={start + have}-{end}"},
                             stream=True, timeout=(15, 45), allow_redirects=True)
            if r.status_code not in (200, 206):
                log(f"part{idx:02d} http {r.status_code}, retry")
                time.sleep(8)
                continue
            mode = "ab" if have else "wb"
            wrote = have
            with open(dst, mode) as f:
                for block in r.iter_content(CHUNK):
                    if stop.is_set():
                        return False
                    if block:
                        f.write(block)
                        wrote += len(block)
            r.close()
            log(f"part{idx:02d} stream end {wrote/1e9:.2f}/{total/1e9:.2f}GB")
        except Exception as e:
            log(f"part{idx:02d} err {type(e).__name__}: {str(e)[:70]}, retry")
            time.sleep(8)
    return False


def merge():
    out = DIR / NAME
    if out.exists():
        out.unlink()
    with open(out, "wb") as w:
        for p in sorted(DIR.glob("part[0-9][0-9]")):
            with open(p, "rb") as f:
                while True:
                    b = f.read(8 << 20)
                    if not b:
                        break
                    w.write(b)
    return out.stat().st_size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parts", type=int, default=4)
    ap.add_argument("--only", default="", help="只补某几个段, 逗号分隔, 如 1")
    a = ap.parse_args()
    DIR.mkdir(parents=True, exist_ok=True)
    rng = ranges(a.parts)
    if a.only:
        keep = {int(x) for x in a.only.split(",") if x.strip() != ""}
        rng = [r for r in rng if r[0] in keep]
        log(f"resume only parts {sorted(keep)}")
    log(f"start {a.parts} parts, size={SIZE}")
    stop = threading.Event()
    ths = [threading.Thread(target=fetch_part, args=(i, s, e, stop), daemon=True)
           for i, s, e in rng]
    for t in ths:
        t.start()
    try:
        while any(t.is_alive() for t in ths):
            time.sleep(30)
            got = sum(p.stat().st_size for p in DIR.glob("part[0-9][0-9]"))
            log(f"progress {got/SIZE:6.1%}  {got/1e9:.2f}/{SIZE/1e9:.2f}GB")
            if all((DIR / f"part{i:02d}").stat().st_size == e - s + 1
                   for i, s, e in rng):
                break
    except KeyboardInterrupt:
        stop.set()
        log("interrupted")
        return
    if a.only:
        log("requested part(s) done")
        return
    got = sum(p.stat().st_size for p in DIR.glob("part[0-9][0-9]"))
    if got != SIZE:
        (DIR / "_status.txt").write_text(f"DOWNLOAD_INCOMPLETE {got}/{SIZE}", encoding="utf-8")
        log(f"INCOMPLETE {got}/{SIZE}")
        sys.exit(2)
    final = merge()
    if final != SIZE:
        (DIR / "_status.txt").write_text(f"CONCAT_BAD {final}/{SIZE}", encoding="utf-8")
        log(f"CONCAT_BAD {final}/{SIZE}")
        sys.exit(3)
    (DIR / "_status.txt").write_text(f"DONE {final}", encoding="utf-8")
    log(f"DONE {final} -> {DIR / NAME}")


if __name__ == "__main__":
    main()
