"""
game_modes.py — data for the Game Modes page.

* Player numbers for Epic's modes and creator islands come from Epic's public
  Ecosystem API (daily figures, no sign-in).
* The list of playlists comes from fortnite-api.com. Which ones have been seen
  before is kept in cache/, so later additions can be marked as new.
* Tile pictures are the tiles Epic is showing in the game right now, from FN Api
  (fn-api.cc), for the modes it lists. The other modes use the newest artwork on the
  Fortnite Wiki (fandom). Either way they are kept in cache/, and a picture the user
  saves into assets/modes/ comes first.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import requests

ECOSYSTEM = "https://api.fortnite.com/ecosystem/v1"
PLAYLISTS = "https://fortnite-api.com/v1/playlists"
IMAGE_DIR = os.path.join("assets", "modes")
CACHE_DIR = "cache"
WIKI = "https://fortnite.fandom.com/api.php"
FNAPI = "https://prod.fn-api.cc/v1"
ART_DIR = os.path.join(CACHE_DIR, "mode_art")
ART_MAX_AGE = 24 * 3600
_AGENT = {"User-Agent": "FNLeak"}
# one-off event tiles, passed over when choosing a mode's picture
_EVENT = re.compile(r"Hour|Monday|Community|Catch Up|Mastery", re.I)

# code: the mode's entry in the Ecosystem API; None when no entry is known,
# so the tile carries no numbers. aliases: other file names for its picture.
MODES = [
    {"name": "Battle Royale", "art": "Battle Royale (", "code": "experience_br", "color": "#185FA5",
     "icon": "crown", "about": "Building on", "aliases": ["BR"]},
    {"name": "Zero Build", "art": "Zero Build (", "code": None, "color": "#534AB7",
     "icon": "target", "about": "No building", "aliases": []},
    {"name": "Reload", "art": "Reload (", "code": "experience_reload", "color": "#0F6E56",
     "icon": "reload", "about": "Squad reboots", "aliases": []},
    {"name": "Blitz Royale", "art": "Blitz Royale (", "code": "experience_blitz", "color": "#993C1D",
     "icon": "bolt", "about": "Short matches", "aliases": ["Blitz"]},
    {"name": "OG", "art": "Fortnite OG Season ", "code": None, "color": "#854F0B",
     "icon": "clock", "about": "Classic seasons", "aliases": []},
    {"name": "LEGO Odyssey", "art": "LEGO Fortnite Odyssey (", "code": "playlist_juno", "color": "#7A620A",
     "icon": "brick", "about": "Survive and build", "aliases": ["LEGO"]},
    {"name": "Save the World", "art": "Save the World (", "code": "campaign", "color": "#3B6D11",
     "icon": "shield", "about": "Co-op vs Husks", "aliases": ["STW"]},
    {"name": "Party Royale", "art": "Party Royale", "code": "playlist_papaya", "color": "#993556",
     "icon": "note", "about": "Hang out", "aliases": []},
]

_ISLAND = re.compile(r"(\d{4})-?(\d{4})-?(\d{4})")
_NAMED = re.compile(r"(experience|playlist)_[a-z0-9_]+|campaign")


def normalize_code(text: str):
    """'123456789012', '1234-5678-9012' or 'experience_br' -> API code, else None."""
    text = text.strip().lower()
    found = _ISLAND.fullmatch(text.replace(" ", ""))
    if found:
        return "-".join(found.groups())
    return text if _NAMED.fullmatch(text) else None


def image_path(mode: dict):
    """The user's own picture for a mode, or None."""
    try:
        files = os.listdir(IMAGE_DIR)
    except OSError:
        return None
    by_name = {}
    for f in files:
        stem, ext = os.path.splitext(f)
        if ext.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            by_name[stem.strip().lower()] = os.path.join(IMAGE_DIR, f)
    for name in [mode["name"], *mode["aliases"]]:
        if name.lower() in by_name:
            return by_name[name.lower()]
    return None


def stats(code: str, days: int = 7) -> dict:
    """The last full days of player numbers, oldest first.

    {"days": [{"date", "peak", "players", "plays", "minutes", "favorites"}],
     "d1": float|None, "d7": float|None}
    """
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    r = requests.get(f"{ECOSYSTEM}/islands/{code}/metrics/day",
                     params={"from": (today - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                             "to": today.strftime("%Y-%m-%dT%H:%M:%SZ")},
                     timeout=12)
    r.raise_for_status()
    return parse_stats(r.json(), today.strftime("%Y-%m-%d"))


def parse_stats(data: dict, today: str) -> dict:
    fields = {"peakCCU": "peak", "uniquePlayers": "players", "plays": "plays",
              "averageMinutesPerPlayer": "minutes", "favorites": "favorites"}
    days: dict = {}
    for source, name in fields.items():
        for entry in data.get(source) or []:
            date = str(entry.get("timestamp", ""))[:10]
            if date and date < today and entry.get("value") is not None:
                days.setdefault(date, {"date": date})[name] = entry["value"]
    out = {"days": [days[d] for d in sorted(days)], "d1": None, "d7": None}
    for entry in data.get("retention") or []:
        for key in ("d1", "d7"):
            if entry.get(key) is not None:
                out[key] = entry[key]
    return out


def island(code: str) -> dict:
    """Name and creator of an island. Raises LookupError when there is none."""
    r = requests.get(f"{ECOSYSTEM}/islands/{code}", timeout=12)
    if r.status_code in (400, 404):
        raise LookupError(code)
    r.raise_for_status()
    return r.json()


def group_playlists(entries: list) -> list:
    """One row per name, newest first (Solo, Duos… variants share a row)."""
    groups: dict = {}
    for p in entries:
        name, pid = " ".join((p.get("name") or "").split()), p.get("id")
        if not name or not pid:
            continue
        g = groups.setdefault(name.lower(), {"name": name, "added": "", "ids": [],
                                             "sizes": set(), "description": "",
                                             "new": False})
        added = p.get("added") or ""
        g["ids"].append((added, pid))
        if added >= g["added"]:
            g["added"] = added
            g["description"] = " ".join((p.get("description") or "").split()) or g["description"]
        if p.get("maxTeamSize"):
            g["sizes"].add(p["maxTeamSize"])
    out = list(groups.values())
    for g in out:
        g["ids"] = [pid for _added, pid in sorted(g["ids"], reverse=True)]
        g["sizes"] = sorted(g["sizes"])
    out.sort(key=lambda g: (g["added"], g["name"]), reverse=True)
    return out


def new_ids(ids: list, lang: str) -> set:
    """IDs not there last time. The first run records everything and returns none."""
    path = os.path.join(CACHE_DIR, f"modes_seen_{lang}.json")
    try:
        with open(path, encoding="utf-8") as fh:
            seen = set(json.load(fh))
    except (OSError, ValueError):
        seen = None
    fresh = set() if seen is None else set(ids) - seen
    if seen is None or fresh:
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            with open(path + ".part", "w", encoding="utf-8") as fh:
                json.dump(sorted(set(ids) | (seen or set())), fh)
            os.replace(path + ".part", path)
        except OSError:
            pass
    return fresh


def playlists(lang: str = "en") -> list:
    try:
        r = requests.get(PLAYLISTS, params={"language": lang}, timeout=15)
        r.raise_for_status()
        entries = r.json().get("data") or []
        if not entries:
            raise ValueError("empty playlist list")
    except (requests.RequestException, ValueError):
        entries = _fnapi_json("/playlists").get("data") or []      # FN Api has the same list
    return group_playlists(entries)


def pick_art(files: list):
    """The newest mode tile among wiki files, passing over event one-offs."""
    tiles = [f for f in files
             if ("- Playlist -" in f["title"] or "- Mode -" in f["title"])
             and f["title"].lower().endswith((".jpg", ".jpeg", ".png"))
             and f.get("width", 0) >= 600]
    plain = [f for f in tiles if not _EVENT.search(f["title"])]
    return max(plain or tiles, key=lambda f: f["timestamp"], default=None)


def _wiki(**query) -> dict:
    query.update(action="query", format="json")
    r = requests.get(WIKI, params=query, headers=_AGENT, timeout=20)
    r.raise_for_status()
    return r.json()


def cached_art(mode: dict):
    """(path, upload date) of the picture already saved, or None."""
    base = os.path.join(ART_DIR, re.sub(r"[^a-z0-9]+", "_", mode["name"].lower()))
    try:
        with open(base + ".json", encoding="utf-8") as fh:
            meta = json.load(fh)
        if os.path.exists(base + ".img"):
            return base + ".img", meta["date"]
    except (OSError, ValueError, KeyError):
        pass
    return None


# modes whose tile is one playlist's cover rather than an entry in FN Api's mode list
_FNAPI_PLAYLIST = {"Party Royale": "Playlist_Papaya"}
_fnapi_modes: dict = {"at": 0.0, "data": None}
_fnapi_lock = threading.Lock()


def _fnapi_json(path: str) -> dict:
    r = requests.get(FNAPI + path, headers=_AGENT, timeout=20)
    r.raise_for_status()
    return r.json()


def fnapi_tile(mode: dict):
    """(image url, date) of the tile the game shows for this mode, from FN Api, or None
    when it doesn't carry one."""
    playlist = _FNAPI_PLAYLIST.get(mode["name"])
    if playlist:
        data = _fnapi_json(f"/playlists/{playlist}")
        item = data.get("data", data)
        url = (item.get("images") or {}).get("cover")
        return (url, (item.get("added") or "")[:10]) if url else None
    if not mode.get("code"):
        return None
    with _fnapi_lock:                        # three modes ask at once; one request serves them
        if time.time() - _fnapi_modes["at"] > 300 or _fnapi_modes["data"] is None:
            _fnapi_modes["data"] = _fnapi_json("/modes")["data"]["modes"]
            _fnapi_modes["at"] = time.time()
        listed = _fnapi_modes["data"]
    entry = next((m for m in listed if m.get("mnemonic") == mode["code"]), None)
    if entry and entry.get("image"):
        return entry["image"], (entry.get("updated") or "")[:10]
    return None


def _fnapi_art(mode: dict, base: str):
    """Save the mode's current tile from FN Api as the cached picture. Returns
    (path, date), or None if FN Api has nothing for this mode or can't be reached."""
    from io import BytesIO
    from PIL import Image
    try:
        found = fnapi_tile(mode)
    except (requests.RequestException, ValueError, KeyError):
        return None
    if not found:
        return None
    url, date = found
    try:
        with open(base + ".json", encoding="utf-8") as fh:
            meta = json.load(fh)
    except (OSError, ValueError):
        meta = {}
    if meta.get("file") == url and os.path.exists(base + ".img"):
        return base + ".img", meta.get("date") or date or time.strftime("%Y-%m-%d")
    r = requests.get(url, headers=_AGENT, timeout=30)
    r.raise_for_status()
    if not date:                             # no date from FN Api: when the file itself was published
        try:
            from email.utils import parsedate_to_datetime
            date = parsedate_to_datetime(r.headers["Last-Modified"]).strftime("%Y-%m-%d")
        except (KeyError, TypeError, ValueError):
            date = time.strftime("%Y-%m-%d")
    img = Image.open(BytesIO(r.content)).convert("RGB")
    img.thumbnail((640, 640), Image.LANCZOS)
    os.makedirs(ART_DIR, exist_ok=True)
    img.save(base + ".part", "JPEG", quality=88)
    os.replace(base + ".part", base + ".img")
    with open(base + ".json", "w", encoding="utf-8") as fh:
        json.dump({"date": date, "file": url, "source": "fn-api"}, fh)
    return base + ".img", date


def fetch_art(mode: dict, force: bool = False):
    """(path, upload date) of the mode's current picture, looked up once a day."""
    have = cached_art(mode)
    base = os.path.join(ART_DIR, re.sub(r"[^a-z0-9]+", "_", mode["name"].lower()))
    if have and not force and time.time() - os.path.getmtime(base + ".json") < ART_MAX_AGE:
        return have
    live = _fnapi_art(mode, base)
    if live:
        return live
    try:                                   # FN Api is the fresher source: don't let the wiki replace it
        with open(base + ".json", encoding="utf-8") as fh:
            if json.load(fh).get("source") == "fn-api" and have:
                return have
    except (OSError, ValueError):
        pass
    files, more = [], {}
    while True:
        data = _wiki(list="allimages", aiprefix=mode["art"], ailimit=500,
                     aiprop="timestamp|size", **more)
        files += data["query"]["allimages"]
        if "continue" not in data:
            break
        more = {"aicontinue": data["continue"]["aicontinue"]}
    best = pick_art(files)
    if best is None:
        return have
    info = _wiki(titles=best["title"], prop="imageinfo", iiprop="url", iiurlwidth=640)
    page = next(iter(info["query"]["pages"].values()))
    url = page["imageinfo"][0].get("thumburl") or page["imageinfo"][0]["url"]
    os.makedirs(ART_DIR, exist_ok=True)
    r = requests.get(url, headers=_AGENT, timeout=30)
    r.raise_for_status()
    with open(base + ".part", "wb") as fh:
        fh.write(r.content)
    os.replace(base + ".part", base + ".img")
    meta = {"date": best["timestamp"][:10], "file": best["title"]}
    with open(base + ".json", "w", encoding="utf-8") as fh:
        json.dump(meta, fh)
    return base + ".img", meta["date"]


def art_mode(group: dict):
    """Index of the mode a playlist clearly belongs to, or None."""
    text = (group["name"] + " " + " ".join(group["ids"][:3])).lower()
    names = [m["name"] for m in MODES]
    for words, name in ((("reload",), "Reload"), (("blitz",), "Blitz Royale"),
                        ((" og ", "_og_", "fortnite og"), "OG"),
                        (("zero build", "nobuild"), "Zero Build")):
        if any(w in f" {text} " for w in words):
            return names.index(name)
    if group["name"].lower() in ("solo", "duos", "trios", "squads"):
        return names.index("Battle Royale")
    return None
