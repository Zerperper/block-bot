"""BlockBot-Setup.exe: one file people download and double-click. It downloads the latest
Block Bot, installs it in %LOCALAPPDATA%\\BlockBot (replacing an older copy there in place),
adds Desktop + Start menu shortcuts and opens it. No zip, no folders to manage."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import urllib.request
import zipfile

REPO = "Zerperper/block-bot"
ZIP_URL = f"https://github.com/{REPO}/releases/latest/download/BlockBot.zip"
DEST = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "BlockBot")
NO_WINDOW = 0x08000000


def replace(src: str, dst: str) -> None:
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        shutil.copy2(src, dst)
    except PermissionError:                     # in use (an older copy is running): move aside
        old = dst + ".old"
        try:
            if os.path.exists(old):
                os.remove(old)
        except OSError:
            old = dst + f".{os.getpid()}.old"
        os.replace(dst, old)
        shutil.copy2(src, dst)


def shortcut(path: str, target: str) -> None:
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{path}');"
          f"$s.TargetPath='{target}';$s.WorkingDirectory='{os.path.dirname(target)}';$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, creationflags=NO_WINDOW)


def install(say) -> str:
    # an older copy's screen server would hold files open
    subprocess.run(["taskkill", "/F", "/IM", "BlockBotHelper.exe"], capture_output=True, creationflags=NO_WINDOW)
    subprocess.run(["taskkill", "/F", "/IM", "BlockBot.exe"], capture_output=True, creationflags=NO_WINDOW)
    tmp = tempfile.mkdtemp(prefix="BlockBotSetup")
    zpath = os.path.join(tmp, "BlockBot.zip")
    req = urllib.request.Request(ZIP_URL, headers={"User-Agent": "BlockBot-Setup"})
    with urllib.request.urlopen(req, timeout=30) as r, open(zpath, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            say(f"Downloading Block Bot...  {got * 100 // total if total else got >> 20}{'%' if total else ' MB'}")
    say("Installing...")
    with zipfile.ZipFile(zpath) as z:
        z.extractall(tmp)
    src = next((root for root, _, files in os.walk(tmp)
                if "BlockBot.exe" in files and "BlockBotHelper.exe" in files), None)
    if src is None:
        raise RuntimeError("the download is incomplete - run Setup again")
    for root, _, files in os.walk(src):
        rel = os.path.relpath(root, src)
        for name in files:
            replace(os.path.join(root, name), os.path.normpath(os.path.join(DEST, rel, name)))
    shutil.rmtree(tmp, ignore_errors=True)
    exe = os.path.join(DEST, "BlockBot.exe")
    say("Adding shortcuts...")
    desk = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                          capture_output=True, text=True, creationflags=NO_WINDOW).stdout.strip()
    if desk:
        shortcut(os.path.join(desk, "Block Bot.lnk"), exe)
    start = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs")
    if os.path.isdir(start):
        shortcut(os.path.join(start, "Block Bot.lnk"), exe)
    return exe


def main() -> None:
    w = tk.Tk()
    w.title("Block Bot Setup")
    w.geometry("420x170")
    w.resizable(False, False)
    w.configure(bg="#1e1e1e")
    tk.Label(w, text="Block Bot", font=("Segoe UI", 18, "bold"), fg="white", bg="#1e1e1e").pack(pady=(18, 6))
    msg = tk.Label(w, text="Getting ready...", font=("Segoe UI", 11), fg="#cccccc", bg="#1e1e1e", wraplength=390)
    msg.pack(pady=6)
    btn = tk.Button(w, text="Close", command=w.destroy, state="disabled")
    btn.pack(pady=8)

    def say(t: str) -> None:
        w.after(0, lambda: msg.configure(text=t))

    def work() -> None:
        try:
            exe = install(say)
            say("Done! Opening Block Bot... (there's a \"Block Bot\" icon on your desktop too)")
            subprocess.Popen([exe], cwd=os.path.dirname(exe), creationflags=0x00000008)
            w.after(3500, w.destroy)
        except Exception as e:                  # noqa: BLE001
            say(f"Setup failed: {e}\nCheck your internet and run Setup again.")
            w.after(0, lambda: btn.configure(state="normal"))
    threading.Thread(target=work, daemon=True).start()
    w.mainloop()


if __name__ == "__main__":
    main()
