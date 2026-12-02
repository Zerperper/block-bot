"""Make Block Bot keys. Keep this and license/private_key.pem on your main PC only.

python keygen.py --init                      one time: make the signing key pair
python keygen.py <MACHINE-ID> [days] [name]  key for one PC (ID shown in the loader); days 0 = never expires
python keygen.py any [days] [name]           key that works on any PC
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import license_check as LC

HERE = os.path.dirname(os.path.abspath(__file__))
PRIV = os.path.join(HERE, "license", "private_key.pem")


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def init() -> None:
    if os.path.exists(PRIV):
        print(f"already set up ({PRIV}) - making a new pair would break every key already given out")
        return
    os.makedirs(os.path.dirname(PRIV), exist_ok=True)
    k = Ed25519PrivateKey.generate()
    with open(PRIV, "wb") as f:
        f.write(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()))
    pub = _b64e(k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))
    path = os.path.join(HERE, "license_check.py")
    src = open(path, encoding="utf-8").read()
    src = re.sub(r'PUBLIC_KEY = "[^"]*"', f'PUBLIC_KEY = "{pub}"', src)
    open(path, "w", encoding="utf-8").write(src)
    print("signing key made:", PRIV)
    print("public key written into license_check.py (rebuild the exe after this)")


def make(mid: str, days: float = 0, name: str = "") -> str:
    with open(PRIV, "rb") as f:
        k = serialization.load_pem_private_key(f.read(), None)
    mid = "*" if mid.lower() in ("any", "*") else mid.strip().upper()
    info = {"m": mid, "e": int(time.time() + days * 86400) if days else 0, "n": name, "i": int(time.time())}
    payload = json.dumps(info, separators=(",", ":")).encode()
    return LC.PREFIX + _b64e(payload + k.sign(payload))


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        print(__doc__)
    elif a[0] == "--init":
        init()
    else:
        key = make(a[0], float(a[1]) if len(a) > 1 else 0, " ".join(a[2:]))
        print(key)
        log = os.path.join(HERE, "license", "issued.txt")
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M')}  {a[0]}  days={a[1] if len(a) > 1 else 0}  "
                    f"{' '.join(a[2:])}\n{key}\n")
