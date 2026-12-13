# -*- coding: utf-8 -*-
"""给 BatchFolder 节点用的本地目录浏览接口（前端「选择文件夹」按钮靠它）。

浏览器拿不到本地绝对路径（webkitdirectory 只给相对路径），所以目录树由后端读：
  GET /bsai_magi2/fs/list?path=...   列子目录，并统计每个目录里有多少个分镜 JSON
  GET /bsai_magi2/fs/drives          列出盘符（Windows）
  GET /bsai_magi2/fs/open?path=...   在资源管理器里打开该目录（渲完去看片用）

只读，除了 open 会起一个 explorer 进程；没有写删能力。
"""

import asyncio
import os
import subprocess
import sys
import tempfile
import threading
import uuid

from aiohttp import web


def _norm(p: str) -> str:
    p = (p or "").strip().strip('"').strip("'")
    if not p:
        return ""
    return os.path.normpath(os.path.expanduser(p))


def _count_json(path: str) -> int:
    """数目录里有多少个可跑的分镜 JSON（不含 _ 开头的临时/索引文件）。"""
    try:
        with os.scandir(path) as it:
            return sum(1 for e in it
                       if e.is_file() and e.name.lower().endswith(".json")
                       and not e.name.startswith("_"))
    except OSError:
        return 0


async def list_dir(request: web.Request):
    raw = request.query.get("path", "")
    path = _norm(raw) or os.path.expanduser("~")
    if os.path.isfile(path):
        path = os.path.dirname(path)
    if not os.path.isdir(path):
        cand = os.path.dirname(path)
        if cand and os.path.isdir(cand):
            path = cand
        else:
            return web.json_response({"error": f"目录不存在: {path}"}, status=400)

    dirs = []
    files = []
    try:
        with os.scandir(path) as it:
            for e in it:
                try:
                    if e.is_dir():
                        if e.name.startswith("."):
                            continue
                        sub = os.path.join(path, e.name)
                        dirs.append({"name": e.name, "path": sub,
                                     "json_count": _count_json(sub)})
                    elif e.is_file() and e.name.lower().endswith(".json") \
                            and not e.name.startswith("_"):
                        files.append(e.name)
                except OSError:
                    continue
    except OSError as ex:
        return web.json_response({"error": f"{path}: {ex}"}, status=400)

    dirs.sort(key=lambda d: (-d["json_count"], d["name"].lower()))
    parent = os.path.dirname(path.rstrip("\\/"))
    if parent and parent.rstrip("\\/") == path.rstrip("\\/"):
        parent = None
    return web.json_response({
        "path": path,
        "parent": parent or None,
        "dirs": dirs,
        "files": sorted(files),
        "json_count": len(files),
        "sep": "\\" if os.sep == "\\" else "/",
    })


async def list_drives(request: web.Request):
    if os.name != "nt":
        return web.json_response({"drives": ["/"]})
    out = []
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZAB":
        d = f"{letter}:\\"
        if os.path.isdir(d):
            out.append(d)
    return web.json_response({"drives": out})


async def open_dir(request: web.Request):
    path = _norm(request.query.get("path", ""))
    if not path or not os.path.isdir(path):
        return web.json_response({"error": f"目录不存在: {path}"}, status=400)
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: 打开资源管理器
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as ex:
        return web.json_response({"error": str(ex)}, status=500)
    return web.json_response({"ok": True, "path": path})


# ---------------------------------------------------------------- 原生选择文件夹

_PS1_TEMPLATE = r"""Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()

# 用一个 1x1 的全透明靠前窗体当 owner，保证对话框弹在浏览器前面
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$owner.ShowInTaskbar = $false
$owner.FormBorderStyle = 'None'
$owner.StartPosition = 'CenterScreen'
$owner.Size = New-Object System.Drawing.Size(1, 1)
$owner.Opacity = 0
$owner.Show()

$dlg = New-Object System.Windows.Forms.FolderBrowserDialog
$dlg.Description = '选择分镜 JSON 所在文件夹'
$dlg.ShowNewFolderButton = $true
$initial = %INIT%
if ($initial -and (Test-Path -LiteralPath $initial -PathType Container)) { $dlg.SelectedPath = $initial }

$res = $dlg.ShowDialog($owner)
$path = ''
if ($res -eq [System.Windows.Forms.DialogResult]::OK) { $path = $dlg.SelectedPath }
[IO.File]::WriteAllText(%OUT%, $path, (New-Object Text.UTF8Encoding $false))
$owner.Close()
"""

_PICK_LOCK = threading.Lock()


def _pick_native_blocking(initial: str, timeout: float = 900.0) -> str:
    """在本机桌面弹 Windows 原生「选择文件夹」对话框，返回选中的路径（取消返回空串）。"""
    if not sys.platform.startswith("win"):
        raise RuntimeError("非 Windows，原生选择框不可用")

    tmpdir = tempfile.mkdtemp(prefix="bsai_pick_")
    out_file = os.path.join(tmpdir, "picked.txt")
    ps1 = os.path.join(tmpdir, "pick.ps1")

    def lit(p: str) -> str:
        return "'" + str(p).replace("'", "''") + "'"

    script = (_PS1_TEMPLATE
              .replace("%INIT%", lit(initial or ""))
              .replace("%OUT%", lit(out_file)))
    with open(ps1, "w", encoding="utf-8-sig") as f:
        f.write(script)

    exe = "powershell.exe"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # 别在桌面上闪一个黑控制台
    subprocess.run(
        [exe, "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", ps1],
        capture_output=True, timeout=timeout, creationflags=flags,
    )
    if not os.path.isfile(out_file):
        raise RuntimeError("对话框没有返回结果（可能被系统拦下或进程被关闭）")
    with open(out_file, "r", encoding="utf-8") as f:
        return f.read().strip()


async def pick_dir(request: web.Request):
    initial = _norm(request.query.get("initial", ""))
    if initial and not os.path.isdir(initial):
        initial = os.path.dirname(initial)
    if not _PICK_LOCK.acquire(blocking=False):
        return web.json_response({"ok": False, "error": "已经有一个选择框开着，先把它选完"}, status=409)
    try:
        # 放线程里跑：对话框等多久都不能卡住 ComfyUI 的事件循环
        path = await asyncio.to_thread(_pick_native_blocking, initial)
        return web.json_response({"ok": True, "path": path, "cancelled": not path})
    except Exception as ex:
        return web.json_response({"ok": False, "error": str(ex), "fallback": True}, status=500)
    finally:
        _PICK_LOCK.release()


def register_fs_routes():
    try:
        from server import PromptServer
    except Exception as ex:
        print(f"[BSAI-Magi2] 目录浏览接口未注册（非 ComfyUI 环境?）: {ex}")
        return
    try:
        routes = PromptServer.instance.routes
        routes.get("/bsai_magi2/fs/list")(list_dir)
        routes.get("/bsai_magi2/fs/drives")(list_drives)
        routes.get("/bsai_magi2/fs/open")(open_dir)
        routes.get("/bsai_magi2/fs/pick")(pick_dir)
        print("[BSAI-Magi2] 目录浏览接口已注册: /list | /drives | /open | /pick(原生选择框)")
    except Exception as ex:
        print(f"[BSAI-Magi2] 目录浏览接口注册失败: {ex}")
