"""One-click setup for a new PC: everything the bot needs, downloaded and checked in order.

1. Apple Devices (the iPhone driver) from the Microsoft Store, through winget
2. Windows Firewall rule so the phone's video gets through (packaged exe)
3. Desktop shortcut to BlockBot.exe (packaged exe)
4. The phone: plugged in and trusted, and Developer Mode on
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from typing import Callable

import phone

APPLE_DEVICES_ID = "9NP83LWLPZ9K"                 # "Apple Devices" in the Microsoft Store
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _run(cmd: list, timeout: float = 600) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                          timeout=timeout, creationflags=NO_WINDOW)


def _pmd3(*args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    exe = phone._pmd3_exe()
    cmd = [exe, "pmd3", *args] if phone.FROZEN else [exe, *args]
    return _run(cmd, timeout)


def apple_driver_ok() -> bool:
    """The iPhone driver is running: Apple's device service answers on 127.0.0.1:27015
    (the Store's Apple Devices and the older iTunes driver both serve it there)."""
    import socket
    try:
        with socket.create_connection(("127.0.0.1", 27015), timeout=2):
            return True
    except OSError:
        pass
    for svc in ("Apple Mobile Device Service", "AppleMobileDeviceService"):
        r = _run(["sc", "query", svc], 20)
        if r.returncode == 0 and "RUNNING" in r.stdout:
            return True
    return False


def apple_devices_installed() -> bool:
    r = _run(["powershell", "-NoProfile", "-Command",
              "if (Get-AppxPackage *AppleDevices*) { 'yes' }"], 60)
    return "yes" in r.stdout


def install_apple_devices(log: Callable) -> bool:
    if apple_driver_ok():
        log("✓ iPhone driver (Apple Devices) already installed")
        return True
    if apple_devices_installed():
        # installed but its device service isn't answering yet: opening the app starts it
        log("• Apple Devices is installed - starting it so the iPhone driver runs...")
        _run(["powershell", "-NoProfile", "-Command",
              "$p=Get-AppxPackage *AppleDevices* | Select-Object -First 1; "
              "$id=(Get-AppxPackageManifest $p).Package.Applications.Application.Id | Select-Object -First 1; "
              "Start-Process \"shell:AppsFolder\\$($p.PackageFamilyName)!$id\""], 60)
        for _ in range(20):
            if apple_driver_ok():
                log("✓ iPhone driver running")
                return True
            time.sleep(3)
        log("✗ Apple Devices is installed but its driver isn't running - restart the PC, then press this button again")
        return False
    log("Downloading Apple Devices from the Microsoft Store (a few minutes)...")
    winget_ok = False
    try:
        r = _run(["winget", "install", "--id", APPLE_DEVICES_ID, "--source", "msstore", "--silent",
                  "--accept-package-agreements", "--accept-source-agreements"], 1200)
        winget_ok = r.returncode == 0
        out = (r.stdout + r.stderr).strip().splitlines()
        if out and not winget_ok:
            log("  " + out[-1][:200])
    except (OSError, subprocess.TimeoutExpired) as e:
        log(f"  winget didn't work ({e.__class__.__name__})")
    if winget_ok:
        for _ in range(30):                      # the driver service takes a moment to appear
            if apple_driver_ok():
                log("✓ iPhone driver installed")
                return True
            time.sleep(2)
    # winget is blocked on some PCs (0x80070005 access denied): hand over to the Store app
    log("→ Opening the Microsoft Store: click Get on Apple Devices. Waiting for it to install...")
    try:
        os.startfile(f"ms-windows-store://pdp/?ProductId={APPLE_DEVICES_ID}")
    except OSError:
        os.startfile(f"https://apps.microsoft.com/detail/{APPLE_DEVICES_ID}")
    for i in range(200):                         # up to ~10 minutes
        if apple_driver_ok():
            log("✓ iPhone driver installed")
            return True
        if i and i % 20 == 0:
            log("  still waiting for Apple Devices to finish installing...")
        time.sleep(3)
    log("✗ Apple Devices isn't installed yet - install it from the Store, then press this button again")
    return False


def make_shortcut(log: Callable) -> None:
    if not phone.FROZEN:
        log("• Desktop shortcut: skipped (not running from BlockBot.exe)")
        return
    exe = os.path.join(os.path.dirname(sys.executable), "BlockBot.exe")
    ps = ("$d=[Environment]::GetFolderPath('Desktop');"
          "$s=(New-Object -ComObject WScript.Shell).CreateShortcut(\"$d\\Block Bot.lnk\");"
          f"$s.TargetPath='{exe}';$s.WorkingDirectory='{os.path.dirname(exe)}';$s.Save()")
    r = _run(["powershell", "-NoProfile", "-Command", ps], 60)
    log("✓ \"Block Bot\" shortcut on the desktop" if r.returncode == 0 else "✗ Couldn't make the desktop shortcut")


def check_phone(log: Callable) -> bool:
    log("Looking for the iPhone...")
    devs = []
    for i in range(15):
        try:
            r = _pmd3("usbmux", "list", timeout=30)
            devs = json.loads(r.stdout or "[]")
        except (ValueError, OSError, subprocess.TimeoutExpired):
            devs = []
        if devs:
            break
        if i == 0:
            log("  plug the iPhone in by USB, unlock it, and tap Trust (enter the passcode) - waiting...")
        time.sleep(3)
    if not devs:
        log("✗ No iPhone found. Plug it in, unlock it, tap Trust, then press this button again")
        return False
    d = devs[0]
    log(f"✓ Found {d.get('DeviceName', 'iPhone')} (iOS {d.get('ProductVersion', '?')})")
    try:
        r = _pmd3("amfi", "developer-mode-status", timeout=30)
        on = "true" in r.stdout.lower()
    except (OSError, subprocess.TimeoutExpired):
        on = False
    if on:
        log("✓ Developer Mode is on")
        log("Loading Apple's developer image onto the phone (first time downloads it)...")
        try:
            r = _pmd3("mounter", "auto-mount", timeout=300)
            out = (r.stdout + r.stderr).lower()
            if r.returncode == 0 or "already mounted" in out:
                log("✓ Developer image on the phone")
            else:
                log("✗ Couldn't load the developer image: " + (r.stdout + r.stderr).strip().splitlines()[-1][:200])
                return False
        except (OSError, subprocess.TimeoutExpired, IndexError) as e:
            log(f"✗ Couldn't load the developer image ({e.__class__.__name__}) - press the button again")
            return False
        return True
    try:
        _pmd3("amfi", "reveal-developer-mode", timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        pass
    log("✗ Developer Mode is off. On the iPhone: Settings > Privacy & Security > Developer Mode > On, "
        "let it restart, unlock and tap Turn On. Then press this button again")
    return False


def run_all(log: Callable) -> bool:
    log("— Setting up this PC —")
    ok = install_apple_devices(log)
    try:
        phone.ensure_firewall(log)
        if phone.FROZEN:
            log("✓ Firewall rule for the phone video")
    except Exception as e:                       # noqa: BLE001
        log(f"✗ Firewall rule: {e}")
    make_shortcut(log)
    ok = check_phone(log) and ok
    log("— All set: press Connect iPhone —" if ok else "— Not done yet: fix the ✗ above and press the button again —")
    return ok


def open_window(master=None) -> None:
    """Setup window with the one big button (works on its own or on top of the bot window)."""
    import customtkinter as ctk
    w = ctk.CTkToplevel(master) if master is not None else ctk.CTk()
    w.title("Block Bot - set up this PC")
    w.geometry("560x420")
    if master is not None:
        w.transient(master)
        w.after(100, w.lift)
    ctk.CTkLabel(w, text="Everything this PC needs, in one go", font=ctk.CTkFont(size=17, weight="bold")).pack(pady=(14, 2))
    ctk.CTkLabel(w, text="iPhone driver · firewall · desktop shortcut · phone check\n"
                         "Windows may ask for admin - click Yes.", text_color="gray70").pack()
    box = ctk.CTkTextbox(w, width=520, height=250, wrap="word")
    box.pack(padx=12, pady=8, fill="both", expand=True)
    q: list = []

    def log(msg: str) -> None:
        q.append(msg)

    def pump() -> None:
        while q:
            box.insert("end", q.pop(0) + "\n")
            box.see("end")
        if w.winfo_exists():
            w.after(150, pump)

    def go() -> None:
        btn.configure(state="disabled", text="Working...")

        def work():
            run_all(log)
            w.after(0, lambda: btn.configure(state="normal", text="⬇  Download & set up everything"))
        threading.Thread(target=work, daemon=True).start()

    btn = ctk.CTkButton(w, text="⬇  Download & set up everything", height=44,
                        font=ctk.CTkFont(size=15, weight="bold"), fg_color="#1f6fbf", command=go)
    btn.pack(fill="x", padx=12, pady=(0, 12))
    pump()
    if master is None:
        w.mainloop()


if __name__ == "__main__":
    open_window()
