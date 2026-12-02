"""In-place update for the packaged BlockBot.exe: download the latest release zip, copy it over
this folder and restart. Files that are in use (the running exe, loaded DLLs, the admin tunnel)
can't be overwritten on Windows but can be renamed, so those are moved aside as *.old and
removed on the next start. The license key lives in %APPDATA%, so it carries over.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from typing import Callable

import version

ZIP_URL = f"https://github.com/{version.REPO}/releases/latest/download/BlockBot.zip"
KEEP = {"app_log.txt"}                          # never replaced (this PC's own files)


def app_dir() -> str:
    return os.path.dirname(sys.executable)


def can_update() -> bool:
    return bool(getattr(sys, "frozen", False))


def cleanup_old() -> None:
    """Remove the *.old files a previous update left behind (ones still in use stay for later)."""
    if not can_update():
        return
    for root, _, files in os.walk(app_dir()):
        for f in files:
            if f.endswith(".old"):
                try:
                    os.remove(os.path.join(root, f))
                except OSError:
                    pass


def _download(dest: str, progress: Callable[[str], None]) -> None:
    req = urllib.request.Request(ZIP_URL, headers={"User-Agent": "BlockBot"})
    with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got, last = 0, -1
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            pct = int(got * 100 / total) if total else -1
            if pct != last:
                last = pct
                progress(f"Downloading update... {pct}%" if pct >= 0 else f"Downloading update... {got >> 20} MB")


def _replace(src: str, dst: str) -> None:
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        shutil.copy2(src, dst)
        return
    except PermissionError:
        pass
    # in use: move it aside, then copy the new one in
    old = dst + ".old"
    try:
        if os.path.exists(old):
            os.remove(old)
    except OSError:
        old = f"{dst}.{int(time.time())}.old"
    os.replace(dst, old)
    shutil.copy2(src, dst)


def update(progress: Callable[[str], None]) -> None:
    """Download, install over this folder, restart. Raises on failure (nothing half-done is
    left running: the old files are only moved aside once the download is complete)."""
    tmp = tempfile.mkdtemp(prefix="BlockBotUpdate")
    zpath = os.path.join(tmp, "BlockBot.zip")
    _download(zpath, progress)
    progress("Unpacking...")
    with zipfile.ZipFile(zpath) as z:
        z.extractall(tmp)
    src = None
    for root, _, files in os.walk(tmp):
        if "BlockBot.exe" in files and "BlockBotHelper.exe" in files:
            src = root
            break
    if src is None:
        raise RuntimeError("the download doesn't contain BlockBot.exe")
    progress("Installing...")
    # stop this PC's screen server (the admin tunnel keeps running; its files get moved aside)
    subprocess.run(["taskkill", "/F", "/IM", "BlockBotHelper.exe"], capture_output=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    dst_root = app_dir()
    for root, _, files in os.walk(src):
        rel = os.path.relpath(root, src)
        for f in files:
            if f in KEEP:
                continue
            _replace(os.path.join(root, f), os.path.normpath(os.path.join(dst_root, rel, f)))
    shutil.rmtree(tmp, ignore_errors=True)
    progress("Restarting...")
    subprocess.Popen([os.path.join(dst_root, "BlockBot.exe")], cwd=dst_root,
                     creationflags=subprocess.DETACHED_PROCESS)
    time.sleep(0.5)
    os._exit(0)
