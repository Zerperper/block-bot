"""Block Bot version, and a check against the latest GitHub release."""
from __future__ import annotations

import json
import urllib.request

VERSION = "1.3"
REPO = "Zerperper/block-bot"
RELEASES = f"https://github.com/{REPO}/releases/latest"


def _parse(v: str) -> tuple:
    return tuple(int(x) for x in v.lstrip("vV").split(".") if x.isdigit())


def latest() -> str | None:
    """Newest release tag on GitHub (e.g. '1.3'), or None if it can't be checked."""
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                     headers={"Accept": "application/vnd.github+json", "User-Agent": "BlockBot"})
        with urllib.request.urlopen(req, timeout=6) as r:
            return json.load(r)["tag_name"].lstrip("vV")
    except Exception:                                # offline, rate-limited, etc.
        return None


def newer_available() -> str | None:
    v = latest()
    return v if v and _parse(v) > _parse(VERSION) else None
