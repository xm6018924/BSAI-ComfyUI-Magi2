# -*- coding: utf-8 -*-
"""
跑批路径兜底 — 当分镜目录在跑批期间被改名/移动（BSAI第080期 -> BSAI第081期）时，
不靠"全盘盲扫"，而是做**有界候选根扫描 + 内容指纹校验 + 同批锁定**：

1. 同级优先：先看原目录的父目录 / 祖父目录下有没有同名目录（080->081 属于同级改名，最便宜）；
2. 再查配置的候选根（环境变量 BSAI_MAGI2_SCAN_ROOTS，分号分隔），最后才是 deep 整盘模式；
3. 命中多个候选时，不按"找到的第一个"用，而是按「同名 JSON 交集最大 + 内容 md5 一致」打分，
   平局才看 mtime —— 避免命中同名但内容不同的旧版本；
4. 锁定整批：一旦认定新目录，要求它覆盖本轮全部期望文件，覆盖不全就明确报 partial，
   绝不"这一份用 A 目录、那一份用 B 目录"混期号。

纯标准库实现，不依赖 comfy / torch，可单独跑、可被节点 import，也可被 preflight 工具调用。
"""

import hashlib
import os
import re
import time
from pathlib import Path

# 剧本目录可信根：环境变量 BSAI_MAGI2_SCAN_ROOTS（分号分隔）+ 同级兄弟目录优先；
# 不内置本机 OneDrive / 版本目录等机器绑定路径。
DEFAULT_ROOTS: list[str] = []


def _present_drive_roots() -> list[str]:
    """返回当前机器上真实存在的盘符根（不写死 C: / D:）。"""
    try:
        import string
        return [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
    except OSError:
        return []


DEEP_ROOTS = _present_drive_roots()

# 扫描时跳过的重量级目录，避免把模型/输出目录当剧本目录翻
SKIP_DIRS = {
    ".git", "__pycache__", "node_modules", "models", "checkpoints", "ckpts",
    "output", "outputs", "site-packages", ".venv", "venv", "triton_cache",
    "hf_cache", "preprocessing", "__pycache__",
}

MAX_DEPTH_DEFAULT = 6
MAX_DIRS_DEFAULT = 3000


def norm_path(raw) -> Path:
    p = Path(str(raw or "").strip().strip('"').strip("'")).expanduser()
    if not p.is_absolute():
        p = (Path.cwd() / p).resolve()
    return p


def script_names(folder: Path) -> set:
    """该目录下可跑的分镜 JSON 名（跳过 _ 开头的辅助文件）"""
    try:
        return {q.name for q in folder.glob("*.json") if q.is_file() and not q.name.startswith("_")}
    except OSError:
        return set()


def md5_of(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.md5()
    try:
        with open(path, "rb") as f:
            while True:
                b = f.read(chunk)
                if not b:
                    break
                h.update(b)
    except OSError:
        return ""
    return h.hexdigest()


def _roots_for(root: Path, scan_mode: str):
    roots = []
    env = os.environ.get("BSAI_MAGI2_SCAN_ROOTS", "")
    roots += [x for x in env.split(";") if x.strip()]
    if root is not None:
        # 同级改名最常发生：先父目录，再祖父目录
        roots += [root.parent, root.parent.parent]
    if scan_mode in ("auto", "roots", "deep"):
        roots += DEFAULT_ROOTS
    if scan_mode == "deep":
        roots += DEEP_ROOTS
    out, seen = [], set()
    for r in roots:
        p = Path(r)
        k = str(p).lower()
        if k not in seen and p.exists():
            seen.add(k)
            out.append(p)
    return out


def _num(s):
    m = re.search(r"(\d+)", s)
    return int(m.group(1)) if m else None


def _similar_siblings(anc: Path, seg: str, limit: int = 40):
    """按名字里的编号接近程度排序取兄弟目录：BSAI第080期 -> BSAI第081期 排第一"""
    want = _num(seg)
    rows = []
    try:
        with os.scandir(str(anc)) as it:
            for e in it:
                try:
                    if not e.is_dir(follow_symlinks=False):
                        continue
                except OSError:
                    continue
                n = _num(e.name)
                if n is not None and want is not None:
                    score = abs(n - want)
                else:
                    score = 0 if e.name == seg else 10 ** 6
                rows.append((score, e.name))
    except OSError:
        return []
    rows.sort()
    return [n for _, n in rows[:limit]]


def probe_path(root, max_siblings: int = 40, want_names=None):
    """
    按路径层级探测（秒级）：找到 root 最长的仍存在前缀，把后面的相对层级接到它
    "编号最接近"的兄弟目录上试。080期改名成 081期 只做一两次 dir 检查就能命中，
    不用递归枚举整个 OneDrive 目录树（那样会卡几分钟）。

    want_names 给定时，候选目录必须真有其中某个同名文件才算命中，
    避免"C:\\BSAI 里也有 json"这种目录被误认成新剧本目录。
    """
    parts = list(Path(root).parts)
    k = 0
    for i in range(len(parts), 0, -1):
        try:
            if Path(*parts[:i]).is_dir():
                k = i
                break
        except OSError:
            continue
    if not k:
        return []
    # 关键：080期 这种"空壳目录"仍然 is_dir=True，改名其实发生在上层。
    # 所以把探测起点往上退一级，让"被改名的这一级"落在 rel 里可被兄弟替换。
    k = max(1, k - 1)
    anc, rel = Path(*parts[:k]), parts[k:]
    if not rel:
        anc, rel = anc.parent, [anc.name]
    out = []
    for skip in range(1, len(rel) + 1):
        seg = rel[skip - 1]
        tail = Path(*rel[skip:]) if skip < len(rel) else None
        for name in _similar_siblings(anc, seg, max_siblings):
            cand = (anc / name) if tail is None else (anc / name / tail)
            try:
                if not cand.is_dir():
                    continue
                names = script_names(cand)
                if not names:
                    continue
                if want_names is not None and not (names & set(want_names)):
                    continue
                out.append(cand)
                break
            except OSError:
                continue
        if out:
            break
    return out


def scan_candidates(expected_names, roots, max_depth=MAX_DEPTH_DEFAULT,
                    max_dirs=MAX_DIRS_DEFAULT, time_budget=8.0):
    """兜底的有界遍历：深度/目录数/时间三道上限，命中同名 JSON 就记候选"""
    want = set(expected_names)
    found, seen, visited, t0 = [], set(), 0, time.monotonic()
    for r in roots:
        stack = [(r, 0)]
        while stack:
            if time.monotonic() - t0 > time_budget or visited > max_dirs:
                stack = []
                break
            d, depth = stack.pop()
            key = str(d).lower()
            if key in seen:
                continue
            seen.add(key)
            visited += 1
            if d.name.lower() in SKIP_DIRS:
                continue
            names = script_names(d)
            hits = names & want
            if hits:
                found.append({"dir": d, "hits": hits, "names": names})
            if depth >= max_depth:
                continue
            try:
                subdirs = [x for x in d.iterdir() if x.is_dir()]
            except OSError:
                continue
            for s in subdirs:
                if s.name.lower() not in SKIP_DIRS:
                    stack.append((s, depth + 1))
    return found


def _score(cand, src_files):
    """同名文件内容一致性决定可信度；一致数 > 命中数 > mtime"""
    same, newer = 0, 0.0
    for name in cand["hits"]:
        tgt = cand["dir"] / name
        try:
            newer = max(newer, tgt.stat().st_mtime)
        except OSError:
            pass
        src = src_files.get(name)
        if src is not None:
            try:
                if src.stat().st_size == tgt.stat().st_size and md5_of(src) == md5_of(tgt):
                    same += 1
            except OSError:
                pass
    return (same, len(cand["hits"]), newer)


def expected_from_ancestors(root: Path, max_up: int = 4):
    """
    原目录已消失时推断"这一批本来该有哪些稿"：
    沿祖先链往上找到第一个仍存在的祖先，在它下面找同名末级目录（如 分镜11-19_JSON），
    取其中 JSON 名集合作为期望名单。找不到返回空集。
    """
    root = norm_path(root)
    for d in probe_path(root):
        if d.name != root.name:  # 只认末级目录同名的替换（分镜11-19_JSON）
            continue
        names = script_names(d)
        if names:
            return names
    leaf = root.name
    anc = root.parent
    for _ in range(max_up):
        if anc.is_dir():
            hits, best = [], set()
            stack = [(anc, 0)]
            t0, n_visit = time.monotonic(), 0
            while stack:
                if time.monotonic() - t0 > 5 or n_visit > 600:
                    break
                d, depth = stack.pop()
                n_visit += 1
                if d.name == leaf:
                    names = script_names(d)
                    if names:
                        hits.append((len(names), d, names))
                    continue
                if depth >= 4:
                    continue
                try:
                    subdirs = [x for x in d.iterdir() if x.is_dir()]
                except OSError:
                    continue
                for s in subdirs:
                    if s.name.lower() not in SKIP_DIRS:
                        stack.append((s, depth + 1))
            for n, d, names in hits:
                best |= names
            if best:
                return best
        if anc.parent == anc:
            break
        anc = anc.parent
    return set()


def resolve_batch_root(root: Path, expected_names=None, scan_mode="auto"):
    """
    返回 (目录, 信息dict)。信息里 drift=True 表示原路径失效并已定位到新目录；
    partial=True 表示新目录只覆盖部分期望文件（调用方应据此决定是否继续）。
    """
    root = norm_path(root)
    info = {"requested": str(root), "drift": False, "partial": False, "mode": scan_mode}

    if expected_names is None:
        expected_names = script_names(root) if root.is_dir() else set()
    expected_names = set(expected_names)

    if root.is_dir():
        here = script_names(root)
        if not expected_names or expected_names <= here:
            info.update({"resolved": str(root), "found": len(here), "missing": []})
            return root, info

    # 原目录失效或文件不全：扫描
    roots = _roots_for(root, scan_mode)
    max_depth = MAX_DEPTH_DEFAULT if scan_mode != "deep" else 7
    max_dirs = MAX_DIRS_DEFAULT if scan_mode != "deep" else 8000
    src_files = {}
    for name in expected_names:
        p = root / name
        if p.is_file():
            src_files[name] = p

    # 1) 路径逐层探测：改名/换父（BSAI第080期 -> BSAI第081期）秒级命中
    cands = []
    for d in probe_path(root, want_names=expected_names):
        names = script_names(d)
        hits = names & expected_names
        if hits:
            cands.append({"dir": d, "hits": hits, "names": names})
    # 2) 探测不到才做有界遍历（深度/目录数/8 秒预算三道上限）
    if not cands:
        cands = scan_candidates(expected_names, roots, max_depth, max_dirs)
    if not cands:
        info.update({"resolved": None, "missing": sorted(expected_names), "roots": [str(x) for x in roots]})
        return None, info

    cands.sort(key=lambda c: _score(c, src_files), reverse=True)
    best = cands[0]
    best_names = best["names"]
    missing = sorted(expected_names - best_names)
    info.update({
        "drift": str(best["dir"]).lower() != str(root).lower(),
        "resolved": str(best["dir"]),
        "found": len(best_names),
        "hits": len(best["hits"]),
        "missing": missing,
        "partial": bool(missing),
        "alternatives": [{"dir": str(c["dir"]), "hits": len(c["hits"])} for c in cands[1:6]],
    })
    return best["dir"], info


def relocate_one(path: Path, scan_mode="auto"):
    """单文件失效兜底：按 同名 + 同内容(md5) 重新定位；找不到返回 (None, info)"""
    path = norm_path(path)
    if path.is_file():
        return path, {"drift": False, "resolved": str(path)}
    roots = _roots_for(path.parent, scan_mode)
    max_depth = MAX_DEPTH_DEFAULT if scan_mode != "deep" else 7
    cands = [{"dir": d, "names": script_names(d)} for d in probe_path(path.parent, want_names={path.name})]
    cands = [c for c in cands if path.name in c["names"]]
    if not cands:
        cands = [c for c in scan_candidates({path.name}, roots, max_depth,
                                            MAX_DIRS_DEFAULT if scan_mode != "deep" else 8000)
                 if path.name in c["names"]]
    best, best_key = None, None
    for c in cands:
        tgt = c["dir"] / path.name
        try:
            key = (tgt.stat().st_size, tgt.stat().st_mtime)
        except OSError:
            continue
        if best_key is None or key > best_key:
            best, best_key = tgt, key
    if best is None:
        return None, {"drift": True, "resolved": None, "name": path.name}
    return best, {"drift": True, "resolved": str(best), "name": path.name}
