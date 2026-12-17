"""Map metadata and bounded, same-origin image responses."""
from functools import lru_cache
from hashlib import sha256
import io
from collections import OrderedDict
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

import requests

from . import data
from .render import project

_images = OrderedDict()
_lock = Lock()


@lru_cache(maxsize=2)
def _archive(bucket):
    previous = data.cached_archive()
    try:
        discovered = data.discover_archive(previous)
        data.save_versions(discovered)
        return discovered
    except (requests.RequestException, ValueError, TypeError):
        return data.read_versions(previous)


def archive():
    return [dict(chapter=c, season=s, version=v, patches=list(files))
            for (c, s), (v, files) in _archive(monotonic() // 900).items()]


@lru_cache(maxsize=3)
def _catalog(bucket):
    return data.catalog("en")


def _safe_image(url):
    host = urlsplit(url)
    if host.scheme != "https" or not host.hostname:
        raise ValueError("Map image unavailable.")
    return url


def _encode(image, key, title, version, points, modes):
    out = io.BytesIO()
    image.save(out, "WEBP", quality=90)
    content = out.getvalue()
    token = sha256(key.encode() + content).hexdigest()[:32]
    with _lock:
        _images[token] = content
        _images.move_to_end(token)
        while len(_images) > 4:
            _images.popitem(last=False)
    return {"image": "/api/maps/image/" + token, "title": title, "version": version,
            "points": points, "modes": modes}


def image(token):
    with _lock:
        return _images[token]


def view(mode="Battle Royale", version="", refresh=False):
    if version:
        entry = next(((c, s, files[version]) for (c, s), (_, files) in
                      _archive(monotonic() // 900).items() if version in files), None)
        if not entry:
            raise ValueError("Unknown map version.")
        chapter, season, asset = entry
        image, _ = data.historical(version, refresh, asset=asset)
        return _encode(image, version, chapter + " · " + season, version, [], [])
    modes = {}
    try:
        if refresh:
            _catalog.cache_clear()
        modes = _catalog(monotonic() // 900)
        meta = modes.get(mode) or {}
        url = _safe_image(meta.get("minimapUrl") or "")
        image = data.image_for(url, refresh)
        version = next((part for part in urlsplit(url).path.split("/")
                        if part.replace(".", "").isdigit() and "." in part), "")
        points = project(meta)
    except (requests.RequestException, KeyError, ValueError, OSError):
        if mode != "Battle Royale":
            raise
        image = data.fallback("en")
        points = []
    return _encode(image, mode, mode, version, points, list(modes) or ["Battle Royale"])
