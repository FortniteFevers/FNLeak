"""Allowlisted, normalized Epic Data reads. No raw tokens or account payloads."""
from datetime import datetime, timezone
from urllib.parse import quote

import requests
from backend.cosmetics import service as cosmetics

ACCOUNT = "https://account-public-service-prod.ol.epicgames.com/account/api/oauth"
FN = "https://fngw-mcp-gc-livefn.ol.epicgames.com/fortnite/api"
RANK = "https://fn-service-habanero-live-public.ogs.live.on.epicgames.com/api/v1/games/fortnite/"
ISLANDS = "https://fn-service-discovery-live-public.ogs.live.on.epicgames.com/api/v1/links/"
EVENTS = "https://events-public-service-live.ol.epicgames.com/api/v1/events/Fortnite/data/"
LINK_METADATA = "https://links-public-service-live.ol.epicgames.com/links/api/fn/mnemonic"
GAME = "https://fngw-svc-gc-livefn.ol.epicgames.com/api/"
REGIONS = ("NAC", "NAE", "NAW", "EU", "BR", "ASIA", "ME", "OCE")
TYPES = {
    "athenacharacter": "Outfits", "athenabackpack": "Back Blings", "athenapickaxe": "Pickaxes",
    "athenaglider": "Gliders", "athenadance": "Emotes", "athenaitemwrap": "Wraps",
    "athenaskydivecontrail": "Contrails", "athenamusicpack": "Music", "athenaloadingscreen": "Loading Screens",
    "athenapetcarrier": "Pets", "athenaspray": "Sprays", "athenaemoji": "Emoticons",
    "cosmeticshoes": "Kicks", "cosmeticmimosa": "Sidekicks", "homebasebannericon": "Banners",
}


def account(session):
    return quote(session.account_id, safe="")


def fields(row, *keys):
    return {key: row.get(key) for key in keys}


def _profile(session, profile_id):
    response = session.call("POST", f"{FN}/game/v2/profile/{account(session)}/client/QueryProfile",
                            params={"profileId": profile_id, "rvn": -1}, json={})
    response.raise_for_status()
    profile = next((row["profile"] for row in response.json().get("profileChanges", []) if row.get("profile")), None)
    if not profile:
        raise ValueError("Epic did not return a full profile.")
    return profile, (profile.get("stats") or {}).get("attributes") or {}


def owned(profile):
    result = {}
    for row in (profile.get("items") or {}).values():
        template = row.get("templateId") or ""
        kind, _, cosmetic_id = template.partition(":")
        category = TYPES.get(kind.lower())
        if not category or not cosmetic_id or not row.get("quantity", 1):
            continue
        meta = row.get("attributes") or {}
        result[template.lower()] = {"id": cosmetic_id, "template": template, "category": category,
                                    "favorite": meta.get("favorite") is True, "acquired": meta.get("creation_time")}
    return list(result.values())


def profile(session):
    obj, attributes = _profile(session, "athena")
    counts = {}
    for row in owned(obj):
        label = row["category"]
        counts[label] = counts.get(label, 0) + 1
    return {**fields(attributes, "level", "accountLevel", "xp"), "season": attributes.get("season_num"),
            "battlePass": attributes.get("book_purchased"), "created": obj.get("created"),
            "name": session.name, "locker": counts}


def locker(session, with_art=True):
    obj, _ = _profile(session, "athena")
    rows = owned(obj)
    enriched = False
    catalog = {}
    if with_art:
        try:
            public_index = cosmetics.pool("everything")
            catalog = {row["id"].lower(): cosmetics.catalog.get(row["id"], {}) for row in public_index["items"]}
            enriched = True
        except (requests.RequestException, RuntimeError, ValueError, KeyError):
            pass
    for row in rows:
        item = catalog.get(row["id"].lower()) or {}
        art = item.get("images") or {}
        rarity = item.get("rarity") or {}
        season = item.get("introduction") or {}
        try:
            era = int(season.get("backendValue"))
        except (TypeError, ValueError):
            era = None
        row.update(name=item.get("name") or row["id"], rarity=rarity.get("displayValue"), tier=rarity.get("value"),
                   icon=next((v for v in (art.get("smallIcon"), art.get("icon")) if isinstance(v, str) and v.startswith("https://")), None),
                   set=(item.get("set") or {}).get("value"), introduction=season.get("text"), era=era)
    return {"items": sorted(rows, key=lambda row: row["name"].casefold()), "catalogLoaded": enriched, "source": "Athena profile"}


def wallet(session):
    obj, attrs = _profile(session, "common_core")
    balance = sum(row["quantity"] for row in (obj.get("items") or {}).values()
                  if (row.get("templateId") or "").lower().startswith("currency:mtx")
                  and isinstance(row.get("quantity"), int))
    return {"recordedBalance": balance, "platform": attrs.get("current_mtx_platform")}


def _island_titles(session, rows):
    codes = list(dict.fromkeys(row["linkCode"] for row in rows if row.get("linkCode")))[:50]
    titles = {}
    if codes:
        status = getattr(session.trace, "status", None)
        try:
            response = session.call("POST", LINK_METADATA, json=[
                {"mnemonic": code, "type": "", "filter": False, "v": ""} for code in codes])
            if response.ok:
                for row in response.json():
                    titles[row.get("mnemonic")] = {"title": (row.get("metadata") or {}).get("title"),
                                                   "creator": row.get("creatorName")}
        except (requests.RequestException, ValueError, TypeError, AttributeError):
            pass
        finally:
            session.trace.status = status
    return [{"code": code, **titles.get(code, {})} for code in codes]


def read_preset(session, key, region="NAC", query=""):
    if not isinstance(key, str):
        raise ValueError("Choose an Epic Data request.")
    if key == "profile":
        return profile(session)
    if key == "locker":
        return locker(session, with_art=False)
    if key == "wallet":
        return wallet(session)
    if key == "platforms":
        root = ACCOUNT.removesuffix("oauth")
        return sorted({row["type"] for row in session.get_json(root + "public/account/" + account(session) + "/externalAuths")
                       if row.get("type")})
    if key == "ranked":
        return [fields(row, "trackguid", "rankingType", "currentDivision", "highestDivision", "promotionProgress")
                for row in session.get_json(RANK + "trackprogress/" + account(session))]
    if key == "tracks":
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        return [fields(row, "trackguid", "rankingType", "beginTime", "endTime")
                for row in session.get_json(RANK + "tracks/activeBy/" + now)]
    if key == "calendar":
        timeline = session.get_json(FN + "/calendar/v1/timeline")
        events = ((timeline.get("channels") or {}).get("client-events") or {}).get("states") or []
        return {"currentTime": timeline.get("currentTime"), "states": [
            {"validFrom": row.get("validFrom"), "season": fields(row.get("state") or {}, "seasonNumber", "seasonBegin", "seasonEnd"),
             "events": [fields(event, "eventType", "activeSince", "activeUntil") for event in row.get("activeEvents") or []]}
            for row in events]}
    if key == "hotfix":
        return [fields(row, "filename", "length", "uploaded", "hash256", "uniqueFilename")
                for row in session.get_json(FN + "/cloudstorage/system")]
    if key == "shop":
        shop = session.get_json(FN + "/storefront/v2/catalog")
        return {"expiration": shop.get("expiration"), "sections": [
            {"name": row.get("name"), "offers": len(row.get("catalogEntries") or [])}
            for row in shop.get("storefronts") or []]}
    if key in {"favorites", "history"}:
        data = session.get_json(ISLANDS + key + "/" + account(session), params={"limit": 50})
        return _island_titles(session, data.get("results") or [])
    if key == "island-search":
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 100:
            raise ValueError("Enter an island search term.")
        response = session.call("POST", GAME + "island-search/v1/search",
                                params={"accountId": session.account_id},
                                json={"namespace": "fortnite", "context": [], "locale": "en-US-POSIX",
                                      "search": query.strip(), "orderBy": "globalCCU", "page": 0,
                                      "ratingAuthority": "", "rating": ""})
        response.raise_for_status()
        return _island_titles(session, response.json().get("results") or [])
    if key in {"events", "past-events"}:
        if region not in REGIONS:
            raise ValueError("Select a valid tournament region.")
        data = session.get_json(EVENTS + account(session), params={"region": region, "showPastEvents": str(key == "past-events").lower()})
        return [fields(event, "eventId", "displayDataId", "beginTime", "endTime", "regions")
                for event in (data.get("events") or [])]
    raise ValueError("Unknown Epic Data request.")
