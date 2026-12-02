"""License keys for the Block Bot loader.

A key is signed with the private key that only lives on the main PC (license/private_key.pem,
made by keygen.py) and is tied to one PC's machine ID, or to any PC ("*"). The exe only holds
the public key below, so it can check keys but never make them.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PREFIX = "BB1-"
# filled in by keygen.py --init (the matching private key never leaves the main PC)
PUBLIC_KEY = "dGfdZFLAozQii-K8oy6BdTA4bh8chtTtzslt_cxL-rM"

KEY_FILE = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "BlockBot", "license.key")


def machine_id() -> str:
    """Short ID for this PC: from Windows' MachineGuid, so it stays the same across restarts."""
    raw = ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography",
                            0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            raw = winreg.QueryValueEx(k, "MachineGuid")[0]
    except OSError:
        raw = os.environ.get("COMPUTERNAME", "unknown")
    h = hashlib.sha256(("blockbot:" + raw).encode()).hexdigest().upper()[:16]
    return "-".join(h[i:i + 4] for i in range(0, 16, 4))


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def check(key: str) -> tuple[bool, str]:
    """(ok, message). message says who the key is for / why it's refused."""
    key = "".join(key.split())
    if not key.startswith(PREFIX):
        return False, "That isn't a Block Bot key."
    try:
        blob = _b64d(key[len(PREFIX):])
        payload, sig = blob[:-64], blob[-64:]
        Ed25519PublicKey.from_public_bytes(_b64d(PUBLIC_KEY)).verify(sig, payload)
        info = json.loads(payload)
    except (InvalidSignature, ValueError, json.JSONDecodeError):
        return False, "Key is not valid."
    if info.get("m") not in ("*", machine_id()):
        return False, "This key is for a different PC."
    exp = info.get("e", 0)
    if exp and time.time() > exp:
        return False, "This key has expired."
    left = f", expires {time.strftime('%Y-%m-%d', time.localtime(exp))}" if exp else ""
    return True, f"Licensed to {info.get('n') or 'this PC'}{left}"


def saved_key() -> str:
    try:
        with open(KEY_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def save_key(key: str) -> None:
    os.makedirs(os.path.dirname(KEY_FILE), exist_ok=True)
    with open(KEY_FILE, "w", encoding="utf-8") as f:
        f.write("".join(key.split()))
