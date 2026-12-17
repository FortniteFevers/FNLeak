"""
Wishlist — cosmetics you want to be told about when they hit the Item Shop.

Stored in json/wishlist.json as { cosmetic_id: {name, type, rarity, icon, added} }.
Matching is by cosmetic ID, so a watched skin is found whether it's sold alone
or inside a bundle.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from datetime import datetime

_PATH = os.path.join("json", "wishlist.json")
_lock = threading.Lock()


def load() -> dict:
    try:
        with open(_PATH) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save(data: dict) -> None:
    os.makedirs(os.path.dirname(_PATH), exist_ok=True)
    tmp = _PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, _PATH)


def is_watched(cid: str) -> bool:
    return cid in load()


def add(item: dict) -> None:
    """item needs 'id'; name/type/rarity/icon are kept for the wishlist list."""
    with _lock:
        data = load()
        data[item["id"]] = {
            "name":   item.get("name", ""),
            "type":   item.get("type", ""),
            "rarity": item.get("rarity", ""),
            "icon":   item.get("icon", ""),
            "added":  datetime.now().strftime("%Y-%m-%d"),
        }
        _save(data)


def remove(cid: str) -> None:
    with _lock:
        data = load()
        if data.pop(cid, None) is not None:
            _save(data)


def toggle(item: dict) -> bool:
    """Add or remove; returns True if the item is now watched."""
    if is_watched(item["id"]):
        remove(item["id"])
        return False
    add(item)
    return True


def matches_layout(layout: dict) -> list:
    """Watched cosmetics in a saved shop layout: [(cosmetic, shop_item), ...]."""
    wl = load()
    if not wl or not layout:
        return []
    found, seen = [], set()
    for sec in layout.get("sections", []):
        for it in sec.get("items", []):
            for cos in it.get("items", []):
                if cos["id"] in wl and cos["id"] not in seen:
                    seen.add(cos["id"])
                    found.append((cos, it))
    return found


def matches_entries(entries: list) -> list:
    """Watched cosmetic names in raw /v2/shop entries (used by the shop monitor)."""
    wl = load()
    if not wl:
        return []
    names, seen = [], set()
    for e in entries:
        for key in ("brItems", "cars", "instruments", "legoKits"):
            for it in (e.get(key) or []):
                cid = it.get("id")
                if cid in wl and cid not in seen:
                    seen.add(cid)
                    names.append(it.get("name") or wl[cid].get("name") or cid)
    return names


def notify(title: str, message: str) -> None:
    """Best-effort desktop notification (macOS banner; silently skipped elsewhere)."""
    if sys.platform != "darwin":
        return
    esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    try:
        subprocess.Popen(
            ["osascript", "-e",
             f'display notification "{esc(message)}" with title "{esc(title)}" sound name "Glass"'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass
