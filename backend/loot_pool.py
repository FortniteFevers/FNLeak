"""
loot_pool.py — the current Battle Royale loot pool (no GUI).

Fortnite.GG's public listing provides the displayed loot and its variants.
The game-table feed and the last good local copy are fallbacks.
"""

from __future__ import annotations

import json
import os
import re
import time
from html.parser import HTMLParser
from urllib.parse import urlsplit

import requests

from . import game_weapons as weapon_data

FNAPI = "https://prod.fn-api.cc/v1"
URL = "https://fortnite.gg/weapons"
MODES = [("battle-royale", "Battle Royale"), ("reload", "Reload"), ("blitz", "Blitz"),
         ("og", "OG"), ("creative", "Creative")]
MINIMUM = 8        # fewer cards than this means the page changed, not the pool

_SECTIONS = {
    "assault rifles": "assault-rifle", "shotguns": "shotgun", "smgs": "smg",
    "pistols": "pistol", "marksman rifles": "marksman", "sniper rifles": "sniper",
    "snipers": "sniper", "bows": "bow", "explosives": "explosive", "melee": "melee",
    "utility": "utility", "special": "utility", "consumables": "consumable",
}
_CATALOG_CLASSES = {"assault": "assault-rifle", "marksman": "marksman", **{
    key: key for key in ("shotgun", "smg", "pistol", "sniper", "bow", "melee", "explosive", "utility", "consumable")
}}


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items: list = []
        self._section = ""
        self._item = None
        self._grab = None           # which text we're inside: "h2", "blurb" or a stat
        self._text = ""
        self._grab_json = False
        self.catalog = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if tag == "script" and a.get("id") == "weapons-data" and a.get("type") == "application/json":
            self._grab_json = True
        if tag == "h2":
            self._grab, self._text = "h2", ""
        elif tag == "article" and "weapons-card" in classes:
            rarity = next((c[2:] for c in classes if c.startswith("r-")), "common")
            self._item = {"name": "", "section": self._section, "rarity": rarity, "slug": a.get("data-slug"),
                          "rarities": [], "image": "", "description": "", "stats": {}}
        elif self._item is None:
            return
        elif tag == "a" and "weapons-card-link" in classes:
            self._item["name"] = (a.get("aria-label") or "").strip()
        elif tag == "button" and "weapons-pip" in classes:
            self._item["rarities"] += [c[2:] for c in classes if c.startswith("r-")]
        elif tag == "dd" and a.get("data-s") in ("dmg", "mag", "reload"):
            self._grab = a["data-s"]
        elif tag == "p" and "weapons-blurb" in classes:
            self._grab, self._text = "blurb", ""

    def handle_data(self, data):
        if self._grab_json:
            self.catalog += data
            return
        # an <h2> holds "Assault Rifles<span>3</span>": keep the words, not the count
        if self._grab == "h2" and not self._text:
            self._text = data.strip()
        elif self._grab == "blurb":
            self._text += data
        elif self._grab in ("dmg", "mag", "reload"):
            try:
                self._item["stats"][self._grab] = float(data.replace(",", ""))
            except ValueError:
                pass
            self._grab = None

    def handle_endtag(self, tag):
        if tag == "script":
            self._grab_json = False
        if tag == "h2" and self._grab == "h2":
            self._section = _SECTIONS.get(self._text.lower(), "")
            self._grab = None
        elif tag == "p" and self._grab == "blurb":
            self._item["description"] = self._text.strip()
            self._grab = None
        elif tag == "article" and self._item is not None:
            if self._item["name"] and self._item["section"]:
                self._item["rarities"] = self._item["rarities"] or [self._item["rarity"]]
                self.items.append(self._item)
            self._item = None


def parse(html: str) -> list:
    page = _Page()
    page.feed(html)
    try:
        return _public_items(json.loads(page.catalog), page.items) or page.items
    except (ValueError, TypeError, AttributeError, KeyError):
        return page.items


def _public_items(data, cards):
    descriptions = {card.get("slug"): card["description"] for card in cards}
    sources = data.get("sources") or {}
    out = []
    for slug, group in data["weapons"].items():
        name, section = group.get("n"), _CATALOG_CLASSES.get(group.get("c"))
        if not name or not section:
            continue
        raw_variants = group.get("v", [])
        variants = [v for v in raw_variants if v.get("r") in weapon_data.RARITY_ORDER]
        if not variants:
            continue
        default = group.get("d")
        preferred = raw_variants[default].get("r") if isinstance(default, int) and 0 <= default < len(raw_variants) else None
        if preferred not in weapon_data.RARITY_ORDER:
            preferred = variants[0]["r"]
        out.append({"name": name, "section": section, "rarity": preferred, "rarities": list(dict.fromkeys(v["r"] for v in variants)),
                    "description": descriptions.get(slug, ""), "publishedVariants": variants,
                    "loot": group.get("l"), "sources": {key: sources[key] for v in variants for key in (v.get("c") or {}) if key in sources}})
    return out


def _cache_file(mode: str) -> str:
    suffix = "" if mode == "battle-royale" else f"_{mode}"
    return os.path.join(weapon_data.CACHE_DIR, f"loot_pool{suffix}.json")


def cached(mode: str = "battle-royale"):
    """(items, saved_at) from disk, or None."""
    try:
        with open(_cache_file(mode), encoding="utf-8") as fh:
            saved = json.load(fh)
        if len(saved["items"]) >= MINIMUM:
            return saved["items"], saved["saved_at"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


# ── FN Api: the pool read from the game's own loot tables ─────────────────────
_EXPERIENCE = {"battle-royale": "br", "reload": "reload", "blitz": "blitz",
               "og": "og", "creative": "other"}
_RARITY = {"common": "common", "uncommon": "uncommon", "rare": "rare", "epic": "epic",
           "legendary": "legendary", "mythic": "mythic", "exotic": "exotic", "infinite": "infinite"}


# food, healing and fish ride in the weapon slot but aren't weapons
_CONSUMABLE = re.compile(r"apple|pepper|corn|banana|coconut|mushroom|slurp|shield(?!.*(breaker))|bandage|"
                         r"med_?(box|kit)|flopper|fish|jelly|splash|cola|soda|cider", re.I)


def _get(path: str, timeout=40):
    r = requests.get(FNAPI + path, headers={"User-Agent": "FNLeak"}, timeout=timeout)
    r.raise_for_status()
    return r.json()


def pick_pool(pools: list, mode: str, rotation: list) -> str:
    """The everyday pool for a mode: not ranked, not competitive, not a team-of-8 variant.

    Reload has one pool per map, so the maps in rotation right now win."""
    exp = _EXPERIENCE.get(mode, "br")
    ok = [p for p in pools if p.get("experienceId") == exp and not p.get("ranked")
          and not p.get("competitive") and not p.get("teamSize")]
    if mode == "creative":
        ok = [p for p in ok if "creative" in p["id"]] or ok
    if mode == "battle-royale":
        ok = [p for p in ok if p["id"] == "br-athenacompositelp"] or ok
    if not ok:
        raise ValueError(f"FN Api lists no loot pool for {mode}")
    live = {c.lower() for c in rotation}
    ok.sort(key=lambda p: ((p.get("mapCode") or "").lower() not in live, bool(p.get("zeroBuild")),
                           len(p["id"])))
    return ok[0]["id"]


def from_fnapi_pool(pool: dict) -> list:
    """The page-shaped item list (see parse) out of one FN Api pool.

    Every weapon is listed once with the rarities it can drop at and the exact
    weapon id for each, so no matching by name is needed."""
    found: dict = {}
    for container in pool.get("containers") or []:
        for it in container.get("items") or []:
            kind = it.get("type") or ""
            rarity = _RARITY.get((it.get("rarity") or "").lower())
            name = " ".join((it.get("name") or "").split())
            healing = bool(_CONSUMABLE.search((it.get("id") or "") + " " + name))
            if not rarity or not name or not (kind.startswith(("FortWeaponRanged", "FortWeaponMelee", "FortTrap")) or
                    (healing and kind.startswith(("FortWeapon", "FortConsumable")))):
                continue
            section = "melee" if "Melee" in kind else "utility" if "Trap" in kind else "consumable" if healing else ""
            w = found.setdefault(name, {"name": name, "section": section,
                                        "rarity": rarity, "rarities": [], "image": "",
                                        "description": it.get("description") or "", "stats": {}, "ids": {}})
            if rarity not in w["rarities"]:
                w["rarities"].append(rarity)
            w["ids"].setdefault(rarity, it.get("id") or "")
            w["image"] = w["image"] or ((it.get("images") or {}).get("icon") or "")
    order = weapon_data.RARITY_ORDER
    for w in found.values():
        w["rarities"].sort(key=order.index)
        w["rarity"] = w["rarities"][0]
    return sorted(found.values(), key=lambda w: w["name"].lower())


def _game_pool(mode, timeout=40):
    pools = _get("/lootpool", timeout)["data"]
    rotation = []
    if mode == "reload":
        try:
            for m in _get("/modes", timeout)["data"]["modes"]:
                if m.get("id") == "reload":
                    rotation = [c["code"] for c in (m.get("inRotation") or {}).get("unranked") or []]
        except (requests.RequestException, ValueError, KeyError, TypeError):
            pass
    return _get("/lootpool/" + pick_pool(pools, mode, rotation), timeout)["data"]


def fnapi_load(mode: str) -> list:
    items = from_fnapi_pool(_game_pool(mode))
    if len(items) < MINIMUM:
        raise ValueError("FN Api's loot pool looks empty")
    return items


def _independent_art(url):
    if not isinstance(url, str):
        return ""
    try:
        parsed = urlsplit(url)
        if parsed.scheme == "https" and parsed.netloc in {"cdn.fn-api.cc", "prod.fn-api.cc", "assets.osirion.gg", "fortnite-api.com"}:
            return url
    except ValueError:
        pass
    return ""


def _attach_game_art(items, game_pool, previous=()):
    by_id = {key: url for row in previous for key, url in row.get("gameArt", {}).items()}
    for container in game_pool.get("containers") or []:
        for entry in container.get("items") or []:
            url = _independent_art((entry.get("images") or {}).get("icon"))
            if entry.get("id") and url:
                by_id[entry["id"].casefold()] = url
    for item in items:
        ids = {str(v.get("id") or "").casefold() for v in item.get("publishedVariants") or []}
        item["gameArt"] = {key: by_id[key] for key in ids if key in by_id}


def load(mode: str = "battle-royale"):
    """Read the public listing, falling back to the game tables and then disk."""
    url = URL if mode == "battle-royale" else f"{URL}/{mode}"
    try:
        try:
            r = requests.get(url, headers={"User-Agent": "FNLeak"}, timeout=10)
            r.raise_for_status()
            items = parse(r.text)
            if len(items) < MINIMUM:
                raise ValueError("Fortnite.gg's weapons page no longer looks as expected")
        except (requests.RequestException, ValueError):
            items = fnapi_load(mode)
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        have = cached(mode)
        if have:
            return have[0], have[1], False
        raise RuntimeError(f"Couldn't read the loot pool: {error}") from error
    if any(row.get("publishedVariants") for row in items):
        old, _ = cached(mode) or ([], 0)
        try:
            game_pool = _game_pool(mode, timeout=3)
        except (requests.RequestException, ValueError, KeyError, TypeError):
            game_pool = {}
        _attach_game_art(items, game_pool, old)
    now = time.time()
    try:
        weapon_data._write(_cache_file(mode),
                           json.dumps({"saved_at": now, "items": items}).encode())
    except OSError:
        pass
    return items, now, True


# ── matching against the catalog ──────────────────────────────────────────────
def _key(name: str) -> str:
    return re.sub(r"\s+", " ", name.replace("’", "'")).strip().casefold()


def _family(weapon_id: str) -> str:
    """The id without its rarity suffix, shared by one version of a weapon."""
    return re.sub(r"_(C|UC|R|VR|SR|UR)$", "", weapon_id)


def _current_version(group: dict, item: dict) -> dict:
    """Pick, per rarity, the version whose stats are the ones in the game now.

    Osirion keeps older versions of a weapon under the same name. The page
    gives damage, magazine and reload at one rarity, which tells them apart.
    """
    want = item.get("stats") or {}
    if not {"dmg", "mag", "reload"} <= want.keys():
        return group["best"]
    for v in group["variants"]:
        s = v["stats"]
        if (v["rarity"] == item["rarity"] and abs(s["damagePerShot"] - want["dmg"]) < 0.15
                and s["clipSize"] == want["mag"] and abs(s["reloadTime"] - want["reload"]) < 0.02):
            family = _family(v["id"])
            best = dict(group["best"])
            best.update({o["rarity"]: o for o in group["variants"] if _family(o["id"]) == family})
            best[v["rarity"]] = v
            return best
    return group["best"]


def _placeholder(item: dict) -> dict:
    """An entry for something in the pool that Osirion has no weapon data for."""
    art = _independent_art(item.get("image"))
    v = {
        "id": "", "displayName": item["name"], "description": item.get("description") or "",
        "rarity": item["rarity"], "category": item["section"] or "utility", "ammoType": "", "tags": [],
        "stats": {},
        "images": {"icon": art, "large": art},
    }
    return v


def _published_stats(value, fallback):
    if not value:
        return fallback
    stats = {**fallback}
    for short, key in (("dmg", "damagePerShot"), ("rate", "firingRate"), ("dps", "dps"), ("mag", "clipSize"),
                       ("reload", "reloadTime"), ("struct", "structureDamage"), ("headDmg", "headDamage")):
        if isinstance(value.get(short), (int, float)):
            stats[key] = value[short]
    if value.get("dmg") and value.get("headDmg"):
        stats["headshot"] = round(value["headDmg"] / value["dmg"], 2)
    return stats


def _spawn_sources(entry, item):
    sources = item.get("sources") or {}
    result = []
    for key, value in (entry.get("c") or {}).items():
        source = sources.get(key) or {}
        chance = value if source.get("p") and isinstance(value, (float, int)) and 0 <= value <= 1 else None
        result.append({"id": key, "name": source.get("n") or key.replace("-", " ").title(),
                       "chance": chance, "order": source.get("o", 999)})
    return sorted(result, key=lambda source: source["order"])


def groups(variants: list, items: list) -> list:
    """The pool as weapon_data.group()-shaped entries, limited to current rarities."""
    usual = {_key(g["name"]): g for g in weapon_data.group(variants)}
    every = {_key(g["name"]): g for g in weapon_data.group(variants, show_all=True)}
    by_id = {v["id"].casefold(): v for v in variants if v["id"]}
    out = []
    merged: dict = {}           # a name listed twice keeps one card, with both rarities
    for item in items:
        key = _key(item["name"])
        if key in merged:
            merged[key]["rarities"] = sorted(set(merged[key]["rarities"]) | set(item["rarities"]))
        else:
            merged[key] = dict(item)
    for item in merged.values():
        found = usual.get(_key(item["name"])) or every.get(_key(item["name"]))
        category = item.get("section") or (found or {}).get("category") or "utility"
        if entries := item.get("publishedVariants"):
            pool_variants = []
            art_by_id = item.get("gameArt") or {}
            for entry in entries:
                item_id = entry.get("id") or ""
                match = by_id.get(item_id.casefold(), {})
                v = {**_placeholder(item), **match, "id": item_id, "rarity": entry["r"],
                     "displayName": item["name"], "category": category,
                     "description": item.get("description") or match.get("description", ""),
                     "stats": _published_stats(entry.get("s"), match.get("stats", {}) if category != "consumable" else {}),
                     "sources": _spawn_sources(entry, item)}
                icon = _independent_art(v["images"].get("icon")) or _independent_art(art_by_id.get(item_id.casefold()))
                large = _independent_art(v["images"].get("large")) or icon
                v["images"] = {"icon": icon, "large": large}
                pool_variants.append(v)
            # Rarity variants of the exact same item often share the render.
            art_by_family = {_family(v["id"]).casefold(): v["images"] for v in pool_variants if v["id"] and v["images"]["icon"]}
            for v in pool_variants:
                if v["id"] and not (v["images"]["icon"] or v["images"]["large"]):
                    v["images"] = art_by_family.get(_family(v["id"]).casefold(), v["images"])
            best = {v["rarity"]: v for v in reversed(pool_variants)}
            rarities = [r for r in weapon_data.RARITY_ORDER if r in best]
            out.append({"name": item["name"], "category": category, "variants": pool_variants, "best": best,
                        "rarities": rarities, "preferredRarity": item["rarity"], "loot": item.get("loot"), "search": " ".join(
                            [item["name"], category] + [v["id"] for v in pool_variants] +
                            [tag for v in pool_variants for tag in v["tags"]]).lower()})
            continue
        if found:
            now = [r for r in found["rarities"] if r in item["rarities"]]
            best = _current_version(found, item)
            if item.get("ids"):             # FN Api names the exact weapon for each rarity
                byid = {v["id"]: v for v in found["variants"]}
                best = dict(best, **{r: byid[i] for r, i in item["ids"].items() if i in byid})
            best = {r: best[r] if r in now else {**_placeholder(item), "rarity": r} for r in item["rarities"]}
            g = dict(found, rarities=list(best), best=best, category=category,
                     variants=[v for v in found["variants"] if v["rarity"] in now]+[v for r,v in best.items() if r not in now],
                     limited=not now)
        else:
            v = _placeholder(item)
            g = {"name": item["name"], "variants": [v], "best": {v["rarity"]: v},
                 "rarities": [v["rarity"]], "category": v["category"], "limited": True,
                 "search": item["name"].lower()}
        g["preferredRarity"] = item["rarity"]
        out.append(g)
    out.sort(key=lambda g: g["name"].lower())
    return out


def rollable(variants: list, items: list | None) -> list:
    """What the loot tools roll from: the pool if we have it, else every weapon."""
    if not items:
        return weapon_data.loot_pool(variants)
    return eligible_rolls(groups(variants, items))


def eligible_rolls(groups):
    return [v for g in groups if g["category"] not in {"utility", "consumable"}
            for r, v in g["best"].items() if r != "infinite" and v["stats"].get("damagePerShot")]
