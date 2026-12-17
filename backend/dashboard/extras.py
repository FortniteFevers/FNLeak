"""Small facts for the dashboard: what leaves the shop, price ranges, modes, build age.

Everything here is a plain function over data the dashboard already has (the shop
layout, the cosmetics list). Only modes_now() makes a request (FN Api, a community service; the dashboard hides
the mode pills when it fails). Price moves are worked out from the shop the dashboard
already loads, with a small daily snapshot kept in cache/."""
import json
import os
from datetime import datetime, timedelta, timezone

FNAPI = "https://prod.fn-api.cc/v1"
_RARITIES = ("Mythic", "Legendary", "Epic", "Rare", "Uncommon", "Common")
TILE_KEYS = ("new", "offers", "returns", "fresh", "leaving", "changes", "locked")
DEFAULT_TILES = ["new", "offers", "returns", "fresh"]


def _when(text):
    try:
        return datetime.fromisoformat((text or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def offers(layout: dict) -> list:
    """Every real offer of the layout (the 'Other' section is not part of the shop)."""
    return [it for s in (layout or {}).get("sections", [])
            if s.get("name", "").strip().lower() != "other" for it in s.get("items", [])]


def leaving(layout: dict) -> list:
    """Offers that leave at the next reset (00:00 UTC), most expensive first."""
    try:
        day = datetime.strptime(layout.get("date") or "", "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return []
    reset = day + timedelta(days=1)
    out, seen = [], set()
    for it in offers(layout):
        end = _when(it.get("out"))
        key = it.get("offer") or id(it)
        if end is None or end > reset or key in seen:
            continue
        seen.add(key)
        out.append(it)
    out.sort(key=lambda it: (-(it.get("price") or 0), (it.get("name") or "").casefold()))
    return out


def price_line(layout: dict) -> str:
    """'12 on sale · 100 to 4,000' (V-Bucks), or '' when there are no prices."""
    prices = [it.get("price") or 0 for it in offers(layout)]
    prices = [p for p in prices if p > 0]
    sale = sum(1 for it in offers(layout) if (it.get("regular") or 0) > (it.get("price") or 0) > 0)
    parts = []
    if sale:
        parts.append(f"{sale} on sale")
    if prices:
        parts.append(f"{min(prices):,} to {max(prices):,}")
    return " · ".join(parts)


def longest_line(returns: list) -> str:
    """'Longest: Black Knight, 1,200 days' from special_items(...)[(item, days)]."""
    best = max((r for r in returns if r[1]), key=lambda r: r[1], default=None)
    if not best:
        return ""
    return f"Longest: {best[0].get('name') or 'Item'}, {best[1]:,} days"


def rarity_line(fresh: list) -> str:
    """'1 Legendary · 2 Epic' over the cosmetics of the new offers (rarest first)."""
    counts: dict = {}
    for it, _gap in fresh:
        for c in it.get("items") or []:
            r = c.get("rarity") or ""
            r = r.title() if r.title() in _RARITIES else "Series" if r else ""
            if r:
                counts[r] = counts.get(r, 0) + 1
    order = ("Series",) + _RARITIES
    return " · ".join(f"{counts[r]} {r}" for r in order if r in counts)[:60]


def type_line(items: list, top: int = 3) -> str:
    """'74 Outfits · 41 Emotes · 30 Pickaxes' over the new cosmetics."""
    counts: dict = {}
    for it in items or []:
        t = ((it.get("type") or {}).get("displayValue") or "").strip()
        if t:
            counts[t] = counts.get(t, 0) + 1
    best = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:top]
    return " · ".join(f"{n:,} {t if n == 1 else t + ('' if t.endswith('s') else 's')}"
                      for t, n in best)


def build_age(updated: str, now=None):
    """'5 h ago' for a build stamp like '2026-12-16 00:00 UTC'; None when it is old or unknown."""
    try:
        then = datetime.strptime(updated.replace(" UTC", ""), "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    except (ValueError, AttributeError):
        return None
    secs = ((now or datetime.now(timezone.utc)) - then).total_seconds()
    if secs < 0 or secs > 3 * 86400:
        return None
    if secs < 3600:
        return f"{max(1, int(secs // 60))} min ago"
    return f"{int(secs // 3600)} h ago"


def season_progress(start, end, now=None):
    """0..1 through the season, or None when the dates don't make sense."""
    if not start or not end or end <= start:
        return None
    now = now or datetime.now(timezone.utc)
    if now < start:
        return None
    return max(0.0, min(1.0, (now - start).total_seconds() / (end - start).total_seconds()))


def parse_modes(body: dict) -> dict:
    """{'names': [...], 'season_start': datetime|None} from FN Api's /modes body."""
    data = (body or {}).get("data") or {}
    names = [m["name"] for m in data.get("modes") or [] if m.get("enabled") and m.get("name")]
    return {"names": names, "season_start": _when((data.get("season") or {}).get("begin"))}


def modes_now() -> dict:
    import requests
    r = requests.get(FNAPI + "/modes", headers={"User-Agent": "FNLeak"}, timeout=12)
    r.raise_for_status()
    return parse_modes(r.json())


PRICES = os.path.join("cache", "dash_prices.json")
KEEP_DAYS = 14


def price_moves(layout: dict, path: str = PRICES) -> dict:
    """Price changes since the last day we saw the shop, from the shop layout itself.
    {'count', 'up', 'down', 'since', 'sale'}; 'since' is None on the first day (nothing to
    compare with yet), when only 'sale' (offers discounted right now) is useful. Saves today."""
    day = layout.get("date") or ""
    now = {}
    for it in offers(layout):
        if it.get("offer") and (it.get("price") or 0) > 0:
            now[it["offer"]] = [it.get("name") or "", int(it["price"])]
    sale = sum(1 for it in offers(layout) if (it.get("regular") or 0) > (it.get("price") or 0) > 0)
    try:
        with open(path, encoding="utf-8") as fh:
            store = json.load(fh)
        if not isinstance(store, dict):
            store = {}
    except (OSError, ValueError):
        store = {}
    before = sorted(d for d in store if d < day)
    last = store[before[-1]] if before else None
    out = {"count": 0, "up": 0, "down": 0, "since": before[-1] if before else None, "sale": sale}
    if last:
        for key, (_name, price) in now.items():
            if key in last and last[key][1] != price:
                out["count"] += 1
                out["up" if price > last[key][1] else "down"] += 1
    if day and now:
        store[day] = now
        for old in sorted(store)[:-KEEP_DAYS]:
            del store[old]
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(store, fh, separators=(",", ":"))
            os.replace(path + ".tmp", path)
        except OSError:
            pass
    return out


def clean_tiles(chosen) -> list:
    """The saved choice, made safe: known keys only, no repeats, exactly 4 (padded from the defaults)."""
    out = []
    for k in chosen if isinstance(chosen, (list, tuple)) else []:
        if k in TILE_KEYS and k not in out:
            out.append(k)
    for k in DEFAULT_TILES:
        if len(out) < 4 and k not in out:
            out.append(k)
    return out[:4]
