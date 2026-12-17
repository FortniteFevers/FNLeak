"""Map sources and compressed image cache. No GUI dependencies."""
import hashlib
import io
import json
import re
from html.parser import HTMLParser
import threading

import requests
from PIL import Image
from backend import ROOT

CACHE = ROOT / "cache" / "maps"
LIMIT = 100 * 1024 * 1024
_lock = threading.Lock()

# Fortnite.gg Map Evolution groups, oldest first. Early patches use literal IDs.
CHAPTERS = {
    "Chapter 1": "1 2 3 4 5 6 7 8 9 X",
    "Chapter 2": "1 2 3 4 5 6 7 8",
    "Chapter 3": "1 2 3 4",
    "Chapter 4": "1 2 3 4 OG",
    "Chapter 5": "1 2 3 4 Remix",
    "Chapter 6": "1 2 MS1 3 4 MS2",
    "Chapter 7": "1 2 3 4 Mini",
    "Infinite": "1",
}
SPECIAL = {"MS1": "Mini-Season 1", "MS2": "Mini-Season 2", "Mini": "Mini-Season",
           "OG": "OG", "Remix": "Remix"}
# The first two season openers (1.6 and 2.1) have no full-size WebP.
EARLY = ["1.11", "2.4.2", "3.0", "4.0", "5.0", "6.0", "7.00", "8.00", "9.00", "10.0"]
ARCHIVE = {}
for chapter, seasons in CHAPTERS.items():
    for number in seasons.split():
        version = len(ARCHIVE) + 1
        ARCHIVE[chapter, SPECIAL.get(number, "Season " + number)] = (
            EARLY[version - 1] if version <= len(EARLY) else f"{version}.00")


class _Seasons(HTMLParser):
    """Read each season's patches, deduplicating the comparison selector."""
    def __init__(self):
        super().__init__()
        self.label = ""
        self.entries = {}

    def handle_starttag(self, tag, attrs):
        if tag == "optgroup":
            self.label = dict(attrs).get("label") or ""
        elif tag == "option" and self.label:
            chapter, sep, season = self.label.partition("·")
            version = dict(attrs).get("value") or ""
            if sep and re.fullmatch(r"\d{1,4}(?:\.\d{1,3}){0,2}(?:-[a-z0-9]+)*", version):
                chapter, season = chapter.strip(), season.strip()
                if chapter and season and len(chapter) <= 48 and len(season) <= 64:
                    self.entries.setdefault((chapter, season), {})[version] = None

    def handle_endtag(self, tag):
        if tag == "optgroup":
            self.label = ""


def cached_archive():
    entries = ARCHIVE.copy()
    try:
        rows = json.loads((CACHE / "seasons.json").read_text(encoding="utf8"))
        for chapter, season, version in rows:
            if re.fullmatch(r"\d{1,4}(?:\.\d{1,3}){1,2}", version):
                entries.setdefault((chapter, season), version)
    except (OSError, ValueError, TypeError):
        pass
    return entries


def discover_archive(previous):
    """Return known season defaults together with the published patch assets."""
    response = requests.get("https://fortnite.gg/map-evolution", timeout=12)
    response.raise_for_status()
    return parse_archive(response.content.decode("utf-8"), previous)


def parse_archive(html, previous):
    parser = _Seasons()
    parser.feed(html)
    if not parser.entries:
        raise ValueError("No archive seasons found")
    assets = {}
    if index := re.search(r"<script>\s*MEV\s*=\s*(?=\[)", html):
        rows, _ = json.JSONDecoder().raw_decode(html[index.end():])
        assets = {version: file for version, file, *_ in rows if valid_asset(file)}
    entries = fallback_versions(previous)
    majors = {version.split(".")[0]: pair for pair, version in previous.items()}
    for pair, versions in parser.entries.items():
        first = next(iter(versions))
        pair = majors.get(first.split(".")[0], pair)
        default, files = entries.get(pair, (first, {}))
        variants = {version: assets[version] for version in versions if version in assets}
        entries[pair] = (default, {**variants, **{v: f for v, f in files.items() if v not in variants}}
                         or {default: default + ".webp"})
    for pair, (default, files) in entries.items():
        if default not in files:
            entries[pair] = (next(iter(files)), files)
    return dict(sorted(entries.items(), key=lambda row: int(row[1][0].split(".")[0])))


def valid_asset(file):
    return isinstance(file, str) and re.fullmatch(r"[a-zA-Z0-9.-]+\.webp(?:\?\d+)?", file)


def fallback_versions(previous):
    return {pair: (version, {version: version + ".webp"}) for pair, version in previous.items()}


def read_versions(previous):
    entries = fallback_versions(previous)
    try:
        rows = json.loads((CACHE / "versions.json").read_text(encoding="utf8"))
        for chapter, season, default, files in rows:
            if default in files and all(valid_asset(f) for f in files.values()):
                entries[chapter, season] = (default, files)
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return entries


def save_versions(entries):
    try:
        with _lock:
            CACHE.mkdir(parents=True, exist_ok=True)
            temp = CACHE / "versions.tmp"
            temp.write_text(json.dumps([[*pair, v, files] for pair, (v, files) in entries.items()]), encoding="utf8")
            temp.replace(CACHE / "versions.json")
    except OSError:
        pass


def catalog(lang):
    response = requests.get("https://fnapi.osirion.gg/v1/maps", params={"lang": lang}, timeout=12)
    response.raise_for_status()
    modes = {m["mode"]: m for m in response.json()["maps"] if m.get("minimapUrl")}
    if "Battle Royale" not in modes:
        modes["Battle Royale"] = {}
    return modes


def clear_cache():
    with _lock:
        (CACHE / "seasons.json").unlink(missing_ok=True)
        (CACHE / "versions.json").unlink(missing_ok=True)
        for path in CACHE.glob("*.map"):
            path.unlink(missing_ok=True)


def _decode(data):
    with Image.open(io.BytesIO(data)) as image:
        return image.convert("RGB")


def image_for(url, refresh=False):
    path = CACHE / (hashlib.sha256(url.encode()).hexdigest() + ".map")
    with _lock:
        if not refresh and path.is_file():
            try:
                data = path.read_bytes()
                path.touch()
                return _decode(data)
            except OSError:
                path.unlink(missing_ok=True)
    response = requests.get(url, timeout=25)
    response.raise_for_status()
    data = response.content
    image = _decode(data)
    try:
        with _lock:
            CACHE.mkdir(parents=True, exist_ok=True)
            if len(data) <= LIMIT:
                path.write_bytes(data)
            files = sorted(CACHE.glob("*.map"), key=lambda p: p.stat().st_mtime)
            total = sum(p.stat().st_size for p in files)
            for old in files:
                if total <= LIMIT:
                    break
                total -= old.stat().st_size
                old.unlink()
    except OSError:
        pass  # Read-only installs can still display the downloaded image.
    return image


def historical(version, refresh, asset=None):
    return image_for(f"https://fortnite.gg/img/maps/{asset or version + '.webp'}", refresh), version


def fallback(lang):
    response = requests.get("https://fortnite-api.com/v1/map", params={"language": lang}, timeout=12)
    response.raise_for_status()
    return image_for(response.json()["data"]["images"]["blank"], refresh=True)
