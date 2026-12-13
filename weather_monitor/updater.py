"""Update check: read the latest public GitHub release. Never installs alone."""
from __future__ import annotations

import re

from . import config
from .api import NetworkError, get_json


def parse_version(text: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", str(text or ""))
    return tuple(int(p) for p in parts[:4]) or (0,)


def is_newer(remote: str, local: str = config.VERSION) -> bool:
    a, b = parse_version(remote), parse_version(local)
    size = max(len(a), len(b))
    a = a + (0,) * (size - len(a))
    b = b + (0,) * (size - len(b))
    return a > b


def latest_release() -> dict | None:
    if not config.GITHUB_OWNER or not config.GITHUB_REPO:
        return None
    url = f"https://api.github.com/repos/{config.GITHUB_OWNER}/{config.GITHUB_REPO}/releases/latest"
    try:
        data = get_json(url, timeout=15, retries=1)
    except NetworkError:
        return None
    if not isinstance(data, dict) or not data.get("tag_name"):
        return None
    assets = []
    for item in data.get("assets") or []:
        if isinstance(item, dict) and item.get("browser_download_url"):
            assets.append({"name": item.get("name") or "", "url": item["browser_download_url"],
                           "size": item.get("size") or 0})
    return {
        "version": str(data.get("tag_name") or "").lstrip("vV"),
        "name": data.get("name") or "",
        "url": data.get("html_url") or config.GITHUB_URL,
        "published": data.get("published_at") or "",
        "assets": assets,
    }


def check() -> dict:
    """Return a small result for the Settings note."""
    release = latest_release()
    if release is None:
        return {"ok": False, "newer": False, "version": config.VERSION, "url": config.GITHUB_URL}
    return {"ok": True, "newer": is_newer(release["version"]), "release": release,
            "version": release["version"], "url": release["url"]}
