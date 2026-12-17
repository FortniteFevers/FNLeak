"""Fortnite weapon scopes, cards, and the in-game loot simulator."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from threading import Lock
from uuid import uuid4

from PIL import Image, ImageDraw, ImageOps

from backend import ROOT, game_weapons, loot_pool, loot_sim, weapon_card
from backend.cosmetics import service as cards

SCOPES = dict(loot_pool.MODES)
STATS = [("damagePerShot", "Damage"), ("dps", "DPS"), ("headshot", "Headshot"),
         ("firingRate", "Fire rate"), ("clipSize", "Magazine"), ("reloadTime", "Reload")]
COLORS = {
    "common": ("#4a4a4a", "#a0a0a0"), "uncommon": ("#265c18", "#60d74a"), "rare": ("#163a6e", "#62a8ff"),
    "epic": ("#4a1a72", "#be80ff"), "legendary": ("#7a4010", "#f6a758"),
    "mythic": ("#7a6900", "#efd35b"), "exotic": ("#0c5563", "#49dcef"),
    "infinite": ("#542668", "#f384de"),
}
SLOTS = ("Assault Rifle", "Shotgun", "SMG / Pistol", "Sniper / Explosive", "Wild Card")
SLOT_TYPES = ({"assault-rifle"}, {"shotgun"}, {"smg", "pistol"}, {"marksman", "sniper", "explosive"}, None)
LOADOUT_WEIGHTS = dict(zip(loot_sim.RARITIES, (20, 25, 30, 15, 10)))
_catalogs = {}
_results = OrderedDict()
_lock = Lock()


def options():
    return {"scopes": loot_pool.MODES + [("all", "All weapons")],
            "presets": loot_sim.CONTAINER_PRESETS, "rarities": game_weapons.RARITY_ORDER[:8], "slots": SLOTS}


def build(scope, show_all=False):
    if scope != "all" and scope not in SCOPES:
        raise ValueError("Unknown loot pool.")
    variants, source, stamp = game_weapons.load()
    if scope == "all":
        groups = game_weapons.group(variants, show_all)
        pool = game_weapons.loot_pool(variants)
        live = None
    else:
        items, stamp, live = loot_pool.load(scope)
        groups = loot_pool.groups(variants, items)
        pool = loot_pool.eligible_rolls(groups)
    values = {}
    for group in groups:
        if group.get("limited"):
            continue
        for variant in group["best"].values():
            for key, _ in STATS:
                value = variant["stats"].get(key)
                if isinstance(value, (float, int)) and value > 0:
                    values.setdefault(group["category"], {}).setdefault(key, []).append(value)
    scales = {category: {key: sorted(v)[int((len(v)-1)*.95)] for key, v in stats.items()}
              for category, stats in values.items()}
    response = {"groups": groups, "categories": game_weapons.CATEGORIES, "source": source,
                "poolLive": live, "checked": stamp, "scales": scales}
    with _lock:
        _catalogs[(scope, show_all)] = (response, pool)
    return response


def _catalog(data):
    scope, all_art = data.get("scope", "all"), bool(data.get("showAll"))
    with _lock:
        result = _catalogs.get((scope, all_art))
    if result is None:
        raise ValueError("Load the selected weapon scope first.")
    return scope, *result


def stat_label(key, value):
    if value is None or (key == "headshot" and not value):
        return "—"
    if key == "clipSize" and value >= 9999:
        return "Unlimited"
    if key == "reloadTime":
        return f"{value:.2f} s"
    return {"headshot": "×", "firingRate": ""}.get(key, "") + f"{value:g}" + (" /s" if key == "firingRate" else "")


def make_card(data):
    scope, catalog, _ = _catalog(data)
    group = next((g for g in catalog["groups"] if g["name"] == data.get("name")), None)
    variant = next((v for v in (group or {}).get("variants", []) if v["id"] == data.get("id")
                    and v["rarity"] == data.get("rarity")), None)
    if variant is None:
        raise ValueError("The selected weapon variant is unavailable.")
    scales = catalog["scales"].get(group["category"], {})
    stats = variant["stats"]
    rarity = variant["rarity"]
    color, accent = COLORS.get(rarity, ("#3c4055", "#c3bafb"))
    rows = [(label, stat_label(key, stats.get(key)), min(1, (stats.get(key) or 0) / (scales.get(key) or 1)))
            for key, label in STATS if stats.get(key) is not None] if not group.get("limited") else []
    info = {"name": group["name"], "rarity": rarity, "description": variant["description"],
            "mode": SCOPES.get(scope, ""), "image_url": variant["images"].get("large"),
            "subtitle": " • ".join(filter(None, (game_weapons.CATEGORY_LABEL.get(group["category"]), variant["ammoType"]))),
            "stats": rows, "color": color, "accent": accent, "account": "FNLeak",
            "code": str(data.get("code") or "").strip()[:32]}
    art = game_weapons.image(info["image_url"])
    if art is None:
        with Image.open(ROOT / "assets" / "fnleakplaceholder.png") as placeholder:
            art = placeholder.convert("RGBA")
    info["art"] = art
    path = _output("weapon", "png")
    weapon_card.render(info).save(path)
    text = f"{group['name']} ({rarity.title()})"
    if rows:
        text += "\n" + " · ".join(f"{label}: {value}" for label, value, _ in rows)
    return {"token": cards.register(path), "text": text+"\n#Fortnite #FNLeak"}


def _output(prefix, extension):
    folder = ROOT / "merged" / "weapons"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{prefix}-{uuid4().hex[:12]}.{extension}"


def _remember(items, labels=None):
    token = uuid4().hex
    with _lock:
        _results[token] = (items, labels)
        while len(_results) > 32:
            _results.popitem(last=False)
    return {"id": token, "items": items}


def simulate(data):
    _, _, pool = _catalog(data)
    count = min(100, max(1, int(data.get("count", 10))))
    weights = {r: min(100, max(0, int(data.get("weights", {}).get(r, 0)))) for r in loot_sim.RARITIES}
    items = loot_sim.simulate(pool, weights, count)
    if not items:
        raise ValueError("No weapons in this pool match the enabled rarity weights.")
    return _remember(items)


def loadout(data):
    _, _, pool = _catalog(data)
    index = data.get("slot")
    if index is not None and (type(index) is not int or not 0 <= index < len(SLOTS)):
        raise ValueError("Unknown loadout slot.")
    with _lock:
        previous = _results.get(data.get("previous"))
    items = list(previous[0]) if index is not None and previous and previous[1] == SLOTS else [None]*len(SLOTS)
    for i in range(len(SLOTS)) if index is None else [index]:
        valid = [v for v in pool if SLOT_TYPES[i] is None or v.get("category") in SLOT_TYPES[i]]
        roll = loot_sim.simulate(valid, LOADOUT_WEIGHTS, 1)
        items[i] = roll[0] if roll else None
    return _remember(items, SLOTS)


def export(data):
    with _lock:
        result = _results.get(data.get("id"))
    if not result:
        raise ValueError("Run the loot tool again before exporting.")
    items, labels = result
    if data.get("format") == "csv":
        path = _output("loot", "csv")
        loot_sim.export_csv([v for v in items if v], str(path))
    else:
        cols, width, height = 5, 240, 235
        canvas = Image.new("RGB", (cols*width, ceil(len(items)/cols)*height), "#16181d")
        draw = ImageDraw.Draw(canvas)
        font = weapon_card._font(str(ROOT/"fonts"/"OpenSans-Regular.ttf"), 19)
        title = weapon_card._font(str(ROOT/"fonts"/"OpenSans-Regular.ttf"), 15)
        urls = {v["images"].get("icon") for v in items if v and v.get("images")} - {None, ""}
        with ThreadPoolExecutor(max_workers=8) as workers:
            icons = dict(zip(urls, workers.map(game_weapons.image, urls)))
        for i, item in enumerate(items):
            x,y = i%cols*width, i//cols*height
            name = item["displayName"] if item else "Empty slot"
            rarity = item["rarity"] if item else ""
            color, accent = COLORS.get(rarity, ("#3a4050", "#bdc7d7"))
            draw.rectangle((x+3,y+3,x+width-4,y+161),fill=color)
            art = icons.get((item or {}).get("images", {}).get("icon"))
            if art is not None:
                art = ImageOps.contain(art, (width-34, 135))
                canvas.paste(art, (x+(width-art.width)//2, y+(165-art.height)//2), art)
            header = labels[i] if labels else rarity.title()
            draw.text((x+9,y+169),header,font=title,fill=accent)
            for j, line in enumerate(weapon_card._wrap(draw, name, font, width-18, 2)):
                draw.text((x+9,y+190+j*20),line,font=font,fill="#f1f4f9")
        path = _output("loadout" if labels else "loot", "png")
        canvas.save(path)
    return {"token": cards.register(path), "name": path.name}
