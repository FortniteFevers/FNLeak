"""
shop.py — Fortnite Item Shop image generation + shop-hash watcher.

Card style matches the original AutoLeak format:
  - 512×512 per entry
  - Gradient background from entry 'colors' field (color1 → color3)
  - Item image (bundle art / track album / featured / icon) centered on gradient
  - assets/overlay.png dark-bottom gradient for text readability
  - Name · Last-seen · Price text using BurbankBigRegular-BlackItalic

Because modern shops have 200+ entries, the output is split into one image
per section (grouped by layout.name).  Each file is saved to merged/.
"""

from __future__ import annotations

import concurrent.futures
import functools
import hashlib
import io
import json
import math
import os
import time
from collections import defaultdict
from datetime import datetime
from typing import Optional

import requests
from PIL import Image, ImageDraw

from backend.rendering.image_gen import load_font, RESAMPLE
from .backgrounds import apply_backgrounds


class Fore:
    CYAN = GREEN = RED = YELLOW = ""


FORTNITE_API = "https://fortnite-api.com"

CARD_SZ      = 512
SHOP_COLS    = 6
HEADER_H     = 200   # section header bar height
# Font to always use for shop (regardless of settings sideFont)
_SHOP_FONT   = os.path.join("fonts", "BurbankBigRegular-BlackItalic.otf")
_HISTORY_FILE = os.path.join("json", "shop_history.json")

_VBUCKS_URL         = "https://fortnite-api.com/images/vbuck.png"
_vbucks_icon_cache: dict[int, "Image.Image"] = {}


def _get_vbucks_icon(size: int) -> "Optional[Image.Image]":
    """Return a square RGBA V-Bucks icon resized to `size`, downloading once per run."""
    if size in _vbucks_icon_cache:
        return _vbucks_icon_cache[size]
    local = os.path.join("assets", "vbuck.png")
    try:
        if os.path.exists(local):
            raw = Image.open(local).convert("RGBA")
        else:
            r = requests.get(_VBUCKS_URL, timeout=8)
            r.raise_for_status()
            raw = Image.open(io.BytesIO(r.content)).convert("RGBA")
            os.makedirs("assets", exist_ok=True)
            raw.save(local)
        img = raw.resize((size, size), RESAMPLE)
        _vbucks_icon_cache[size] = img
        return img
    except Exception:
        return None


def _draw_price_with_icon(
    card: "Image.Image",
    draw: "ImageDraw.Draw",
    cx: int,
    baseline_y: int,
    price: int,
    font,
    icon_size: int = 30,
    gap: int = 5,
):
    """Draw [vbucks-icon] [price-number] centered on cx, baseline at baseline_y."""
    price_str = str(price)
    try:
        bbox  = font.getbbox(price_str)
        txt_w = bbox[2] - bbox[0]
    except Exception:
        txt_w = int(font.getlength(price_str))

    icon = _get_vbucks_icon(icon_size)
    if icon:
        total_w  = icon_size + gap + txt_w
        left_x   = cx - total_w // 2
        icon_top = baseline_y - icon_size   # bottom of icon sits at baseline
        card.paste(icon.convert("RGB"), (int(left_x), int(icon_top)), icon)
        draw = ImageDraw.Draw(card)          # refresh after paste
        txt_x = left_x + icon_size + gap
        draw.text((int(txt_x), baseline_y), price_str, font=font,
                  fill="white", anchor="ls")
    else:
        draw.text((cx, baseline_y), price_str, font=font, fill="white", anchor="ms")

    return draw


# ── helpers ───────────────────────────────────────────────────────────────────

def _get_json(url: str, params: dict | None = None, timeout: int = 15) -> dict | None:
    try:
        r = requests.get(url, params=params, timeout=timeout)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print(Fore.RED + f"  API error: {e}")
        return None


def _parse_color(hex_str: str) -> tuple[int, int, int]:
    """Parse RRGGBBAA or RRGGBB hex into (R, G, B)."""
    h = (hex_str or "888888ff").lstrip("#")[:6]
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _gradient_bg(colors: dict) -> Image.Image:
    """Build a 512×512 gradient background from an entry's 'colors' dict."""
    top = _parse_color(colors.get("color1", "888888ff"))
    bot = _parse_color(colors.get("color3", "222222ff"))
    img  = Image.new("RGB", (CARD_SZ, CARD_SZ))
    draw = ImageDraw.Draw(img)
    for y in range(CARD_SZ):
        t = y / (CARD_SZ - 1)
        r = int(top[0] + (bot[0] - top[0]) * t)
        g = int(top[1] + (bot[1] - top[1]) * t)
        b = int(top[2] + (bot[2] - top[2]) * t)
        draw.line([(0, y), (CARD_SZ - 1, y)], fill=(r, g, b))
    return img


def _best_image_url(entry: dict) -> Optional[str]:
    """Return the best available image URL for a shop entry."""
    # 1. Bundle artwork
    bundle = entry.get("bundle") or {}
    if bundle.get("image"):
        return bundle["image"]

    # 2. Track album art
    for t in (entry.get("tracks") or []):
        if t.get("albumArt"):
            return t["albumArt"]

    # 3. BR item — featured > icon > smallIcon
    for item in (entry.get("brItems") or []):
        imgs = item.get("images") or {}
        url = imgs.get("featured") or imgs.get("icon") or imgs.get("smallIcon")
        if url:
            return url

    # 4. newDisplayAsset material instance (still present on some entries)
    nda = entry.get("newDisplayAsset") or {}
    for inst in (nda.get("materialInstances") or []):
        imgs = inst.get("images") or {}
        url = imgs.get("Background") or imgs.get("OfferImage")
        if url:
            return url

    return None


def _entry_name(entry: dict) -> str:
    """Return a display name for a shop entry."""
    bundle = entry.get("bundle") or {}
    if bundle.get("name"):
        return bundle["name"]
    for t in (entry.get("tracks") or []):
        title = t.get("title", "")
        if title:
            return title
    for item in (entry.get("brItems") or []):
        name = item.get("name", "")
        if name:
            return name
    # Last resort: clean up devName
    dev = entry.get("devName", "")
    return dev.split("[")[0].split(":")[0].strip() or "Unknown"


def _load_history() -> dict:
    """Load local shop-history map: { item_id: [date_str, ...] }"""
    try:
        with open(_HISTORY_FILE) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_history(history: dict, entries: list, today_str: str) -> None:
    """Record every brItem from today's shop into the history file."""
    for entry in entries:
        for item in (entry.get("brItems") or []):
            iid = item.get("id")
            if not iid:
                continue
            dates = history.setdefault(iid, [])
            if not dates or dates[-1] != today_str:
                dates.append(today_str)
    try:
        os.makedirs(os.path.dirname(_HISTORY_FILE), exist_ok=True)
        with open(_HISTORY_FILE, "w") as f:
            json.dump(history, f)
    except Exception:
        pass


def _days_ago(entry: dict, today_str: str, history: dict) -> str:
    """Return 'LAST SEEN: N days ago', 'NEW!', or '' using local history."""
    items = entry.get("brItems") or []
    if not items:
        return ""
    iid = items[0].get("id", "")
    if not iid:
        return ""
    dates = history.get(iid, [])
    # All dates before today
    past = [d for d in dates if d < today_str]
    if not past:
        return "NEW!"
    last = past[-1]
    try:
        d1 = datetime.strptime(last, "%Y-%m-%d")
        d2 = datetime.strptime(today_str, "%Y-%m-%d")
        n  = (d2 - d1).days
        if n <= 0:
            return "NEW!"
        return f"LAST SEEN: {n} day{'s' if n != 1 else ''} ago"
    except Exception:
        return "NEW!"


def _extract_inline_history(entries: list, history: dict) -> int:
    """
    Pass 1: read shopHistory already embedded inside brItems from the
    shop response itself.  No extra HTTP calls needed.
    Returns the number of items whose history was populated this way.
    """
    count = 0
    for entry in entries:
        for item in (entry.get("brItems") or []):
            iid = item.get("id")
            if not iid:
                continue
            raw = item.get("shopHistory") or []
            if not raw:
                continue
            new_dates = sorted({s[:10] for s in raw if s and len(s) >= 10})
            if new_dates:
                existing  = set(history.get(iid, []))
                history[iid] = sorted(existing | set(new_dates))
                count += 1
    return count


def _download_image(url: str, cache_path: str, timeout: int = 12, *, write_cache: bool = True) -> Optional[Image.Image]:
    """Reuse cached art or download it, optionally saving the original."""
    if os.path.exists(cache_path):
        try:
            return Image.open(cache_path).convert("RGBA")
        except Exception:
            pass
    try:
        r = requests.get(url, timeout=timeout)
        r.raise_for_status()
        if write_cache:
            with open(cache_path, "wb") as f:
                f.write(r.content)
        return Image.open(io.BytesIO(r.content)).convert("RGBA")
    except Exception:
        return None


# ── jam track card builder ────────────────────────────────────────────────────

def _is_jam_entry(entry: dict) -> bool:
    """True if this shop entry is purely a Jam Track (no BR items)."""
    return bool(entry.get("tracks")) and not entry.get("brItems")


def _build_jam_card(entry: dict, font_path: Optional[str]) -> Image.Image:
    """
    512×512 card styled for Jam Tracks:
    - Very dark gradient background (deep purple → near-black)
    - Album art centered in the upper ~60 % of the card
    - Equalizer bar decoration above the text block
    - Song title + artist name + price
    """
    track     = (entry.get("tracks") or [{}])[0]
    title     = track.get("title") or _entry_name(entry)
    artist    = track.get("artist") or ""
    album_url = track.get("albumArt") or ""
    price     = entry.get("finalPrice", 0)

    # ── Background: deep purple → near-black gradient ─────────────────────────
    top_col = (26, 5, 46)    # deep purple
    bot_col = (5,  5, 16)    # near-black
    card = Image.new("RGB", (CARD_SZ, CARD_SZ))
    draw = ImageDraw.Draw(card)
    for y in range(CARD_SZ):
        t = y / (CARD_SZ - 1)
        r = int(top_col[0] + (bot_col[0] - top_col[0]) * t)
        g = int(top_col[1] + (bot_col[1] - top_col[1]) * t)
        b = int(top_col[2] + (bot_col[2] - top_col[2]) * t)
        draw.line([(0, y), (CARD_SZ - 1, y)], fill=(r, g, b))

    # ── Album art ─────────────────────────────────────────────────────────────
    ART_SZ = 300
    art_x  = (CARD_SZ - ART_SZ) // 2
    art_y  = 24
    if album_url:
        url_hash   = hashlib.md5(album_url.encode()).hexdigest()[:16]
        cache_path = os.path.join("cache", f"shop_{url_hash}.png")
        art_img    = _download_image(album_url, cache_path)
        if art_img:
            art_img = art_img.convert("RGBA").resize((ART_SZ, ART_SZ), RESAMPLE)
            # Subtle drop-shadow (offset darkened copy pasted first)
            shadow = Image.new("RGBA", (ART_SZ, ART_SZ), (0, 0, 0, 140))
            card.paste(shadow.convert("RGB"), (art_x + 6, art_y + 6))
            card.paste(art_img.convert("RGB"), (art_x, art_y), art_img)

    # ── Equalizer bars (decorative) ───────────────────────────────────────────
    BAR_HEIGHTS = [14, 24, 38, 28, 18, 32, 44, 30, 20, 34, 16, 26]
    BAR_W, BAR_GAP = 10, 5
    total_bar_w = len(BAR_HEIGHTS) * (BAR_W + BAR_GAP) - BAR_GAP
    bx  = (CARD_SZ - total_bar_w) // 2
    by  = art_y + ART_SZ + 10   # just below album art
    bar_color = (160, 80, 255)   # vibrant purple
    for i, h in enumerate(BAR_HEIGHTS):
        x = bx + i * (BAR_W + BAR_GAP)
        draw.rectangle([(x, by - h), (x + BAR_W - 1, by)], fill=bar_color)

    # ── Text ──────────────────────────────────────────────────────────────────
    cx = CARD_SZ // 2
    title_font  = load_font(font_path, 26)
    artist_font = load_font(font_path, 18)
    price_font  = load_font(font_path, 34)

    text_top = by + 14
    # Title — truncate if too long
    if len(title) > 28:
        title = title[:26] + "…"
    draw.text((cx, text_top),      title,  font=title_font,  fill="white",           anchor="ms")
    draw.text((cx, text_top + 30), artist, font=artist_font, fill=(180, 140, 255),   anchor="ms")

    # Price row
    if price:
        price_y = CARD_SZ - 18
        draw = _draw_price_with_icon(card, draw, cx, price_y, price, price_font,
                                     icon_size=28, gap=5)

    return card


# ── single card builder ───────────────────────────────────────────────────────

def _build_card(
    entry: dict,
    today_str: str,
    overlay: Optional[Image.Image],
    font_path: Optional[str],
    history: Optional[dict] = None,
) -> Image.Image:
    """Build a single 512×512 shop card."""

    # ── Background gradient ───────────────────────────────────────────────────
    card = _gradient_bg(entry.get("colors") or {})

    # ── Item image ────────────────────────────────────────────────────────────
    img_url = _best_image_url(entry)
    if img_url:
        url_hash   = hashlib.md5(img_url.encode()).hexdigest()[:16]
        cache_path = os.path.join("cache", f"shop_{url_hash}.png")
        item_img = _download_image(img_url, cache_path)
        if item_img:
            # Scale to fill card width or height (whichever is limiting),
            # preserve aspect ratio, center horizontally, bias toward top
            iw, ih = item_img.size
            scale  = min(CARD_SZ / iw, CARD_SZ / ih)
            new_w  = int(iw * scale)
            new_h  = int(ih * scale)
            item_img = item_img.resize((new_w, new_h), RESAMPLE)
            px = (CARD_SZ - new_w) // 2
            py = max(0, (CARD_SZ - new_h) // 2 - 20)   # slightly top-biased
            card.paste(item_img.convert("RGB"), (px, py), item_img)

    # ── Bottom fade overlay — covers only name + price text area ────────────
    # Programmatic gradient: fully transparent at top of strip → dark at bottom.
    # overlay.png is intentionally ignored; it covers too much of the artwork.
    _OV_START = CARD_SZ - 120   # gradient begins 120px from bottom (y=392)
    ov   = Image.new("RGBA", (CARD_SZ, CARD_SZ), (0, 0, 0, 0))
    ov_d = ImageDraw.Draw(ov)
    for _y in range(_OV_START, CARD_SZ):
        _t     = (_y - _OV_START) / (CARD_SZ - _OV_START)
        _alpha = int(210 * _t)
        ov_d.line([(0, _y), (CARD_SZ - 1, _y)], fill=(0, 0, 0, _alpha))
    card = card.convert("RGBA")
    card.alpha_composite(ov)
    card = card.convert("RGB")

    # ── Text ──────────────────────────────────────────────────────────────────
    draw = ImageDraw.Draw(card)
    cx   = CARD_SZ // 2

    # Price (bottom row)
    price      = entry.get("finalPrice", 0)
    price_font = load_font(font_path, 38)
    price_y    = CARD_SZ - 17
    if price:
        draw = _draw_price_with_icon(card, draw, cx, price_y, price, price_font,
                                     icon_size=32, gap=6)

    # Name (directly above price — section header carries NEW/LEAVING info)
    name      = _entry_name(entry)
    name_font = load_font(font_path, 30)
    name_y    = price_y - 44
    draw.text((cx, name_y), name, font=name_font, fill="white", anchor="ms")

    return card


# ── section image builder ─────────────────────────────────────────────────────

def _section_dates(section_entries: list, today_str: str) -> tuple[bool, str, str]:
    """
    Returns (is_new, leaving_str, raw_out_date).
    is_new:        all entries entered today.
    leaving_str:   human-readable string like "LEAVING IN 3 DAYS".
    raw_out_date:  the latest raw outDate ISO string (for exact time display).
    """
    in_dates:  list[str] = []
    out_dates: list[str] = []
    out_raw:   list[str] = []   # full ISO strings for exact time

    for entry in section_entries:
        in_d      = (entry.get("inDate")  or "")[:10]
        out_full  = (entry.get("outDate") or "")
        out_d     = out_full[:10]
        if in_d  and len(in_d)  == 10:
            in_dates.append(in_d)
        if out_d and len(out_d) == 10:
            out_dates.append(out_d)
            out_raw.append(out_full)

    is_new = bool(in_dates) and all(d == today_str for d in in_dates)

    leaving_str  = ""
    raw_out_date = ""
    if out_dates:
        latest_idx = out_dates.index(max(out_dates))
        latest_out = out_dates[latest_idx]
        raw_out_date = out_raw[latest_idx] if out_raw else ""
        if latest_out >= today_str:
            try:
                out_dt   = datetime.strptime(latest_out, "%Y-%m-%d")
                today_dt = datetime.strptime(today_str,  "%Y-%m-%d")
                days     = (out_dt - today_dt).days
                if days <= 0:
                    leaving_str = "LEAVING TODAY"
                elif days == 1:
                    leaving_str = "LEAVING TOMORROW"
                else:
                    leaving_str = f"LEAVING IN {days} DAYS"
            except Exception:
                pass

    return is_new, leaving_str, raw_out_date


def _section_label(
    section_name: str,
    date_str: str,
    font_path: Optional[str],
    is_new: bool = False,
    leaving_str: str = "",
) -> Image.Image:
    """Build a narrow header bar labelling a section."""
    w    = SHOP_COLS * CARD_SZ
    bar  = Image.new("RGB", (w, HEADER_H), (0, 0, 0))
    draw = ImageDraw.Draw(bar)

    title_font  = load_font(font_path, 86)
    sub_font    = load_font(font_path, 34)
    status_font = load_font(font_path, 24)

    # Line 1: "FORTNITE ITEM SHOP"
    draw.text((w / 2, 104), "FORTNITE ITEM SHOP",
              font=title_font, fill="white", anchor="ms")

    # Line 2: section name + date
    sub = f"{section_name.upper()}  •  {date_str}"
    draw.text((w / 2, 150), sub, font=sub_font, fill=(180, 180, 180), anchor="ms")

    # Line 3: status tags (only if we have something to show)
    status_parts = []
    if is_new:
        status_parts.append("✦ NEW")
    if leaving_str:
        status_parts.append(leaving_str)
    if status_parts:
        status_text = "  ·  ".join(status_parts)
        draw.text((w / 2, 185), status_text,
                  font=status_font, fill=(55, 220, 195), anchor="ms")

    return bar


def _assemble_section(
    section_name: str,
    cards: list[Image.Image],
    date_str: str,
    font_path: Optional[str],
    is_new: bool = False,
    leaving_str: str = "",
) -> Image.Image:
    """Stack a section header + card grid into one image."""
    cols   = SHOP_COLS
    rows   = math.ceil(len(cards) / cols)
    grid_w = cols * CARD_SZ
    grid_h = rows * CARD_SZ

    label = _section_label(section_name, date_str, font_path, is_new, leaving_str)

    full = Image.new("RGB", (grid_w, HEADER_H + grid_h), (0, 0, 0))
    full.paste(label, (0, 0))

    for idx, card in enumerate(cards):
        r = idx // cols
        c = idx % cols
        full.paste(card, (c * CARD_SZ, HEADER_H + r * CARD_SZ))

    return full


# ── public: generate shop ─────────────────────────────────────────────────────

def generate_shop(progress_cb=None, *, force=False) -> str:
    """
    Generate item shop images split by section.

    progress_cb: optional callable(frac: float 0.0–1.0, stage: str) called as
                 images download and cards are built, so the GUI can show a
                 progress bar and a live countdown.
    iconType from settings is intentionally ignored — shop always uses
    its own fixed card style (gradient bg + overlay + Burbank text).
    """
    language = "en"
    font_path = _SHOP_FONT if os.path.exists(_SHOP_FONT) else None
    os.makedirs("cache", exist_ok=True)
    os.makedirs("merged", exist_ok=True)

    # ── Fetch shop ────────────────────────────────────────────────────────────
    if progress_cb:
        progress_cb(0.0, "Fetching shop")
    print(Fore.CYAN + "\nFetching Item Shop…")
    # responseFlags=4 adds each cosmetic's full shopHistory (for "last seen")
    data = _get_json(f"{FORTNITE_API}/v2/shop", params={"language": language, "responseFlags": 4})
    if not (data or {}).get("data", {}).get("entries"):
        raise RuntimeError("Could not fetch the item shop.")

    today_str  = (data.get("data") or {}).get("date", "")[:10] or \
                 datetime.utcnow().strftime("%Y-%m-%d")
    today_str = datetime.strptime(today_str, "%Y-%m-%d").date().isoformat()
    merged_dir = os.path.join("merged", today_str)
    if (not force and os.path.isfile(os.path.join(merged_dir, "shop_layout.json"))
            and os.path.isfile(os.path.join(merged_dir, "shop_meta.json"))):
        return today_str
    os.makedirs(merged_dir, exist_ok=True)

    entries = (data.get("data") or {}).get("entries", [])

    print(Fore.GREEN + f"Found {len(entries)} entries in {today_str} shop\n")

    # ── Load local shop history (for "last seen" dates) ───────────────────────
    history = _load_history()

    inline = _extract_inline_history(entries, history)
    print(Fore.CYAN + f"  Inline shopHistory: {inline} items populated from shop data")

    # ── Load overlay ──────────────────────────────────────────────────────────
    overlay = None
    ov_path = os.path.join("assets", "overlay.png")
    if os.path.exists(ov_path):
        try:
            overlay = Image.open(ov_path).convert("RGBA").resize(
                (CARD_SZ, CARD_SZ), RESAMPLE
            )
        except Exception:
            pass

    # ── Deduplicate entries by offerId to prevent double-rendering ───────────
    seen_offer_ids: set = set()
    deduped: list = []
    for entry in entries:
        oid = entry.get("offerId") or entry.get("id") or None
        if oid:
            if oid in seen_offer_ids:
                continue
            seen_offer_ids.add(oid)
        deduped.append(entry)
    entries = deduped

    # ── Group entries by section (case-insensitive dedup) ────────────────────
    _STW_NAMES  = {"save the world"}
    _MUSIC_KEYS = {"jam track", "jam tracks", "music"}

    def _canonical_section(raw: str) -> str:
        """Normalise variant layout names → single canonical key."""
        cleaned = raw.strip()
        lower   = cleaned.lower()
        if any(k in lower for k in _MUSIC_KEYS):
            return "Jam Tracks"
        if lower in _STW_NAMES:
            return "Save the World"
        return cleaned

    # Use lowercase key for dedup; keep first-seen display name
    sections:      dict[str, list] = {}   # lower_key → [entries]
    section_names: dict[str, str]  = {}   # lower_key → display name
    section_order: list[str]       = []   # ordered lower_keys

    for entry in entries:
        layout    = entry.get("layout") or {}
        raw_name  = layout.get("name") or "Other"
        canonical = _canonical_section(raw_name)
        key       = canonical.lower()
        if key not in sections:
            sections[key]      = []
            section_names[key] = canonical
            section_order.append(key)
        sections[key].append(entry)

    # Sort: 0 = BR cosmetics, 1 = STW, 2 = Jam Tracks, 3 = other
    def section_priority(key: str) -> int:
        if key in _STW_NAMES:
            return 1
        if any(k in key for k in _MUSIC_KEYS):
            return 2
        has_br = any(e.get("brItems") for e in sections[key])
        return 0 if has_br else 3

    # Epic's own shop order: each section's layout.rank (higher = nearer the
    # top in-game). Inside a section, entries come in row groups (the number
    # after the dot in layoutId, highest first), then by sortPriority.
    def _section_rank(key: str) -> int:
        return max(((e.get("layout") or {}).get("rank") or 0) for e in sections[key])

    original_order = {k: i for i, k in enumerate(section_order)}
    section_order.sort(key=lambda k: (section_priority(k), -_section_rank(k), original_order[k]))
    for key in section_order:
        pos = {id(e): i for i, e in enumerate(sections[key])}
        sections[key].sort(key=lambda e: (-_offer_group(e), -(e.get("sortPriority") or 0),
                                          pos[id(e)]))

    print(Fore.CYAN + f"Sections: {', '.join(section_names[k] for k in section_order)}\n")

    # ── Pre-count buildable entries for progress bar ──────────────────────────
    _total_buildable = sum(
        1 for k in section_order
        for e in sections[k]
        if not _is_jam_entry(e)
    )
    _done = 0

    # ── Download every card image in parallel (warms the disk cache) ─────────
    _urls = {
        u for k in section_order for e in sections[k]
        if not _is_jam_entry(e) and (u := _best_image_url(e))
    }
    _pending = [u for u in _urls if not os.path.exists(_cache_path(u))]
    print(Fore.CYAN + f"Downloading {len(_pending)} images "
                      f"({len(_urls) - len(_pending)} cached)…")

    # Weight the bar by real work left: a download costs roughly one card build
    # and cached images cost nothing, so the ETA stays honest either way.
    _dl_w    = len(_pending)
    _total_w = max(_dl_w + _total_buildable, 1)

    def _tick():
        nonlocal _done
        _done += 1
        if progress_cb:
            progress_cb((_dl_w + _done) / _total_w,
                        f"Building cards  {_done}/{_total_buildable}")

    def _fetch(u: str) -> None:
        _download_image(u, _cache_path(u))

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as _pool:
        for _i, _ in enumerate(concurrent.futures.as_completed(
                [_pool.submit(_fetch, u) for u in _pending]), 1):
            if progress_cb:
                progress_cb(_i / _total_w,
                            f"Downloading images  {_i}/{len(_pending)}")

    # ── Generate each section ─────────────────────────────────────────────────
    first_output    = None
    total_generated = 0
    shop_meta: dict = {}   # filename → {label, is_new, leaving, out_date} for GUI
    layout_sections: list = []   # per-item data for the Columns merge style

    for sec_key in section_order:
        sec_entries = sections[sec_key]
        sec_name    = section_names[sec_key]
        cards: list[Image.Image] = []
        sec_items: list[dict] = []

        print(Fore.CYAN + f"  [{sec_name}] — {len(sec_entries)} entries")

        for idx, entry in enumerate(sec_entries, 1):
            # Jam tracks live on their own page — no section card for them, but
            # ones sold inside an artist section stay in that section's layout
            if _is_jam_entry(entry):
                if sec_key != "jam tracks":
                    sec_items.append(_layout_item(entry))
                continue

            e_name = _entry_name(entry)
            e_img  = _best_image_url(entry)

            # Skip empty/unknown entries (no name AND no image)
            if e_name == "Unknown" and e_img is None:
                print(Fore.YELLOW + f"\n    Skipping empty entry (no name/image)")
                _tick()
                continue

            try:
                card = _build_card(entry, today_str, overlay, font_path, history)
                cards.append(card)
                sec_items.append(_layout_item(entry))
                print(Fore.CYAN + f"    {idx}/{len(sec_entries)}", end="\r")
            except Exception as e:
                print(Fore.YELLOW + f"\n    Skipped '{e_name}': {e}")
            _tick()

        print()  # newline after \r progress

        if not cards:
            if sec_items:
                layout_sections.append(_layout_section(sec_name, sec_items, sec_entries))
            continue

        layout_sections.append(_layout_section(sec_name, sec_items, sec_entries))
        is_new, leaving_str, raw_out_date = _section_dates(sec_entries, today_str)

        safe_name = "".join(c if c.isalnum() or c in " _-" else "_" for c in sec_name).strip()
        out_fname = f"shop_{safe_name}_{today_str}.jpg"
        out_path  = os.path.join(merged_dir, out_fname)
        img = _assemble_section(sec_name, cards, today_str, font_path, is_new, leaving_str)
        img.save(out_path, "JPEG", quality=92, optimize=True)
        print(Fore.GREEN + f"  → {out_path}")

        shop_meta[out_fname] = {
            "label":    sec_name,
            "is_new":   is_new,
            "leaving":  leaving_str,
            "out_date": raw_out_date,
        }

        total_generated += len(cards)

        if first_output is None:
            first_output = out_path
            img.save(os.path.join(merged_dir, "shop.jpg"), "JPEG", quality=92, optimize=True)

    # ── Save section metadata for GUI display ─────────────────────────────────
    try:
        with open(os.path.join(merged_dir, "shop_meta.json"), "w") as _f:
            json.dump(shop_meta, _f)
        saved_layout = apply_backgrounds({"date": today_str, "sections": layout_sections})
        with open(os.path.join(merged_dir, "shop_layout.json"), "w") as _f:
            json.dump(saved_layout, _f)
    except Exception:
        pass

    # ── Save history for future runs ──────────────────────────────────────────
    _save_history(history, entries, today_str)

    print(Fore.GREEN + f"\nDone — {total_generated} cards across {len(section_order)} sections.")

    if not first_output:
        raise RuntimeError("The shop did not produce any section images.")
    return today_str


# ── columns merge layout ─────────────────────────────────────────────────────

_COL_UNITS   = 4      # tile slots per row in one column
_COL_TILE_W  = 150    # proportions follow the reference layout (~0.62 w:h)
_COL_TILE_H  = 242
_COL_GAP     = 12     # between tiles in a row
_COL_ROW_GAP = 48     # between rows — section titles sit in this gap
_COL_GUTTER  = 40     # between columns
_COL_PAD     = 36
_COL_BG      = (26, 61, 150)


def _cache_path(url: str) -> str:
    return os.path.join("cache", f"shop_{hashlib.md5(url.encode()).hexdigest()[:16]}.png")


def _section_background(entries):
    for entry in entries:
        layout = entry.get("layout") or {}
        url = layout.get("backgroundImageUrl") or layout.get("backgroundImage")
        if isinstance(url, str) and url.startswith("https://"):
            return url
    return None


def _layout_section(name, items, entries):
    return {
        "name": name,
        "items": items,
        "sectionIds": sorted({section_id for entry in entries
                              if (section_id := (entry.get("layout") or {}).get("id"))}),
        "background": _section_background(entries),
    }


def _layout_item(entry: dict) -> dict:
    """Compact per-entry record saved to shop_layout.json for the Columns style."""
    try:
        width = int((entry.get("tileSize") or "Size_1_x_1").split("_")[1])
    except (ValueError, IndexError):
        width = 1
    return {
        "name":    _entry_name(entry),
        "img":     _best_image_url(entry),
        "colors":  entry.get("colors") or {},
        "price":   entry.get("finalPrice", 0),
        "regular": entry.get("regularPrice", 0),
        "width":   max(1, min(_COL_UNITS, width)),
        "bundle":  bool(entry.get("bundle")),
        "banner":  (entry.get("banner") or {}).get("value") or "",
        "in":      (entry.get("inDate") or "")[:10],
        "out":     entry.get("outDate") or "",
        "offer":   entry.get("offerId") or "",
        "group":   _offer_group(entry),
        "items":   _offer_items(entry),
    }


def _offer_group(entry: dict) -> int:
    """Row group within a shop section, from layoutId 'SectionID.99' → 99."""
    try:
        return int(str(entry.get("layoutId") or "").rsplit(".", 1)[1])
    except (IndexError, ValueError):
        return 0


def _offer_items(entry: dict) -> list:
    """Every cosmetic in an offer, for the in-app detail view and the wishlist."""
    out   = []
    start = (entry.get("inDate") or "")[:10]
    for key in ("brItems", "cars", "instruments", "legoKits"):
        for it in (entry.get(key) or []):
            if not it.get("id"):
                continue
            imgs = it.get("images") or {}
            # Earlier shop days from Epic's full history (this run excluded)
            past = sorted({d[:10] for d in (it.get("shopHistory") or [])
                           if not start or d[:10] < start})
            out.append({
                "id":     it["id"],
                "name":   it.get("name") or "",
                "type":   (it.get("type") or {}).get("displayValue") or "",
                "rarity": ((it.get("series") or {}).get("value")
                           or (it.get("rarity") or {}).get("displayValue") or ""),
                "set":    (it.get("set") or {}).get("value") or "",
                "desc":   it.get("description") or "",
                "added":  (it.get("added") or "")[:10],
                "icon":   imgs.get("smallIcon") or imgs.get("icon") or imgs.get("small") or "",
                "last_seen": past[-1] if past else "",
                "seen_days": len(past),
                "has_history": "shopHistory" in it,
            })
    for tr in (entry.get("tracks") or []):
        if not tr.get("id"):
            continue
        past = sorted({d[:10] for d in (tr.get("shopHistory") or [])
                       if not start or d[:10] < start})
        out.append({
            "id": tr["id"], "name": tr.get("title") or "", "type": "Jam Track",
            "rarity": "", "set": tr.get("artist") or "", "desc": "",
            "added": (tr.get("added") or "")[:10], "icon": tr.get("albumArt") or "",
            "last_seen": past[-1] if past else "", "seen_days": len(past),
            "has_history": "shopHistory" in tr,
        })
    return out


def _vgradient(w: int, h: int, top: tuple, bot: tuple, mode: str = "RGB") -> Image.Image:
    col = Image.new(mode, (1, h))
    col.putdata([tuple(int(top[k] + (bot[k] - top[k]) * y / max(h - 1, 1)) for k in range(3))
                 for y in range(h)])
    return col.resize((w, h))


@functools.lru_cache(maxsize=16)
def _fade_mask(w: int, h: int) -> Image.Image:
    start = int(h * 0.55)
    col = Image.new("L", (1, h))
    col.putdata([0 if y < start else int(215 * (y - start) / (h - start)) for y in range(h)])
    return col.resize((w, h))


@functools.lru_cache(maxsize=16)
@functools.lru_cache(maxsize=64)
def _round_mask(w: int, h: int) -> Image.Image:
    """Rounded-corner mask, drawn large and scaled down so the curve is smooth."""
    k = 4
    m = Image.new("L", (w * k, h * k), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w * k - 1, h * k - 1], radius=12 * k, fill=255)
    return m.resize((w, h), Image.LANCZOS)


def _fit_text(text: str, font, max_w: float) -> str:
    if font.getlength(text) <= max_w:
        return text
    while text and font.getlength(text + "…") > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def _latin_name(text: str) -> str:
    """Drop text the shop font can't draw (e.g. Japanese subtitles in song names)."""
    import re
    t = re.sub(r"\s*[(\[（【][^)\]）】]*[^\x00-\u024F][^)\]）】]*[)\]）】]", "", text)
    t = re.sub(r"[^\x00-\u024F\u2018-\u201F\u2026]", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    if t.count("(") != t.count(")"):          # a bracket whose partner was dropped
        t = re.sub(r"\s*[()]\s*", " ", t).strip()
    return t or text


def _wrap_name(text: str, font, max_w: float, max_lines: int = 2) -> list:
    """Word-wrap a name onto up to max_lines lines; the last one is cut with …"""
    words, lines = text.split(), []
    while words and len(lines) < max_lines:
        line = words.pop(0)
        while words and font.getlength(line + " " + words[0]) <= max_w:
            line += " " + words.pop(0)
        lines.append(line)
    if words:
        lines[-1] += " " + " ".join(words)
    if lines:
        lines[-1] = _fit_text(lines[-1], font, max_w)
    return [_fit_text(l, font, max_w) for l in lines] or [""]


def tile_badge(item: dict, today_str: str) -> tuple:
    """(label, rgb) for a tile's pill — banner, LEAVING TODAY or NEW — or ('', …)."""
    return _tile_badge(item, today_str)


def tile_name(item: dict) -> str:
    """Display name with anything the shop font can't draw removed."""
    return _latin_name(item.get("name", ""))


def vbucks_icon(size: int):
    return _get_vbucks_icon(size)


def _tile_badge(item: dict, today_str: str) -> tuple[str, tuple]:
    if item["banner"]:
        return item["banner"].upper(), (255, 255, 255)
    out = item["out"][:10]
    if out and today_str:
        try:
            days = (datetime.strptime(out, "%Y-%m-%d")
                    - datetime.strptime(today_str, "%Y-%m-%d")).days
            # outDate is the last day at 23:59, so same date means leaving today
            if days <= 0:
                return "LEAVING TODAY", (255, 214, 0)
        except ValueError:
            pass
    if item["in"] and item["in"] == today_str:
        return "NEW", (55, 220, 195)
    return "", (0, 0, 0)


def _column_tile(item: dict, w: int, h: int, fonts: dict, today_str: str,
                 text: bool = True) -> Image.Image:
    colors = item.get("colors") or {}
    tile = _vgradient(w, h, _parse_color(colors.get("color1", "888888ff")),
                      _parse_color(colors.get("color3", "222222ff")))

    if item.get("img"):
        try:
            art = Image.open(_cache_path(item["img"])).convert("RGBA")
        except Exception:
            art = None
        if art:
            # Renders carry lots of empty space around the subject — trim it so
            # bundles and featured items fill their tile like they do in-game
            # (wide tiles only — single tiles already fill well untrimmed)
            if w > h:
                bbox = art.getchannel("A").getbbox()
                if bbox:
                    art = art.crop(bbox)
            iw, ih = art.size
            # Fill the tile, but never zoom so far that the subject gets lost
            cover = max(w / iw, h / ih)
            # Solid art (car showroom shots) has its own background: always fill
            solid = art.getchannel("A").getextrema()[0] == 255
            s = cover if solid else min(cover, min(w / iw, h / ih) * 1.65)
            nw, nh = max(1, round(iw * s)), max(1, round(ih * s))
            art = art.resize((nw, nh), RESAMPLE)
            x = (w - nw) // 2
            # Keep heads in frame: wide tiles crop only from the bottom (the
            # name/price fade sits there); tall ones mostly from the bottom
            if nh <= h:
                y = (h - nh) // 2
            else:
                y = -((nh - h) // 2) if solid else 0 if w > h else -((nh - h) // 5)
            tile.paste(art, (x, y), art)

    tile.paste((0, 0, 0), (0, 0, w, h), _fade_mask(w, h))
    if not text:            # the GUI draws its own (Retina-sharp) text on top
        return tile

    d       = ImageDraw.Draw(tile)
    x0      = 8
    price_y = h - 9
    lines   = _wrap_name(_latin_name(item["name"]), fonts["name"], w - 16)
    line_h  = round(fonts["name"].size * 0.95)
    name_y  = price_y - 22 - line_h * (len(lines) - 1)
    for i, ln in enumerate(lines):
        d.text((x0, name_y + i * line_h), ln, font=fonts["name"], fill="white", anchor="ls")

    px   = x0
    icon = _get_vbucks_icon(15)
    if icon:
        tile.paste(icon, (px, price_y - 14), icon)
        px += 19
    price_s = f"{item['price']:,}"
    d.text((px, price_y), price_s, font=fonts["price"], fill="white", anchor="ls")
    if item["regular"] > item["price"]:
        rx  = px + fonts["price"].getlength(price_s) + 7
        reg = f"{item['regular']:,}"
        d.text((rx, price_y), reg, font=fonts["small"], fill=(190, 190, 190), anchor="ls")
        d.line([(rx, price_y - 5), (rx + fonts["small"].getlength(reg), price_y - 5)],
               fill=(190, 190, 190), width=2)

    label, badge_col = _tile_badge(item, today_str)
    if label:
        label = _fit_text(label, fonts["badge"], w - 26)
        by    = name_y - 21
        d.rounded_rectangle([x0, by - 14, x0 + fonts["badge"].getlength(label) + 10, by + 3],
                            radius=4, fill=badge_col)
        d.text((x0 + 5, by - 1), label, font=fonts["badge"], fill=(15, 15, 15), anchor="ls")

    return tile


def build_columns_image(shop_dir: str, n_cols: int = 6) -> Image.Image:
    """Compact multi-column layout of the whole shop.

    Every column shares one row grid, so tiles line up across columns and
    section titles sit in the gap above their first row. The shop reads as one
    stream top-to-bottom, left-to-right: a section that reaches the bottom of a
    column carries on at the top of the next (its title isn't repeated), which
    keeps all columns the same height.
    """
    layout_path = os.path.join(shop_dir, "shop_layout.json")
    if not os.path.exists(layout_path):
        raise ValueError("Columns needs layout data — generate the shop again to enable it.")
    with open(layout_path) as f:
        layout = json.load(f)
    today_str = layout.get("date", "")
    # "Other" holds offers with no shop section — they aren't in the in-game rows
    sections = [s for s in layout.get("sections", [])
                if s.get("items") and s.get("name", "").strip().lower() != "other"]
    if not sections:
        raise ValueError("No shop items found in layout data.")

    tw, th   = _COL_TILE_W, _COL_TILE_H
    gap      = _COL_GAP
    pitch    = th + _COL_ROW_GAP          # one grid row: tile + title-sized gap
    unit     = tw + gap
    col_w    = _COL_UNITS * unit - gap

    font_path = _SHOP_FONT if os.path.exists(_SHOP_FONT) else None
    fonts = {k: load_font(font_path, sz) for k, sz in (
        ("name", 18), ("price", 18), ("small", 14), ("badge", 12), ("sec", 34))}

    # Cache may have been pruned for older shops — re-download any missing art
    os.makedirs("cache", exist_ok=True)
    urls    = {it["img"] for s in sections for it in s["items"] if it.get("img")}
    missing = [u for u in urls if not os.path.exists(_cache_path(u))]
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(lambda u: _download_image(u, _cache_path(u)), missing))

    # Pack each section into full rows: an item goes into the first earlier row
    # of its section with room, so a wide tile never leaves a hole behind it.
    rows: list = []          # [(section_name or None, [(item, slot, width), ...])]
    for s in sections:
        sec_rows: list = []  # [[used, [(item, slot, w)], group]]
        for it in s["items"]:
            w = max(1, min(_COL_UNITS, it.get("width", 1)))
            g = it.get("group", 0)
            # Each in-game row group gets its own rows (first-fit inside the group)
            for r in sec_rows:
                if r[2] == g and r[0] + w <= _COL_UNITS:
                    r[1].append((it, r[0], w))
                    r[0] += w
                    break
            else:
                sec_rows.append([w, [(it, 0, w)], g])
        for i, (_, cells, _g) in enumerate(sec_rows):
            rows.append((s["name"] if i == 0 else None, cells))

    n_cols   = max(1, min(n_cols, len(rows)))
    per_col  = math.ceil(len(rows) / n_cols)
    cols     = [rows[i:i + per_col] for i in range(0, len(rows), per_col)]

    pad   = _COL_PAD
    top   = pad + _COL_ROW_GAP            # room for a title above the first row
    W     = 2 * pad + len(cols) * col_w + (len(cols) - 1) * _COL_GUTTER
    H     = top + per_col * pitch - _COL_ROW_GAP + pad
    canvas = Image.new("RGB", (W, H), _COL_BG)
    d = ImageDraw.Draw(canvas)

    for ci, col in enumerate(cols):
        x0 = pad + ci * (col_w + _COL_GUTTER)
        for ri, (title, cells) in enumerate(col):
            y = top + ri * pitch
            if title:
                d.text((x0 + 1, y - 9), _fit_text(title.upper(), fonts["sec"], col_w),
                       font=fonts["sec"], fill="white", anchor="ls")
            for it, slot, w in cells:
                tile = _column_tile(it, w * unit - gap, th, fonts, today_str)
                canvas.paste(tile, (x0 + slot * unit, y), _round_mask(*tile.size))

    return canvas


# ── public: jam tracks fetch (used by JamTracksPage) ─────────────────────────

def fetch_jam_tracks(language: str = "en") -> list[dict]:
    """
    Fetch today's shop and return a list of jam track metadata dicts, each with:
      title, artist, albumArt, price, spotify, appleMusic
    Raises when the shop request fails.
    """
    from urllib.parse import quote as _url_quote

    data = _get_json(f"{FORTNITE_API}/v2/shop", params={"language": language})
    if not data:
        raise RuntimeError("Could not fetch Jam Tracks.")

    entries = (data.get("data") or {}).get("entries", [])
    tracks_out = []

    for entry in entries:
        if not _is_jam_entry(entry):
            continue
        track  = (entry.get("tracks") or [{}])[0]
        title  = track.get("title", "")
        artist = track.get("artist", "")
        art    = track.get("albumArt", "")
        price  = entry.get("finalPrice", 500)

        if not title and not art:
            continue  # skip empty

        q = _url_quote(f"{title} {artist}".strip())
        tracks_out.append({
            "title":      title,
            "artist":     artist,
            "albumArt":   art,
            "price":      price,
            "spotify":    f"https://open.spotify.com/search/{q}",
            "appleMusic": f"https://music.apple.com/search?term={q}",
            **{k: track.get(k) for k in ("releaseYear", "bpm", "duration", "difficulty",
                                         "album", "genres", "added")},
            "outDate":    entry.get("outDate"),
        })

    return tracks_out


# ── public: shop-hash watcher ─────────────────────────────────────────────────

def load_layout(shop_dir: str) -> Optional[dict]:
    """Return shop_layout.json for a dated shop folder, or None if it has none."""
    try:
        with open(os.path.join(shop_dir, "shop_layout.json")) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def load_history() -> dict:
    """{cosmetic_id: [YYYY-MM-DD, ...]} of every shop day this app has recorded."""
    return _load_history()


def shop_post_text(shop_dir: str, creator_code: str = "") -> str:
    """Ready-to-post text for a merged shop image: date, item count, last-seen
    stats from this app's shop history, and the shop link (with creator code)."""
    layout = load_layout(shop_dir) or {}
    day    = layout.get("date") or os.path.basename(shop_dir)
    try:
        today    = datetime.strptime(day, "%Y-%m-%d")
        date_txt = today.strftime("%A, %B %d, %Y")
    except ValueError:
        today, date_txt = None, day
    items = [it for s in layout.get("sections", [])
             if s.get("name", "").strip().lower() != "other" for it in s.get("items", [])]

    # Last seen = days since the offer was last in the shop before today.
    # Offers whose run started earlier were in yesterday's shop → 1 day.
    # Brand-new offers (never in the shop before) are left out.
    hist, gaps = load_history(), []
    for it in items:
        start = it.get("in") or day
        if start < day:
            gaps.append(1)
            continue
        past  = [c["last_seen"] for c in it.get("items", []) if c.get("last_seen")]
        if not any(c.get("has_history") for c in it.get("items", [])):
            past = [d for c in it.get("items", []) for d in hist.get(c.get("id"), []) if d < start]
        if past and today:
            try:
                gaps.append((today - datetime.strptime(max(past), "%Y-%m-%d")).days)
            except ValueError:
                pass

    def days(n):
        return f"{n} day{'s' if n != 1 else ''}"

    code  = creator_code.strip()
    lines = [f"#Fortnite Item Shop | {date_txt}!", ""]
    if code:
        lines += [f'Consider using code "{code}" to support me! #EpicPartner', ""]
    lines.append(f"Total Items: {len(items)}")
    if gaps:
        lines += [f"Max Last Seen: {days(max(gaps))}",
                  f"Min Last Seen: {days(min(gaps))}",
                  f"Average of Last Seen items: {sum(gaps) / len(gaps):.1f} days"]
    url = "https://fortnite.com/item-shop"
    if code:
        from urllib.parse import quote
        url += f"?creator-code={quote(code)}"
    lines += ["", f"🔗 AVAILABLE HERE: {url}"]
    return "\n".join(lines)


# ── New items / rare returns images ─────────────────────────────────────────
def preview_layout(language: str = "en") -> Optional[dict]:
    """Today's shop in shop_layout.json's shape, straight from the API: no images
    downloaded and nothing written. Used for counts before the shop is generated."""
    data = _get_json(f"{FORTNITE_API}/v2/shop",
                     params={"language": language, "responseFlags": 4})
    body = (data or {}).get("data") or {}
    if not body.get("entries"):
        return None
    sections: dict = {}
    seen: set = set()
    for entry in body["entries"]:
        oid = entry.get("offerId") or entry.get("id")
        if oid:
            if oid in seen:
                continue
            seen.add(oid)
        name = ((entry.get("layout") or {}).get("name") or "Other").strip()
        low  = name.lower()
        if any(k in low for k in ("jam track", "music")):
            name, low = "Jam Tracks", "jam tracks"
        # same entries generate_shop keeps in its layout
        if _is_jam_entry(entry):
            if low == "jam tracks":
                continue
        elif _entry_name(entry) == "Unknown" and _best_image_url(entry) is None:
            continue
        sections.setdefault(low, (name, []))[1].append(entry)
    return {"date": (body.get("date") or "")[:10], "sections": [
        _layout_section(name, [_layout_item(entry) for entry in entries], entries)
        for name, entries in sections.values()
    ]}


def special_items(shop_dir: str, kind: str, min_days: int = 180,
                  layout: Optional[dict] = None) -> list:
    """Offers that entered the shop today and are either brand new (kind='new':
    none of their items was ever sold before) or back after at least min_days
    (kind='returns'). Returns [(item, days_or_None)], best first. Pass a layout
    to use it instead of reading shop_dir."""
    layout = layout or load_layout(shop_dir) or {}
    day    = layout.get("date") or ""
    try:
        today = datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        return []
    out, seen = [], set()
    if kind == "leaving":
        for s in layout.get("sections", []):
            if s.get("name", "").strip().lower() == "other":
                continue
            for it in s.get("items", []):
                end = (it.get("out") or "")[:10]
                if not end or end > day or it.get("offer") in seen:
                    continue
                seen.add(it.get("offer"))
                try:
                    stay = (today - datetime.strptime(it.get("in") or day, "%Y-%m-%d")).days + 1
                except ValueError:
                    stay = 1
                out.append((it, max(1, stay)))
        out.sort(key=lambda x: (-(x[0].get("price") or 0), -x[1]))
        return out
    for s in layout.get("sections", []):
        if s.get("name", "").strip().lower() == "other":
            continue
        for it in s.get("items", []):
            cos = it.get("items") or []
            if it.get("in") != day or not cos or it.get("offer") in seen:
                continue
            if not all(c.get("has_history") for c in cos):
                continue                      # older shop data: can't tell
            seen.add(it.get("offer"))
            last = [c["last_seen"] for c in cos if c.get("last_seen")]
            if kind == "new" and not last:
                out.append((it, None))
            elif kind == "returns" and last:
                gap = (today - datetime.strptime(max(last), "%Y-%m-%d")).days
                if gap >= min_days:
                    out.append((it, gap))
    if kind == "returns":
        out.sort(key=lambda x: -x[1])
    else:
        out.sort(key=lambda x: -(x[0].get("price") or 0))
    return out


def _special_tile(item: dict, days, w: int, h: int, today_str: str, fonts: dict,
                  unit: str = "DAYS", num_color: tuple = (255, 214, 0)) -> Image.Image:
    """Tall shop-style card with a stat chip: 'NEW' or a number of days
    (days away for rare returns, days in the shop for leaving today)."""
    tile = _column_tile(item, w, h, None, today_str, text=False).convert("RGBA")
    d    = ImageDraw.Draw(tile)
    x0   = 14
    # stat chip, top-left
    if days is None:
        chip_txt, chip_bg, chip_fg = "NEW", (55, 220, 195), (12, 24, 40)
        cw = fonts["chip"].getlength(chip_txt) + 28
        d.rounded_rectangle([x0, 14, x0 + cw, 14 + 44], radius=10, fill=chip_bg)
        d.text((x0 + 14, 14 + 33), chip_txt, font=fonts["chip"], fill=chip_fg, anchor="ls")
    else:
        num = f"{days:,}"
        if days == 1:
            unit = unit.replace("DAYS", "DAY")
        nw  = fonts["num"].getlength(num)
        lw  = fonts["unit"].getlength(unit)
        cw  = max(nw, lw) + 28
        d.rounded_rectangle([x0, 14, x0 + cw, 14 + 78], radius=12, fill=(12, 20, 48, 225))
        d.text((x0 + cw / 2, 14 + 46), num, font=fonts["num"], fill=num_color, anchor="ms")
        d.text((x0 + cw / 2, 14 + 68), unit, font=fonts["unit"], fill=(200, 210, 235), anchor="ms")
    # name (up to two lines) + price, bottom-left
    base  = h - 16
    lines = _wrap_name(_latin_name(item.get("name", "")), fonts["name"], w - 2 * x0)
    lh    = round(fonts["name"].size * 0.98)
    y     = base - 34 - lh * (len(lines) - 1)
    for i, ln in enumerate(lines):
        d.text((x0, y + i * lh), ln, font=fonts["name"], fill="white", anchor="ls")
    px   = x0
    icon = _get_vbucks_icon(24)
    if icon:
        tile.paste(icon, (px, base - 22), icon)
        px += 30
    price = f"{item.get('price', 0):,}"
    d.text((px, base), price, font=fonts["price"], fill="white", anchor="ls")
    if (item.get("regular") or 0) > (item.get("price") or 0):
        rx  = px + fonts["price"].getlength(price) + 10
        reg = f"{item['regular']:,}"
        d.text((rx, base), reg, font=fonts["small"], fill=(190, 190, 190), anchor="ls")
        d.line([(rx, base - 8), (rx + fonts["small"].getlength(reg), base - 8)],
               fill=(190, 190, 190), width=2)
    tile.putalpha(_round_mask(w, h))
    return tile


def build_special_image(shop_dir: str, kind: str, min_days: int = 180,
                        creator_code: str = "") -> Image.Image:
    """'New Items' or 'Rare Returns' image for today's shop, in FNLeak's shop style."""
    items = special_items(shop_dir, kind, min_days)
    if not items:
        raise ValueError("No new items in today's shop." if kind == "new" else
                         "Nothing is leaving the shop today." if kind == "leaving" else
                         f"Nothing came back after {min_days}+ days today.")
    layout = load_layout(shop_dir) or {}
    day    = layout.get("date", "")
    n      = len(items)
    # up to 6 per row, rows as even as possible (7 → 4+3, not 6+1)
    cols   = max(3, math.ceil(n / math.ceil(n / 6)))
    rows   = math.ceil(n / cols)
    TW, TH, gap, pad = 260, 410, 20, 64
    W = 2 * pad + cols * TW + (cols - 1) * gap
    fp = _SHOP_FONT if os.path.exists(_SHOP_FONT) else None
    fonts = {"name": load_font(fp, 30), "price": load_font(fp, 30), "small": load_font(fp, 22),
             "chip": load_font(fp, 30), "num": load_font(fp, 42), "unit": load_font(fp, 18)}

    try:
        date_txt = datetime.strptime(day, "%Y-%m-%d").strftime("%B %d, %Y").replace(" 0", " ")
    except ValueError:
        date_txt = day
    title = {"new": "NEW ITEMS", "leaving": "LEAVING TODAY"}.get(kind, "RARE RETURNS")
    sub   = {"new": "First time ever in the Item Shop",
             "leaving": "Last chance before the shop resets"}.get(
                 kind, f"Back after {min_days}+ days away")
    accent = {"new": (55, 220, 195), "leaving": (255, 112, 92)}.get(kind, (255, 214, 0))
    f_kick, f_sub = load_font(fp, 34), load_font(fp, 44)
    tsize = 120
    f_title = load_font(fp, tsize)
    code = creator_code.strip()
    f_code = load_font(fp, 36)
    code_w = (f_code.getlength(f"CODE {code.upper()}") + 140) if code else 0
    while f_title.getlength(title) > W - 2 * pad - 30 - code_w and tsize > 60:
        tsize -= 6
        f_title = load_font(fp, tsize)
    # Few items make a narrow image: widen it until the date and the code pill sit
    # side by side, and grow the cards to fill the extra width
    kicker = f"FORTNITE ITEM SHOP  ·  {date_txt.upper()}"
    if code:
        chip_w = (f_code.getlength(f"CODE {code.upper()}") + 40
                  + f_code.getlength("#AD") + 24)
        need = math.ceil(2 * pad + f_kick.getlength(kicker) + 40 + chip_w)
        if need > W:
            TW = (need - 2 * pad - (cols - 1) * gap) // cols
            TH = round(TW * 410 / 260)
            W  = 2 * pad + cols * TW + (cols - 1) * gap
    head_h = pad + 44 + tsize + 64 + 40
    H = head_h + rows * TH + (rows - 1) * gap + pad

    canvas = _vgradient(W, H, (12, 26, 72), (26, 61, 150))
    d = ImageDraw.Draw(canvas)
    # header: kicker line, accent bar + big title, subtitle
    d.text((pad, pad + 30), kicker, font=f_kick, fill=(170, 196, 245), anchor="ls")
    ty = pad + 44 + tsize
    d.rounded_rectangle([pad, ty - tsize * 0.78, pad + 12, ty], radius=6, fill=accent)
    d.text((pad + 30, ty), title, font=f_title, fill="white", anchor="ls")
    d.text((pad + 30, ty + 56), sub, font=f_sub, fill=accent, anchor="ls")
    # creator code chip, top-right
    if code:
        ct  = f"CODE {code.upper()}"
        cw  = f_code.getlength(ct) + 40 + f_code.getlength("#AD") + 24
        x1, y1 = W - pad - cw, pad
        d.rounded_rectangle([x1, y1, W - pad, y1 + 64], radius=32, outline="white", width=3)
        d.text((x1 + 22, y1 + 45), ct, font=f_code, fill="white", anchor="ls")
        d.text((W - pad - 22, y1 + 45), "#AD", font=f_code, fill=accent, anchor="rs")

    for i, (it, days) in enumerate(items):
        r, c = divmod(i, cols)
        if kind == "leaving":
            tile = _special_tile(it, days, TW, TH, day, fonts, "DAYS IN", accent)
        else:
            tile = _special_tile(it, days, TW, TH, day, fonts)
        canvas.paste(tile, (pad + c * (TW + gap), head_h + r * (TH + gap)), tile)
    return canvas


def special_post_text(shop_dir: str, kind: str, min_days: int = 180,
                      creator_code: str = "") -> str:
    items = special_items(shop_dir, kind, min_days)
    layout = load_layout(shop_dir) or {}
    try:
        date_txt = datetime.strptime(layout.get("date", ""), "%Y-%m-%d").strftime("%A, %B %d, %Y")
    except ValueError:
        date_txt = layout.get("date", "")
    code  = creator_code.strip()
    if kind == "new":
        lines = [f"#Fortnite New Items | {date_txt}!", ""]
    elif kind == "leaving":
        lines = [f"#Fortnite Leaving Today | {date_txt}!", ""]
    else:
        lines = [f"#Fortnite Rare Returns | {date_txt}!", ""]
    if code:
        lines += [f'Consider using code "{code}" to support me! #EpicPartner', ""]
    if kind == "new":
        lines.append(f"New Items: {len(items)}")
    elif kind == "leaving":
        lines.append(f"Leaving tonight: {len(items)}")
        if items:
            it, days = max(items, key=lambda x: x[1])
            lines.append(f"Longest stay: {_latin_name(it.get('name', ''))} "
                         f"({days:,} day{'s' if days != 1 else ''})")
    else:
        lines.append(f"Back after {min_days}+ days: {len(items)}")
        if items:
            it, days = items[0]
            lines.append(f"Longest wait: {_latin_name(it.get('name', ''))} ({days:,} days)")
    url = "https://fortnite.com/item-shop"
    if code:
        from urllib.parse import quote
        url += f"?creator-code={quote(code)}"
    lines += ["", f"🔗 AVAILABLE HERE: {url}"]
    return "\n".join(lines)


def ensure_art(items: list) -> None:
    """Download any tile art missing from the cache (older shops may be pruned)."""
    os.makedirs("cache", exist_ok=True)
    urls = {it["img"] for it in items if it.get("img")}
    missing = [u for u in urls if not os.path.exists(_cache_path(u))]
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(lambda u: _download_image(u, _cache_path(u)), missing))


@functools.lru_cache(maxsize=4)
def _tile_fonts(scale: float) -> dict:
    font_path = _SHOP_FONT if os.path.exists(_SHOP_FONT) else None
    return {k: load_font(font_path, max(8, round(sz * scale))) for k, sz in (
        ("name", 17), ("price", 17), ("small", 13), ("badge", 12))}


def render_tile(item: dict, w: int, h: int, today_str: str, text: bool = True) -> Image.Image:
    """One shop tile (art, name, price, badge) at any size, rounded corners.
    text=False leaves out the name/price/badge so the caller can draw them."""
    fonts = _tile_fonts(round(h / 210, 2)) if text else None
    tile  = _column_tile(item, w, h, fonts, today_str, text).convert("RGBA")
    tile.putalpha(_round_mask(w, h))
    return tile


# ── jam track cards for the in-app Jam Tracks page ───────────────────────────
_OPEN_SANS = os.path.join("fonts", "OpenSans-Regular.ttf")


@functools.lru_cache(maxsize=2)
def _jam_fonts() -> dict:
    title = _SHOP_FONT if os.path.exists(_SHOP_FONT) else None
    body  = _OPEN_SANS if os.path.exists(_OPEN_SANS) else None
    return {"title": load_font(title, 19), "artist": load_font(body, 13),
            "price": load_font(title, 16)}


def jam_art_path(url: str) -> str:
    """Disk-cache path for a jam track's album art (shared with the shop cache)."""
    return _cache_path(url)


def fetch_jam_art(urls: list, progress_cb=None) -> None:
    """Download missing album art 16 at a time; progress_cb(done, total)."""
    os.makedirs("cache", exist_ok=True)
    missing = [u for u in dict.fromkeys(urls) if u and not os.path.exists(_cache_path(u))]
    if not missing:
        return
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        futs = [pool.submit(_download_image, u, _cache_path(u)) for u in missing]
        for i, _ in enumerate(concurrent.futures.as_completed(futs), 1):
            if progress_cb:
                progress_cb(i, len(missing))


def render_jam_card(track: dict, w: int = 216, h: int = 292,
                    bg: tuple = (30, 30, 30), text: bool = True) -> Image.Image:
    """One Jam Track card (art, title, artist, price) as a single RGB image.
    text=False leaves out the title/artist/price so the caller can draw them."""
    pad, art_s = 12, w - 24
    card = Image.new("RGB", (w, h), bg)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=12, fill=255)
    out = Image.new("RGB", (w, h), (20, 20, 20))      # page background behind the corners
    out.paste(card, (0, 0), mask)

    art = None
    url = track.get("albumArt")
    if url and os.path.exists(_cache_path(url)):
        try:
            art = Image.open(_cache_path(url)).convert("RGB").resize((art_s, art_s), RESAMPLE)
        except Exception:
            art = None
    if art is None:
        art = Image.new("RGB", (art_s, art_s), (17, 17, 17))
        ImageDraw.Draw(art).text((art_s // 2, art_s // 2), "♪", fill=(90, 90, 90),
                                 anchor="mm", font=load_font(_OPEN_SANS if os.path.exists(_OPEN_SANS) else None, 48))
    out.paste(art, (pad, pad), _round_mask(art_s, art_s))
    if not text:
        out = out.convert("RGBA")          # see-through corners for the hover ring
        out.paste(card, (0, 0))
        out.paste(art, (pad, pad), _round_mask(art_s, art_s))
        out.putalpha(_round_mask(w, h))
        return out

    f, d = _jam_fonts(), ImageDraw.Draw(out)
    y = pad + art_s + 12
    d.text((pad, y), _fit_text(track.get("title") or "Unknown", f["title"], w - 2 * pad),
           font=f["title"], fill=(240, 236, 230), anchor="lt")
    d.text((pad, y + 26), _fit_text(track.get("artist") or "", f["artist"], w - 2 * pad),
           font=f["artist"], fill=(140, 140, 140), anchor="lt")
    px, py = pad, h - pad - 2
    icon = _get_vbucks_icon(16)
    if icon:
        out.paste(icon, (px, py - 15), icon)
        px += 21
    d.text((px, py), f"{track.get('price', 500):,}", font=f["price"],
           fill=(240, 236, 230), anchor="ls")
    return out
