"""Local opt-in change detection while FNLeak is running."""
from datetime import datetime, timezone
import logging
from threading import Event, Lock, Thread
from time import time

from backend import epic
from backend.dashboard import service as dash
from backend.cosmetics.service import twitter
from backend.explore import tournaments
from backend.shop import render

_lock = Lock()
_active = {}
_state = {}
_feed = []


def source(name, options):
    if name == "Fortnite changes":
        return {row["id"]: row["source"] + ": " + row["title"] for row in epic.changes()["events"]}
    if name == "News":
        return {row["title"] + row["body"]: row["title"] for row in dash.news()}
    if name == "Decrypted paks":
        return {row["name"]+":"+row["key"]: row["name"] for row in dash.keys()["paks"] if row["key"]}
    if name == "Tournaments":
        return {row["title"]+row["begin"]: row["title"] for row in tournaments(options.get("region", "NAC"))}
    layout = render.preview_layout()
    if not layout:
        raise RuntimeError("Shop unavailable.")
    day = layout["date"]
    if name == "Shop changes":
        return {day+str(item.get("offer") or item["name"]): item["name"]
                for section in layout["sections"] for item in section["items"]}
    kind = {"New shop items": "new", "Rare returns": "returns", "Leaving shop": "leaving"}[name]
    return {day+str(item.get("offer") or item["name"]): item["name"]
            for item, _ in render.special_items("", kind, 360, layout)}


NAMES = ("Fortnite changes", "Shop changes", "New shop items", "Rare returns", "Leaving shop", "Decrypted paks", "Tournaments", "News")


def snapshot():
    with _lock:
        return {"names": NAMES, "states": {key: row.copy() for key, row in _state.items()},
                "feed": list(_feed), "canPost": twitter.ready}


def run(name, stop, interval, options):
    known = None
    try:
        while not stop.is_set():
            with _lock:
                _state[name].update(status="Checking", next=None)
            try:
                items = source(name, options)
                if stop.is_set():
                    break
                new = [value for key, value in items.items() if known is not None and key not in known]
                known = set(items)
                if new:
                    text = (name+" · "+", ".join(new))[:245]+" #Fortnite #FNLeak"
                    entry = {"name": name, "time": datetime.now(timezone.utc).isoformat(), "text": text,
                             "posted": False}
                    if options.get("post") and not stop.is_set():
                        try:
                            twitter.tweet(text)
                            entry["posted"] = True
                        except Exception:
                            entry["error"] = "X did not accept the post."
                    with _lock:
                        _feed.insert(0, entry)
                        del _feed[50:]
                details = {"status": "Watching", "checked": time()}
            except Exception:
                logging.warning("Monitor check failed: %s", name)
                details = {"status": "Check failed; will retry"}
            with _lock:
                _state[name].update(**details, next=time()+interval)
            stop.wait(interval)
    finally:
        with _lock:
            _state[name].update(status="Stopped", next=None)
            _active.pop(name, None)


def command(action, data):
    name = data.get("name")
    if name not in NAMES:
        raise ValueError("Choose a monitor.")
    with _lock:
        if action == "stop":
            if name in _active:
                _active[name].set()
                _state[name]["status"] = "Stopping"
            return {}
        if action != "start":
            raise ValueError("Unknown monitor action.")
        if name in _active:
            return {}
        if data.get("post") and not twitter.ready:
            raise ValueError("Configure X credentials before enabling posting.")
        interval = max(60, min(3600, int(data.get("interval", 120))))
        stop = _active[name] = Event()
        _state[name] = {"status": "Starting", "interval": interval, "post": bool(data.get("post"))}
        Thread(target=run, args=(name, stop, interval, data), daemon=True).start()
    return {}
