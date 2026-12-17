"""Read-only catalog and player-stat endpoints for the desktop UI."""
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256
import io
import re
from threading import Lock
from time import monotonic
from uuid import uuid4

import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

from backend import ROOT, game_modes, game_weapons, player_stats
from backend.cosmetics import service as cards

TOURNAMENTS = "https://fnapi.osirion.gg/v1/tournaments"
REGIONS = {"NAC", "NAW", "EU", "BR", "ASIA", "ME", "OCE"}
_art_locks = {m["name"]: Lock() for m in game_modes.MODES}


def playlists():
    rows = game_modes.playlists()
    fresh = game_modes.new_ids([pid for row in rows for pid in row["ids"]], "en")
    return [{**row, "new": any(pid in fresh for pid in row["ids"])} for row in rows]


def mode_stats(code):
    if code not in {m["code"] for m in game_modes.MODES if m["code"]}:
        raise ValueError("Unknown mode.")
    return game_modes.stats(code)


def mode_island(raw):
    code = game_modes.normalize_code(raw)
    if not code:
        return {"error": "Enter a 12-digit island code, such as 1234-5678-9012."}
    try:
        metadata = game_modes.island(code)
    except LookupError:
        return {"error": "No island found with that code."}
    try:
        numbers = game_modes.stats(code)
    except (requests.RequestException, ValueError):
        numbers = None
    return {"code": code, "title": metadata.get("title") or code, "creator": metadata.get("creatorCode"),
            "stats": numbers}


def mode_art(name):
    mode = next((row for row in game_modes.MODES if row["name"] == name), None)
    if not mode:
        raise KeyError(name)
    with _art_locks[name]:
        path = game_modes.image_path(mode)
        if not path:
            try:
                art = game_modes.fetch_art(mode)
            except (requests.RequestException, ValueError, KeyError, OSError):
                art = game_modes.cached_art(mode)
            path = art[0] if art else None
        if not path:
            raise KeyError(name)
        with Image.open(path) as image:
            image.thumbnail((640, 640))
            output = io.BytesIO()
            image.convert("RGB").save(output, "JPEG", quality=86)
            return output.getvalue()


def weapons():
    items, source, _ = game_weapons.load()
    return {"source": source, "groups": game_weapons.group(items), "categories": game_weapons.CATEGORIES}


def tournament_sessions(items, region, now):
    groups = {}
    known = REGIONS | {"NAE", "ONSITE"}
    wanted = {"NAE", "NAC"} if region == "NAC" else {region}
    for event in items:
        display = event.get("displayData") or {}
        meta = event.get("metadata") or {}
        title = display.get("longFormatTitle") or display.get("titleLine1") or event.get("eventId", "Tournament")
        platforms = set(event.get("platforms") or [])
        for window in event.get("eventWindows") or []:
            try:
                begin, end = (datetime.fromisoformat(window[k].replace("Z", "+00:00")) for k in ("beginTime", "endTime"))
                if end <= now:
                    continue
            except (KeyError, TypeError, ValueError):
                continue
            window_id = window.get("eventWindowId", "")
            tags = set(window_id.upper().split("_")) & known
            if tags and not tags & wanted:
                continue
            window_round = re.search(r"Round(\d+)", window_id, re.I)
            round_name = f"Round {window_round[1]}" if window_round else ""
            key = (title, begin.isoformat(), round_name)
            row = groups.setdefault(key, {"title": title, "begin": begin.isoformat(), "end": end.isoformat(),
                                          "id": sha256(repr(key).encode()).hexdigest()[:20], "round": round_name,
                                          "type": meta.get("tournamentType") or "",
                                          "level": meta.get("minimumAccountLevel"),
                                          "mobile": bool(platforms) and platforms <= {"IOS", "Android"},
                                          "image": display.get("playlistTileImage") or display.get("tournamentViewBackgroundImage"),
                                          "description": display.get("detailsDescription") or "", "windows": []})
            row["end"] = max(row["end"], end.isoformat())
            mode = "Zero Build" if "nobuild" in (window.get("playlistId") or "").lower() else "Build"
            rules = window.get("scoreLocations") or []
            main = next((rule for rule in rules if rule.get("isMain")), rules[0] if rules else {})
            playlist = window.get("playlistId") or ""
            match = re.search(r"solo|duo|trio|squad", playlist, re.I)
            team = {"solo": "Solo", "duo": "Duos", "trio": "Trios", "squad": "Squads"}.get(match[0].lower()) if match else None
            rewards = []
            for table in main.get("payoutTables") or []:
                for rank in table.get("ranks") or []:
                    for payout in rank.get("payouts") or []:
                        rewards.append({"kind": payout.get("rewardType"), "value": payout.get("value"),
                                        "quantity": payout.get("quantity"), "threshold": rank.get("threshold"),
                                        "criterion": table.get("scoringType")})
            win, elim = None, None
            for rule in main.get("scoringRules") or []:
                tiers = rule.get("rewardTiers") or []
                if tiers and rule.get("trackedStat") == "PLACEMENT_STAT_INDEX":
                    win = sum(tier.get("pointsEarned") or 0 for tier in tiers)
                if tiers and rule.get("trackedStat") == "TEAM_ELIMS_STAT_INDEX":
                    amounts = {tier.get("pointsEarned") for tier in tiers}
                    elim = next(iter(amounts)) if len(amounts) == 1 else None
            row["windows"].append({"id": window_id, "mode": mode, "matches": window.get("matchCap"),
                                     "team": team, "win": win, "elim": elim,
                                     "standing": bool(main.get("leaderboardEventId") and main.get("leaderboardEventWindowId")),
                                     "_event": main.get("leaderboardEventId"),
                                     "_window": main.get("leaderboardEventWindowId"),
                                     "rewards": rewards[:60]})
    return sorted(groups.values(), key=lambda row: (row["begin"], row["title"]))


@lru_cache(maxsize=14)
def _tournaments(region, period):
    if region not in REGIONS:
        raise ValueError("Unknown region.")
    response = requests.get(TOURNAMENTS, params={"region": region}, timeout=15)
    response.raise_for_status()
    return tournament_sessions(response.json().get("tournaments") or [], region, datetime.now(timezone.utc))


def tournaments(region):
    return _tournaments(region, monotonic() // 300)


def tournament_result(region, session):
    row = next((row for row in tournaments(region) if row["id"] == session), None)
    if row is None:
        raise ValueError("This session is no longer in the schedule.")
    return row


def leaderboard(region, session, window_id):
    row = tournament_result(region, session)
    if datetime.fromisoformat(row["begin"]) > datetime.now(timezone.utc):
        raise ValueError("Standings open once the session starts.")
    window = next((w for w in row["windows"] if w["id"] == window_id and w["standing"]), None)
    if not window:
        raise ValueError("No standings for this session.")
    response = requests.get(TOURNAMENTS + "/leaderboard", timeout=12, params={
        "leaderboardEventId": window["_event"], "leaderboardEventWindowId": window["_window"]})
    response.raise_for_status()
    data = response.json().get("leaderboard") or {}
    return {"updated": data.get("updatedAt"), "entries": [
        {"rank": row.get("rank"), "points": row.get("pointsEarned"),
         "names": [player.get("username") or "Unknown" for player in row.get("players") or []]}
        for row in (data.get("entries") or [])[:100]]}


@lru_cache(maxsize=48)
def tournament_rewards(region, session):
    row = tournament_result(region, session)
    ids = sorted({r["value"].partition(":")[2].lower() for w in row["windows"] for r in w["rewards"]
                  if r["kind"] == "game" and isinstance(r["value"], str) and ":" in r["value"]
                  and not r["value"].startswith("CosmeticVariantToken:")})
    result = {}
    for i in range(0, len(ids), 40):
        try:
            response = requests.get("https://fortnite-api.com/v2/cosmetics/br/search/ids", timeout=8,
                                    params=[("id", item) for item in ids[i:i + 40]])
            response.raise_for_status()
            for item in response.json().get("data") or []:
                images = item.get("images") or {}
                result[item["id"].lower()] = {"name": item.get("name"), "icon": images.get("smallIcon") or images.get("icon")}
        except (requests.RequestException, ValueError, KeyError):
            continue
    return result


def tournament_card(region, session):
    row = tournament_result(region, session)
    size = (1600, 900)
    canvas = Image.new("RGB", size, "#24334e")
    if (row.get("image") or "").startswith("https://"):
        try:
            response = requests.get(row["image"], timeout=8)
            response.raise_for_status()
            with Image.open(io.BytesIO(response.content)) as image:
                canvas = ImageOps.fit(image.convert("RGB"), size, method=Image.Resampling.LANCZOS)
        except (requests.RequestException, OSError):
            pass
    shade = Image.new("RGBA", (size[0], 1))
    shade.putdata([(10, 12, 22, max(110, 240 - x // 11)) for x in range(size[0])])
    canvas = Image.alpha_composite(canvas.convert("RGBA"), shade.resize(size))
    draw = ImageDraw.Draw(canvas)
    def face(name, px):
        return ImageFont.truetype(str(ROOT / "fonts" / name), px)
    headline = "BurbankBigRegular-BlackItalic.otf"
    body = "BurbankBigCondensed-Black.otf"
    title = row["title"].upper()
    px = 116
    while px > 38 and face(headline, px).getlength(title) > 1410:
        px -= 4
    draw.text((80, 120), f"FORTNITE TOURNAMENT  ·  {region}", font=face(body, 44), fill="#b2ccfa")
    draw.text((80, 230), title, font=face(headline, px), fill="white")
    start, end = [datetime.fromisoformat(row[k]).astimezone() for k in ("begin", "end")]
    when = f"{start:%b %d, %Y  ·  %H:%M} – {end:%H:%M %Z}"
    draw.text((80, 395), when, font=face(body, 58), fill="white")
    modes = " + ".join(dict.fromkeys(w["mode"] for w in row["windows"]))
    draw.text((80, 500), " · ".join(filter(None, (row["round"], modes))), font=face(body, 44), fill="#b2ccfa")
    cash = [r["quantity"] for w in row["windows"] for r in w["rewards"]
            if r["kind"] == "ecomm" and r["value"] == "USD" and isinstance(r["quantity"], (int, float))]
    if cash:
        draw.text((80, 640), f"${max(cash):,} TOP PRIZE", font=face(headline, 72), fill="#b1edc8")
    else:
        rewards = tournament_rewards(region, session)
        names = list(dict.fromkeys(item["name"] for item in rewards.values() if item["name"]))
        if names:
            draw.text((80, 620), "COSMETIC REWARDS", font=face(body, 42), fill="#b2ccfa")
            line = " · ".join(names[:4])
            prize_font = face(body, 46)
            while line and prize_font.getlength(line) > 1400:
                line = line[:-1]
            draw.text((80, 680), line.rstrip(), font=prize_font, fill="white")
    draw.text((1500, 835), "FNLeak", font=face(body, 38), fill="white", anchor="ra")
    folder = ROOT / "merged" / "tournaments"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{region}-{row['id']}.jpg"
    temp = folder / f".{uuid4().hex}.tmp"
    try:
        canvas.convert("RGB").save(temp, "JPEG", quality=92)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return {"token": cards.register(path), "text": f"{row['title']} · {region}\n{when}\n#Fortnite #FNLeak"}


def stats(data):
    name = str(data.get("name", "")).strip()
    account = data.get("account", "epic")
    key = str(data.get("key", "")).strip()
    if not name or len(name) > 64 or account not in {"epic", "psn", "xbl"} or not key or len(key) > 256:
        raise ValueError("Enter a player name and a Fortnite-API key.")
    result = player_stats.fetch_stats(name, account, key)
    if data.get("image"):
        folder = ROOT / "merged" / "stats"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"stats-{uuid4().hex[:12]}.jpg"
        player_stats.generate_stats_image(result, str(ROOT / "fonts" / "Burbank Small Black.otf"), str(path),
                                          dimension=data.get("format", "rectangle") if data.get("format") in {"square", "vertical"} else "rectangle")
        result["image"] = cards.register(path)
    return result
