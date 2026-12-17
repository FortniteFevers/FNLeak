"""Local history of observed Fortnite changes, independent of account data."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from threading import Lock

import requests

from backend import ROOT
from backend.dashboard import service as dashboard

PATH = ROOT / "json" / "epic_changes.json"
_lock = Lock()
SOURCES = ("Hotfixes", "Event flags", "Keys", "Shop", "Status")
LIMIT = 500


def _load():
    try:
        return json.loads(PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"baselines": {}, "events": [], "sources": {}, "checked": None}


def _view(data):
    return {key: data[key] for key in ("events", "sources", "checked")}


def snapshot():
    with _lock:
        return _view(_load())


def _state(values, fields):
    return " · ".join(f"{label}: {values[key]}" for key, label in fields if values.get(key) is not None)


def _fetch(source, read):
    if source == "Keys":
        rows = dashboard.keys()["paks"]
        return {sha256((row["name"] + ":" + row["key"]).encode()).hexdigest(): (row["name"], "Key available")
                for row in rows if row.get("key")}
    if source == "Shop":
        shop = dashboard.shop()
        return {"rotation": ("Item Shop rotation", f'{shop["date"]} · {shop["offers"]} offers')}
    if source == "Status":
        status = dashboard.status()
        return {**{f'service:{row["name"]}': (row["name"], row["status"].replace("_", " "))
                   for row in status["services"]},
                "incidents": ("Fortnite incidents", status["note"])}
    if source == "Hotfixes":
        return {row["filename"]: (row["filename"], _state(row, (("length", "Bytes"), ("hash256", "SHA-256"),
                                                                  ("uploaded", "Uploaded"))))
                for row in read("hotfix") if row.get("filename")}
    events = {}
    for state in read("calendar")["states"]:
        for row in state["events"]:
            if row.get("eventType"):
                key = json.dumps((row["eventType"], row.get("activeSince")))
                events[key] = (row["eventType"], _state(row, (("activeSince", "Starts"), ("activeUntil", "Ends"))))
    return events


def _collect(source, read):
    if read is None and source in ("Hotfixes", "Event flags"):
        return None, "Sign in to check"
    try:
        return _fetch(source, read), ""
    except requests.HTTPError as exc:
        code = exc.response.status_code if exc.response is not None else None
        return None, "Not authorized for this source" if code in (401, 403) else "Source unavailable"
    except (requests.RequestException, ValueError, KeyError, TypeError, StopIteration):
        return None, "Source unavailable"


def _diff(source, before, after, stamp):
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key), after.get(key)
        if old == new or (old and new and tuple(old) == tuple(new)):
            continue
        # Changes in key provider coverage do not establish that a key was revoked.
        if source == "Keys" and new is None:
            continue
        title, _ = new or old
        yield {"id": sha256(json.dumps([stamp, source, key]).encode()).hexdigest(),
               "source": source, "title": title, "time": stamp,
               "kind": "Changed" if old and new else "Added" if new else "Removed",
               "before": old[1] if old else None, "after": new[1] if new else None}


def check(read=None):
    # The monitor and manual checks share a baseline, so serialize writes and reads.
    with _lock, ThreadPoolExecutor(max_workers=len(SOURCES)) as pool:
        data = _load()
        fresh = pool.map(lambda source: _collect(source, read), SOURCES)
        stamp = datetime.now(timezone.utc).isoformat()
        events = []
        for source, (rows, error) in zip(SOURCES, fresh):
            previous = data["baselines"].get(source)
            data["sources"][source] = {"status": error or "Current", "count": len(rows) if rows is not None else
                                       len(previous) if previous is not None else None}
            if rows is None:
                continue
            if previous is not None:
                events.extend(_diff(source, previous, rows, stamp))
            data["baselines"][source] = ({**(previous or {}), **rows} if source == "Keys" else rows)
        data["checked"] = stamp
        data["events"] = (events + data["events"])[:LIMIT]
        PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(PATH)
        return _view(data)
