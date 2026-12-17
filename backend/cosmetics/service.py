"""Local cosmetic sources, previews and cancellable batch rendering."""
import hashlib
import logging
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from urllib.parse import urlencode
import webbrowser

import requests

from backend import ROOT
from backend.rendering import cosmetic_tiles, image_gen, merger
from backend.twitter_client import TwitterClient
from . import wishlist

BASE = ROOT
ICONS = BASE / "icons"
twitter = TwitterClient(*(os.getenv("FNLEAK_X_" + field, "") for field in
                          ("API_KEY", "API_SECRET", "ACCESS_TOKEN", "ACCESS_SECRET")))
API = "https://fortnite-api.com/v2/cosmetics/"
catalog = {}
sources = {}
files = {}
locks = [threading.Lock() for _ in range(16)]
batch_lock = threading.Lock()
cancel = threading.Event()
job = {"state": "idle"}


def fetch(source):
    if source == "everything":
        for url, params in [(API+"br", {"language": "en"}),
                            ("https://prod.fn-api.cc/v1/cosmetics/br", {"lang": "en"})]:
            try:
                resp = requests.get(url, params=params, timeout=55, headers={"User-Agent": "FNLeak"})
                resp.raise_for_status()
                items = resp.json()["data"]
                if isinstance(items, list) and items:
                    return items, ""
            except (requests.RequestException, ValueError, KeyError):
                continue
        raise RuntimeError("Catalog unavailable")
    if source == "new":
        r = requests.get(API+"new", params={"language": "en"}, timeout=20)
        r.raise_for_status()
        body = r.json()["data"]
        version = re.search(r"Release-([\d.]+)", body.get("build", ""))
        return body["items"]["br"], version[1] if version else ""
    if not re.fullmatch(r"pakchunk\d{1,6}", source):
        raise ValueError("Invalid source")
    r = requests.get(API+"br/search/all", params={"dynamicPakId": source[8:], "language": "en"}, timeout=20)
    if r.status_code == 404:
        return [], ""
    r.raise_for_status()
    return r.json().get("data") or [], ""


def summary(it):
    kind, rarity = it.get("type") or {}, it.get("rarity") or {}
    return dict(id=it["id"], name=it.get("name") or "?", kind=kind.get("value") or "",
                type=kind.get("displayValue") or "", rarity=rarity.get("value") or "common",
                variants=bool(it.get("variants")),
                tier=rarity.get("displayValue") or "Common", added=it.get("added") or "",
                set=(it.get("set") or {}).get("value") or "")


def pool(source):
    with locks[hash(source) % len(locks)]:
        if source in sources and time.monotonic() - sources[source][0] < 900:
            return sources[source][1]
        items, patch = fetch(source)
        index = {it["id"]: it for it in items if it.get("id")}
        catalog.update(index)
        result = dict(items=[summary(it) for it in index.values()], patch=patch)
        sources[source] = (time.monotonic(), result)
        return result


def thumb(cid):
    it = catalog[cid]
    art = it.get("images") or {}
    return cosmetic_tiles.thumbnail(art.get("smallIcon") or art.get("icon") or art.get("featured"),
                                    (it.get("rarity") or {}).get("value"), bool(it.get("variants")))


def options(data):
    style = image_gen.CardStyle(data.get("style", "new"))
    return dict(icon_type=style, font_main="fonts/BurbankBigCondensed-Black.otf",
                font_side="fonts/OpenSans-Regular.ttf", watermark=str(data.get("watermark", ""))[:80],
                show_source=bool(data.get("showSource", True)))


def render(item, folder, config, featured, build=""):
    art = item.get("images") or {}
    url = (art.get("featured") if featured else None) or art.get("icon") or art.get("smallIcon")
    stem = re.sub(r"[^a-zA-Z0-9_-]", "_", item["id"])[:160]
    path = folder / (stem + ".png")
    if not path.is_file():
        temp = folder / (uuid.uuid4().hex + ".png")
        image_gen.generate_card(item, url or "", str(temp), **config, build=build)
        temp.replace(path)
    return register(path)


def register(path):
    token = hashlib.sha256(str(path).encode()).hexdigest()[:32]
    files[token] = path
    return token


def preview(data):
    item = catalog[data["id"]]
    config = options(data)
    featured = bool(data.get("featured"))
    key = hashlib.sha256(str((config, featured, item)).encode()).hexdigest()[:16]
    token = render(item, ICONS / "previews" / key, config, featured)
    styles = [o for v in item.get("variants") or [] for o in v.get("options") or [] if o.get("image")]
    return dict(token=token, description=item.get("description"), intro=item.get("introduction"),
                watched=wishlist.is_watched(item["id"]), canPost=twitter.ready,
                styles=[{"name": o.get("name"), "image": o["image"]} for o in styles])


def run_batch(items, config, featured, build, merge):
    folder = ICONS / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    try:
        for it in items:
            if cancel.is_set():
                break
            try:
                token = render(it, folder, config, featured, build)
                job["cards"].append({"id": it["id"], "token": token})
            except Exception:
                logging.exception("Card failed: %s", it["id"])
                job["failed"] += 1
            job["done"] += 1
        if merge and job["cards"] and not cancel.is_set():
            job["state"] = "merging"
            paths = sorted(str(files[c["token"]]) for c in job["cards"])
            target = BASE / "merged" / (folder.name + ".jpg")
            target.parent.mkdir(exist_ok=True)
            # Bound the composite size for large cards or catalog selections.
            width = 1793 if config["icon_type"] == "large" else 512
            scale = min(1, (48_000_000 / len(paths)) ** .5 / width)
            merger.merge_files(paths, str(target), card_scale=scale, cols=max(6, int(len(paths)**.5)))
            job["merged"] = register(target)
        job["state"] = ("stopped" if cancel.is_set() else "complete" if job["cards"] else "error")
        if job["state"] == "error":
            job["stage"] = "No cards were generated. Check the source and try again."
    except Exception:
        logging.exception("Batch failed")
        job["state"] = "error"
        job["stage"] = "Generation failed. Any completed cards are still available."
    finally:
        batch_lock.release()


def start(data):
    global job
    source = data["source"]
    group = sources[source][1]
    ids = list(dict.fromkeys(data["ids"]))
    if not ids or not set(ids).issubset({i["id"] for i in group["items"]}):
        raise ValueError("Invalid selection")
    config = options(data)
    build = group["patch"] if source == "new" else "" if source == "everything" else source
    if not batch_lock.acquire(blocking=False):
        raise ValueError("Generation already running")
    cancel.clear()
    job = dict(id=uuid.uuid4().hex, state="running", total=len(ids), done=0, failed=0, cards=[])
    threading.Thread(target=run_batch, args=([catalog[i] for i in ids], config,
                     bool(data.get("featured")), build, data.get("merge", True)), daemon=True).start()
    return job


def command(action, data):
    if action == "preview":
        return preview(data)
    if action == "generate":
        return start(data)
    if action == "watch":
        item = catalog[data["id"]]
        images = item.get("images") or {}
        entry = summary(item)
        entry.update(icon=images.get("smallIcon") or images.get("icon") or "", rarity=entry["tier"])
        return {"watched": wishlist.toggle(entry)}
    if action == "stop":
        if job.get("state") == "running" and (not data.get("id") or data["id"] == job.get("id")):
            cancel.set()
            job["stopping"] = True
    elif action in ("open", "open-batch"):
        ICONS.mkdir(exist_ok=True)
        if action == "open-batch":
            if data["id"] != job.get("id") or not job.get("cards"):
                raise ValueError("Results are no longer available.")
            target = files[job["cards"][0]["token"]].parent
        else:
            target = files[data["token"]] if data.get("token") else ICONS
        if sys.platform == "win32":
            os.startfile(str(target))
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(target)])
    elif action in ("compose", "post"):
        item = catalog[data["id"]]
        details = summary(item)
        text = (f"[FNLeak] {details['name']} ({details['type']})\nRarity: {details['tier']}\n"
                f"{item.get('description') or ''}\nSeason {(item.get('introduction') or {}).get('season', '?')}")
        if action == "post":
            path = files[data["token"]]
            if not twitter.ready or path.parent.parent != ICONS / "previews":
                raise ValueError("Posting unavailable")
            twitter.tweet_with_media(str(path), text)
        else:
            webbrowser.open("https://twitter.com/intent/tweet?" + urlencode({"text": text}))
    else:
        raise ValueError("Unknown action")
    return {"ok": True}
