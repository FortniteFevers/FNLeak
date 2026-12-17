import logging
from hashlib import sha256
from functools import lru_cache

from backend import ROOT
from . import extras
import re
from datetime import date, datetime, timezone

import requests
from .news import fetch_news

FN = "https://fortnite-api.com/v2/"
OS = "https://fnapi.osirion.gg/v1/"


def read(url, **params):
    r = requests.get(url, params=params, timeout=10)
    r.raise_for_status()
    return r.json()


def season():
    s = read(OS + "season-passes/battle-pass", lang="en")["seasonPass"]
    return {"name": s["seasonName"], "start": s.get("seasonStart"), "end": (s.get("streamedContent") or {}).get(
        "seasonEndDateTime") or s.get("seasonEnd")}


def notice_text(notices):
    grouped = {}
    for notice in notices:
        if notice.get("hidden"):
            continue
        title = " ".join((notice.get("title") or "").split())
        body = " ".join((notice.get("body") or "").split())
        message = body or title
        if message:
            text, titles = grouped.setdefault(message.casefold(), (message, set()))
            if body and title and title.casefold() != text.casefold():
                titles.add(title)
    return "\n".join(f"{next(iter(titles))}: {text}" if len(titles) == 1 else text
                     for text, titles in grouped.values())


def art():
    game = read("https://fortnitecontent-website-prod07.ol.epicgames.com/content/api/pages/fortnite-game")
    rows = game["seasoninformation"]["season_info"]["seasons"]
    event = game.get("lockerseasonalfilter") or {}
    now = datetime.now(timezone.utc).isoformat()
    active = event.get("startDate", "") <= now <= event.get("endDate", "9999")
    notices = ((game.get("emergencynoticev2") or {}).get("emergencynotices") or {}).get("emergencynotices") or []
    notice = notice_text(notices)
    return {"notice": notice, "event": event.get("displayName") if active else None,
            "images": {s["season_display_id"].split("_")[-1]: s.get("season_lobbybackground_url")
                       or s.get("season_tile_url") for s in rows if s.get("season_display_id")}}


def cosmetics():
    d = read(FN + "cosmetics/new")["data"]
    version = re.search(r"\d+\.\d+", d["build"])
    return {"detail": extras.type_line(d["items"]["br"]), "count": len(d["items"]["br"]), "version": version.group() if version else None}


def shop():
    d = read(FN + "shop", responseFlags=4, language="en")["data"]
    day = d["date"][:10]
    seen, offers, returns, fresh = set(), [], [], []
    listings = {}
    for entry in d["entries"]:
        oid = entry.get("offerId") or entry.get("id")
        if oid and oid in seen:
            continue
        seen.add(oid)
        group = ((entry.get("layout") or {}).get("name") or "Other").strip().lower()
        if group == "other" or (entry.get("tracks") and not entry.get("brItems")
                                and ("jam track" in group or "music" in group)):
            continue
        items = [i for k in ("brItems", "cars", "instruments", "legoKits", "tracks")
                 for i in entry.get(k) or [] if i.get("id")]
        offer = {"offer": oid, "name": (entry.get("bundle") or {}).get("name")
                 or (items[0].get("name") if items else None),
                 "price": entry.get("finalPrice"), "regular": entry.get("regularPrice"),
                 "out": entry.get("outDate"), "items": [
                     {"rarity": (i.get("series") or {}).get("value")
                      or (i.get("rarity") or {}).get("displayValue")} for i in items]}
        offers.append(offer)
        for it in items:
            listings[it["id"]] = {"price": offer["price"], "out": offer["out"],
                                   "bundle": offer["name"] if len(items) > 1 else ""}
        if (entry.get("inDate") or "")[:10] != day or not items or not all("shopHistory" in i for i in items):
            continue
        past = [v[:10] for i in items for v in i["shopHistory"] or [] if v[:10] < day]
        if not past:
            fresh.append((offer, None))
        else:
            returns.append((offer, (date.fromisoformat(day) - date.fromisoformat(max(past))).days))
    layout = {"sections": [{"name": "Shop", "items": offers}], "date": day}
    prices = ROOT / "cache" / "dash_prices.json"
    return {"date": day, "listings": listings, "offers": len(offers), "prices": extras.price_line(layout),
            "returns": sorted([(gap, it["name"] or "Item") for it, gap in returns], reverse=True),
            "fresh": len(fresh), "rarities": extras.rarity_line(fresh),
            "leaving": len(extras.leaving(layout)), "moves": extras.price_moves(layout, str(prices))}


def modes():
    data = extras.modes_now()
    start = data["season_start"]
    return {"names": data["names"], "start": start.isoformat() if start else None}


def keys():
    try:
        d = read(OS + "aes")
        rows = d["dynamicPaks"]
    except (requests.RequestException, KeyError, ValueError):
        d = read(FN + "aes")["data"]
        rows = d["dynamicKeys"]
    groups = {}
    for row in rows:
        name = re.match(r"pakchunk\d+", row.get("name") or row.get("pakFilename") or "")
        if not name:
            continue
        guid = row.get("guid") or row.get("pakGuid") or name[0]
        group = groups.setdefault(guid, {"name": name[0], "key": None, "files": 0})
        group["files"] += int(row.get("fileCount") or 0)
        group["key"] = row.get("aesKey") or row.get("key") or group["key"]
    version = re.search(r"\d+\.\d+", d.get("version") or d.get("build") or "")
    return {"version": version[0] if version else "", "main": d["mainKey"], "paks": sorted(groups.values(), key=lambda g: int(g["name"][8:]))}


def status():
    d = read("https://status.epicgames.com/api/v2/summary.json")
    group = next(c for c in d["components"] if c["group"] and c["name"] == "Fortnite")
    services = [{"name": c["name"], "status": c["status"]} for c in d["components"]
                if c.get("group_id") == group["id"] and c["name"] != "Website"]
    if not services:
        raise ValueError("No Fortnite services")
    groups = [c for c in d["components"] if c.get("group") and c["name"] in ("LEGO Fortnite", "Fortnite Festival")]
    services.extend({"name": c["name"], "status": c["status"]} for c in groups)
    ids = {group["id"], *(c["id"] for c in groups)}
    ids.update(c["id"] for c in d["components"] if c.get("group_id") in ids)
    notes = [i["name"] for i in d["incidents"] + d.get("scheduled_maintenances", [])
             if i["status"] not in ("resolved", "postmortem", "completed")
             and any(c["id"] in ids for c in i.get("components") or [])]
    return {"services": services, "note": " · ".join(notes) or "No incidents"}


def news():
    rows = fetch_news("en", lambda msg, **kw: logging.warning(msg))
    if not rows:
        raise ValueError("News unavailable")
    for row in rows:
        url = row.get("url")
        if url and url.startswith("https://"):
            row["url"] = "/covers/" + sha256(url.encode()).hexdigest()
            covers[row["url"]] = url
    return rows


covers = {}


@lru_cache(maxsize=16)
def cover(url):
    r = requests.get(url, timeout=10)
    r.raise_for_status()
    kind = r.headers.get("Content-Type", "").split(";")[0]
    if kind not in {"image/jpeg", "image/png", "image/webp", "image/avif"}:
        raise ValueError("Invalid news image")
    return kind, r.content


SOURCES = {f.__name__: f for f in (season, art, cosmetics, shop, keys, status, news, modes)}
