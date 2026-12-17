"""
weapon_data.py — the live weapon catalog (no GUI).

Weapons come from Osirion's /v1/weapons. The last good response is kept in
cache/ and re-validated with its ETag, so an unchanged catalog costs one empty
304 reply. The bundled json/weapons.json is used only when there is no network
and nothing cached yet.
"""

from __future__ import annotations

import io
import json
import os
import re
import threading
import time
from collections import Counter

import requests
from PIL import Image

API = "https://fnapi.osirion.gg/v1/weapons"
CACHE_DIR = "cache"
BUNDLED = os.path.join("assets", "game-weapons.json")
_LANGS = {"ar", "de", "en", "es", "es-419", "fr", "id", "it", "ja", "ko", "pl",
          "pt-BR", "ru", "th", "tr", "vi", "zh-Hans", "zh-Hant"}

RARITY_ORDER = ["common", "uncommon", "rare", "epic", "legendary", "mythic",
                "exotic", "infinite", "unattainable"]

CATEGORIES = [                      # (slug, short label), in display order
    ("assault-rifle", "Rifle"), ("shotgun", "Shotgun"), ("smg", "SMG"),
    ("pistol", "Pistol"), ("marksman", "Marksman Rifle"), ("sniper", "Sniper"), ("bow", "Bow"),
    ("explosive", "Explosive"), ("melee", "Melee"), ("consumable", "Consumables"), ("utility", "Utility"),
]
CATEGORY_LABEL = dict(CATEGORIES)

# first match wins; tags are lower-cased before matching
_TAG_RULES = [
    ("shotgun", r"weapon\.ranged\.shotgun"),
    ("smg", r"weapon\.ranged(\.\w+)?\.smg"),
    ("sniper", r"weapon\.ranged\.(sniper|dmr|marksman)"),
    ("bow", r"weapon\.ranged\.(cross)?bow"),
    ("explosive", r"weapon\.ranged\.(heavy|launcher)|grenade"),
    ("assault-rifle", r"weapon\.ranged\.(assault|minigun|lmg)"),
    ("pistol", r"weapon\.ranged\.pistol"),
    ("melee", r"weapon\.melee"),
]

_AMMO = {
    "AthenaAmmoDataBulletsLight": "Light Bullets",
    "AthenaAmmoDataBulletsMedium": "Medium Bullets",
    "AthenaAmmoDataBulletsHeavy": "Heavy Bullets",
    "AthenaAmmoDataShells": "Shells",
    "AmmoDataRockets": "Rockets",
    "AthenaAmmoDataArrows": "Arrows",
}


# ── normalising ───────────────────────────────────────────────────────────────
def categorize(tags: list, kind: str) -> str:
    if kind == "FortTrapItemDefinition":
        return "utility"
    joined = " ".join(tags or []).lower()
    for slug, pattern in _TAG_RULES:
        if re.search(pattern, joined):
            return slug
    return "melee" if "Melee" in (kind or "") else "utility"


def _ammo_label(ammo: str) -> str:
    if ammo in _AMMO:
        return _AMMO[ammo]
    if ammo and "Infinite" in ammo:
        return "Infinite"
    return ""


def _stats(damage, pellets, rate, reload_t, clip, head=None, spread=None, ads=None) -> dict:
    pellets = max(1, int(pellets or 1))
    damage = float(damage or 0)
    rate = float(rate or 0)
    return {
        "damagePerBullet": damage,                  # one pellet
        "pellets": pellets,
        "damagePerShot": round(damage * pellets, 1),
        "firingRate": rate,
        "dps": round(damage * pellets * rate, 1),   # ignores reloads
        "reloadTime": float(reload_t or 0),
        "clipSize": int(clip or 0),
        "headshot": head,
        "spread": spread,
        "spreadAds": ads,
    }


def normalize_live(w: dict) -> dict:
    s = w.get("stats") or {}
    small = w.get("smallImageUrl") or w.get("imageUrl")
    return {
        "id": w.get("id") or "",
        "displayName": (w.get("name") or "").strip(),
        "description": (w.get("description") or "").strip(),
        # the id says Transcendent/Immortal where the game says Exotic/Infinite
        "rarity": ((w.get("rarity") or {}).get("name") or "common").lower(),
        "category": categorize(w.get("gameplayTags"), w.get("type")),
        "ammoType": _ammo_label(w.get("ammo")),
        "tags": w.get("gameplayTags") or [],
        "stats": _stats(s.get("DmgPB"), s.get("BulletsPerCartridge"), s.get("FiringRate"),
                        s.get("ReloadTime"), s.get("ClipSize"), s.get("DamageZone_Critical"),
                        s.get("Spread"), s.get("SpreadDownsights")),
        "images": {"icon": small, "large": w.get("imageUrl") or small},
    }


def normalize_fnapi(w: dict) -> dict:
    """FN Api's /v1/weapons entry in the shape the rest of the app uses."""
    s = w.get("stats") or {}
    img = w.get("images") or {}
    ammo = (w.get("ammoType") or "")
    return {
        "id": w.get("id") or "",
        "displayName": (w.get("name") or "").strip(),
        "description": (w.get("description") or "").strip(),
        "rarity": (w.get("rarity") or "common").lower(),
        "category": categorize(w.get("tags") or w.get("analyticTags"), w.get("type")),
        "ammoType": (_ammo_label("AthenaAmmoData" + ammo) or _ammo_label("AmmoData" + ammo)) if ammo else "",
        "tags": w.get("tags") or [],
        "stats": _stats((s.get("damage") or {}).get("close"), s.get("bulletsPerCartridge"),
                        s.get("firingRate"), s.get("reloadTime"), s.get("clipSize"),
                        s.get("headshotMultiplier"), s.get("spread"), s.get("spreadDownsights")),
        "images": {"icon": img.get("icon"), "large": img.get("largeIcon") or img.get("icon")},
    }


def fnapi_weapons(lang: str = "en") -> list:
    """Every ranged weapon with art and stats, from FN Api, in pages of 500."""
    out, offset = [], 0
    while True:
        r = requests.get("https://prod.fn-api.cc/v1/weapons", headers={"User-Agent": "FNLeak"},
                         params={"ranged": "true", "hasIcon": "true", "hasStats": "true",
                                 "limit": 500, "offset": offset}, timeout=60)
        r.raise_for_status()
        body = r.json()
        page = body.get("data") or []
        out += [normalize_fnapi(w) for w in page]
        offset += len(page)
        if not page or offset >= (body.get("total") or 0):
            break
    if not out:
        raise ValueError("empty weapon list")
    return out


def normalize_bundled(w: dict) -> dict:
    s = w.get("stats") or {}
    img = w.get("images") or {}
    cat = w.get("category")
    cat = {"crossbow": "bow", "light-machine-gun": "assault-rifle", None: "utility"}.get(cat, cat)
    return {
        "id": w.get("id") or "",
        "displayName": (w.get("displayName") or "").strip(),
        "description": "" if w.get("description") == "No description." else (w.get("description") or ""),
        "rarity": {"transcendent": "exotic"}.get((w.get("rarity") or "common").lower(),
                                                 (w.get("rarity") or "common").lower()),
        "category": cat,
        "ammoType": (w.get("ammoType") or "").replace("-", " ").title(),
        "tags": w.get("tags") or [],
        "stats": _stats(s.get("damagePerBullet"), s.get("bulletsPerCartridge"), s.get("firingRate"),
                        s.get("reloadTime"), s.get("clipSize"), s.get("criticalDamageMultiplier")),
        "images": {"icon": img.get("icon"), "large": img.get("largeIcon") or img.get("icon")},
    }


# ── grouping ──────────────────────────────────────────────────────────────────
def is_hidden(v: dict) -> bool:
    """Left out unless 'Show everything' is on: no art, unfinished, turrets, vehicles."""
    if v["displayName"].startswith("[PH]") or not v["images"]["icon"] or v["rarity"] in ("infinite", "unattainable"):
        return True
    tags = " ".join(v["tags"]).lower()
    return bool(re.search(r"turret|vehicle\.|\.vehicle|mountedweapon", tags + " " + v["id"].lower()))


def _preference(v: dict) -> tuple:
    """Sort key: the most ordinary copy of a weapon at one rarity comes first."""
    i = v["id"]
    return (not v["images"]["icon"], not i.startswith("WID_"),
            bool(re.search(r"npc|boss|figment|^sx_|_sx_|creative", i, re.I)),
            "athena" not in i.lower(), len(i), i)


def group(variants: list, show_all: bool = False) -> list:
    """One entry per weapon name: its variants, the usual one per rarity, category."""
    by_name: dict = {}
    for v in variants:
        if v["displayName"] and (show_all or not is_hidden(v)):
            by_name.setdefault(v["displayName"], []).append(v)
    out = []
    for name, items in by_name.items():
        best: dict = {}
        for v in sorted(items, key=_preference):
            best.setdefault(v["rarity"], v)
        rarities = sorted(best, key=lambda r: RARITY_ORDER.index(r)
                          if r in RARITY_ORDER else len(RARITY_ORDER))
        out.append({
            "name": name,
            "variants": items,
            "best": best,
            "rarities": rarities,
            "category": Counter(v["category"] for v in items).most_common(1)[0][0],
            "search": " ".join([name] + [v["id"] for v in items]
                               + [t for v in items for t in v["tags"]]).lower(),
        })
    out.sort(key=lambda g: g["name"].lower())
    return out


def loot_pool(variants: list) -> list:
    """What the loot tools roll from: one entry per weapon and rarity, no gadgets."""
    return [g["best"][r] for g in group(variants) for r in g["rarities"]
            if g["best"][r]["category"] != "utility"]


# ── loading ───────────────────────────────────────────────────────────────────
_lock = threading.Lock()


def _paths(lang: str) -> tuple:
    base = os.path.join(CACHE_DIR, f"weapons_live_{lang}")
    return base + ".json", base + ".etag"


def _write(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = f"{path}.{threading.get_ident()}.tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def _read_live(path: str) -> list:
    with open(path, "rb") as fh:
        weapons = json.load(fh)["weapons"]
    if not weapons:
        raise ValueError("empty weapon list")
    return [normalize_live(w) for w in weapons]


def _lang(lang: str) -> str:
    lang = {"zh-CN": "zh-Hans"}.get(lang, lang)
    return lang if lang in _LANGS else "en"


def cached(lang: str = "en"):
    """(variants, source, saved_at) from disk without touching the network, or None."""
    data_path, _ = _paths(_lang(lang))
    try:
        return _read_live(data_path), "cache", os.path.getmtime(data_path)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def load(lang: str = "en"):
    """(variants, source, saved_at); source is 'live', 'cache' or 'bundled'."""
    lang = _lang(lang)
    data_path, tag_path = _paths(lang)
    with _lock:
        have = cached(lang)
        headers = {}
        if have:
            try:
                with open(tag_path, encoding="utf-8") as fh:
                    headers["If-None-Match"] = fh.read().strip()
            except OSError:
                pass
        try:
            r = requests.get(API, params={"lang": lang}, headers=headers, timeout=20)
            if r.status_code == 304 and have:
                os.utime(data_path)
                return have[0], "live", time.time()
            r.raise_for_status()
            variants = [normalize_live(w) for w in r.json()["weapons"]]
            if not variants:
                raise ValueError("empty weapon list")
            _write(data_path, r.content)
            _write(tag_path, (r.headers.get("ETag") or "").encode())
            return variants, "live", time.time()
        except (requests.RequestException, OSError, ValueError, KeyError,
                TypeError, AttributeError):
            try:                        # Osirion is down: FN Api has the same game data
                variants = fnapi_weapons(lang)
                _write(os.path.join(CACHE_DIR, "weapons_fnapi.json"),
                       json.dumps(variants).encode())
                return variants, "live", time.time()
            except (requests.RequestException, OSError, ValueError, KeyError,
                    TypeError, AttributeError):
                pass
            if have:
                return have
    with open(BUNDLED, encoding="utf-8") as fh:
        raw = json.load(fh)
    raw = raw.get("data", raw) if isinstance(raw, dict) else raw
    return ([normalize_bundled(w) for w in raw if w.get("displayName")],
            "bundled", os.path.getmtime(BUNDLED))


# ── images ────────────────────────────────────────────────────────────────────
def image_path(url: str) -> str:
    if "?" in url:                  # FN Api's image route: the path is in the query
        import hashlib
        return os.path.join(CACHE_DIR, f"wpn_{hashlib.md5(url.encode()).hexdigest()[:16]}.png")
    name = url.split("?")[0].rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return os.path.join(CACHE_DIR, f"wpn_{re.sub(r'[^A-Za-z0-9_-]', '_', name)}.png")


def image(url: str):
    """The weapon picture as RGBA, downloaded once. None if it can't be had."""
    if not url:
        return None
    path = image_path(url)
    try:
        if os.path.exists(path):
            return Image.open(path).convert("RGBA")
        r = requests.get(url, timeout=12)
        r.raise_for_status()
        art = Image.open(io.BytesIO(r.content)).convert("RGBA")
        buf = io.BytesIO()
        art.save(buf, "PNG")
        _write(path, buf.getvalue())
        return art
    except Exception:
        return None
