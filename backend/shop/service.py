"""Local API for live shop views, dated archives and rendered exports."""
from collections import OrderedDict
from datetime import date
from functools import lru_cache
from hashlib import sha256
import io
import json
import logging
import os
import subprocess
import sys
import threading
from urllib.parse import urlsplit
from uuid import uuid4

from PIL import Image

from backend import ROOT
from backend.cosmetics import service as cosmetics
from backend.dashboard.service import covers
from . import render
from .backgrounds import apply_backgrounds

MERGED = ROOT / "merged"
lock = threading.Lock()
job = {"state": "idle"}
_art_urls = OrderedDict()
_art_lock = threading.Lock()


def trim_offer_art(image):
    image = image.convert("RGBA")
    bounds = image.getchannel("A").point(lambda value: 255 if value >= 18 else 0).getbbox()
    if bounds:
        image = image.crop(bounds)
    image.thumbnail((1440, 900), Image.Resampling.LANCZOS)
    return image


@lru_cache(maxsize=32)
def _tile_art(url):
    cache = ROOT / "cache"
    file = cache / os.path.basename(render._cache_path(url))
    image = render._download_image(url, str(file), write_cache=False)
    if image is None:
        raise KeyError("Shop art unavailable")
    buf = io.BytesIO()
    trim_offer_art(image).save(buf, "WEBP", quality=90)
    return buf.getvalue()


def tile_art(token):
    with _art_lock:
        url = _art_urls[token]
    return _tile_art(url)


def tile_art_url(item):
    url = item.get("img")
    if not isinstance(url, str):
        return None
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc.lower() != "fortnite-api.com":
        return None
    token = sha256(url.encode()).hexdigest()[:32]
    with _art_lock:
        _art_urls[token] = url
        _art_urls.move_to_end(token)
        if len(_art_urls) > 512:
            _art_urls.popitem(last=False)
    return "/api/shop/art/" + token


def tracks():
    items = render.fetch_jam_tracks()
    for item in items:
        url = item.get("albumArt")
        if url and url.startswith("https://"):
            path = "/covers/" + sha256(url.encode()).hexdigest()
            covers[path] = url
            item["albumArt"] = path
    return items


def folder(day):
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError("Invalid shop date.")
    return MERGED / day


def archives():
    return sorted((p.name for p in MERGED.glob("????-??-??")
                   if (p / "shop_layout.json").is_file()), reverse=True)


def view(day):
    path = folder(day) if day else None
    layout = render.load_layout(str(path)) if path else render.preview_layout()
    if not layout:
        raise ValueError("Shop data unavailable.")
    apply_backgrounds(layout)
    for section in layout.get("sections", []):
        for item in section["items"]:
            if art := tile_art_url(item):
                item["tileArt"] = art
    sections = {}
    if path and (path / "shop_meta.json").exists():
        for name, meta in json.loads((path / "shop_meta.json").read_text()).items():
            file = path / name
            if file.parent == path and file.is_file():
                sections[meta["label"]] = {**meta, "token": cosmetics.register(file)}
    return {**layout, "exports": sections}


def open_path(path):
    if sys.platform == "win32":
        os.startfile(str(path))
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def run(force):
    global job
    job_id = job["id"]
    def progress(frac, stage):
        global job
        job = {"id": job_id, "state": "running", "progress": frac, "stage": stage}
    try:
        day = render.generate_shop(progress, force=force)
        job = {"id": job_id, "state": "complete", "date": day}
    except Exception:
        logging.exception("Shop generation failed")
        job = {"id": job_id, "state": "error", "stage": "Could not generate the shop. Try again."}
    finally:
        lock.release()


def command(action, data):
    global job
    day = data.get("date", "")
    path = folder(day) if day else MERGED
    if action == "unwatch":
        cosmetics.wishlist.remove(data["id"])
        return {}
    if action == "watch" and day:
        layout = render.load_layout(str(path)) or {}
        for section in layout.get("sections", []):
            for offer in section["items"]:
                for item in offer["items"]:
                    if item["id"] == data["id"]:
                        return {"watched": cosmetics.wishlist.toggle(item)}
        raise ValueError("Item is not in this shop.")
    if action == "open":
        path.mkdir(parents=True, exist_ok=True)
        open_path(path)
        return {}
    if action == "generate":
        if not lock.acquire(blocking=False):
            return job
        job = {"id": uuid4().hex, "state": "running", "progress": 0, "stage": "Fetching shop"}
        threading.Thread(target=run, args=(bool(data.get("force")),), daemon=True).start()
        return job
    if action != "export" or not day:
        raise ValueError("Generate or load a saved shop first.")
    if job["state"] == "running":
        raise ValueError("Wait for shop generation to finish.")
    kind = data["kind"]
    days = max(1, min(3650, int(data.get("days", 360))))
    code = str(data.get("code", ""))[:32]
    layout = render.load_layout(str(path))
    if not layout:
        raise ValueError("Shop archive is unavailable.")
    if kind in {"columns", "stacked"}:
        if kind == "columns":
            render.ensure_art([item for s in layout["sections"] for item in s["items"]])
            image = render.build_columns_image(str(path), max(2, min(8, int(data.get("columns", 6)))))
        else:
            tokens = [m["token"] for m in view(day)["exports"].values()]
            if not tokens:
                raise ValueError("No section images to merge.")
            def size(token):
                with Image.open(cosmetics.files[token]) as img:
                    return img.size
            sizes = [size(token) for token in tokens]
            width = min(1800, max(w for w, _ in sizes))
            height_ratio = sum(h / w for w, h in sizes)
            width = max(1, min(width, int(18000 / height_ratio)))
            heights = [max(1, round(h * width / w)) for w, h in sizes]
            image = Image.new("RGB", (width, sum(heights)))
            y = 0
            for token, height in zip(tokens, heights):
                with Image.open(cosmetics.files[token]) as img:
                    image.paste(img.resize((width, height), Image.Resampling.LANCZOS), (0, y))
                y += height
        text = render.shop_post_text(str(path), code)
    elif kind in {"new", "returns", "leaving"}:
        items = render.special_items(str(path), kind, days, layout)
        render.ensure_art([item for item, _ in items])
        image = render.build_special_image(str(path), kind, days, code)
        text = render.special_post_text(str(path), kind, days, code)
    else:
        raise ValueError("Unknown export type.")
    quality = max(20, min(95, int(data.get("quality", 92))))
    output = path / f"{kind}.jpg"
    tmp = path / f".{uuid4().hex}.tmp"
    try:
        image.convert("RGB").save(tmp, "JPEG", quality=quality, optimize=True)
        tmp.replace(output)
    finally:
        tmp.unlink(missing_ok=True)
    return {"token": cosmetics.register(output), "text": text, "bytes": output.stat().st_size,
            "width": image.width, "height": image.height, "revision": output.stat().st_mtime_ns}
