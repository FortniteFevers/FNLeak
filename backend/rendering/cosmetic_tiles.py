"""Original FNLeak 128px tile compositor, independent of Tk."""
import io
import os
from functools import lru_cache

from PIL import Image as PILImage
from . import image_gen

COS_W = 128


def preview_art(url, width):
    with PILImage.open(io.BytesIO(image_gen._icon_bytes(url))) as img:
        return img.convert("RGBA").resize((width, width), PILImage.LANCZOS)


@lru_cache(maxsize=256)
def thumbnail(url, rarity, variants):
    tile = _tile({"images": {"smallIcon": url}, "rarity": {"value": rarity}, "variants": variants})
    output = io.BytesIO()
    tile.save(output, format="PNG")
    return output.getvalue()


RARITY_COLORS = {
    "common": "#6e7480", "uncommon": "#3f8f2e", "rare": "#2d78c4",
    "epic": "#8a3ec4", "legendary": "#c4712a", "mythic": "#b89a2a",
}

# ── cards ─────────────────────────────────────────────────────────────────────
_art_cache: dict = {}


def _cataba(name: str, size: int):
    path = os.path.join("rarities", "cataba", f"{name}.png")
    if (name, size) not in _art_cache:
        img = None
        if os.path.exists(path):
            try:
                img = PILImage.open(path).convert("RGBA").resize((size, size), PILImage.LANCZOS)
            except Exception:
                pass
        _art_cache[(name, size)] = img
    return _art_cache[(name, size)]


def rarity_art(value: str, size: int, front: bool = False):
    """The cards' cataba layers for a rarity (rarities/cataba): the background plus its
    top stripe, or with front=True the bottom wedge that goes over the art. None if
    the folder has nothing for it."""
    key = (value or "common").lower()
    if front:
        layer = _cataba(f"{key}_background", size) or _cataba("common_background", size)
        return layer
    bg = _cataba(key, size) or _cataba("common", size)
    if bg is None:
        return None
    bg = bg.copy()
    return bg


def _plus(size: int):
    """The cards' own "+" (rarities/cataba/PlusSign.png), cropped and enlarged for a
    tile, on a soft dark disc so it reads over any art. A layer the size of the tile."""
    key = ("plus", size)
    if key not in _art_cache:
        layer = None
        try:
            from PIL import ImageDraw
            mark = PILImage.open(os.path.join("rarities", "cataba", "PlusSign.png")).convert("RGBA")
            mark = mark.crop(mark.getbbox()).resize((14, 14), PILImage.LANCZOS)
            layer = PILImage.new("RGBA", (size * 4, size * 4), (0, 0, 0, 0))
            c = (size - 17) * 4
            ImageDraw.Draw(layer).ellipse((c - 36, c - 36, c + 36, c + 36), fill=(0, 0, 0, 150))
            layer = layer.resize((size, size), PILImage.LANCZOS)
            layer.alpha_composite(mark, (size - 17 - 7, size - 17 - 7))
        except Exception:
            layer = None
        _art_cache[key] = layer
    return _art_cache[key]


def _tile(item: dict):
    """The art of one cosmetic: a full square, never cropped (runs off the UI thread)."""
    from PIL import ImageDraw
    from .image_gen import _is_api_placeholder
    imgs = item.get("images") or {}
    url = imgs.get("smallIcon") or imgs.get("icon") or imgs.get("featured")
    series = (item.get("series") or {}).get("colors") or []
    color = ("#" + series[0][:6]) if series else RARITY_COLORS.get(
        (item.get("rarity") or {}).get("value", "").lower(), "#4a4f59")
    W = COS_W
    tile = rarity_art((item.get("rarity") or {}).get("value", ""), W)
    if tile is None:                           # no image for this rarity: a plain two-tone
        top = tuple(int(color[k:k + 2], 16) for k in (1, 3, 5))
        low = tuple(int(c * 0.55) for c in top)
        ramp = PILImage.linear_gradient("L").resize((W, W))
        tile = PILImage.composite(PILImage.new("RGB", (W, W), low),
                                  PILImage.new("RGB", (W, W), top), ramp).convert("RGBA")
    art = None
    try:
        art = preview_art(url, W) if url else None
        if art is not None and _is_api_placeholder(art):
            art = None
    except Exception:
        art = None
    try:
        if art is None:
            art = PILImage.open(os.path.join("assets", "fnleakplaceholder.png")).convert("RGBA")
            art = art.crop(art.getbbox())
    except Exception:
        pass
    if art is not None:
        tile.alpha_composite(art.resize((W, W), PILImage.LANCZOS), (0, 0))
    if item.get("variants"):                   # the same "+" the generated cards carry
        plus = _plus(W)
        if plus is not None:
            tile.alpha_composite(plus, (0, 0))
    # rounded on top, square at the bottom where the caption strip begins; drawn at
    # 4x and shrunk so the corners are smooth
    big = PILImage.new("L", (W * 4, W * 4 + 80), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, W * 4 - 1, W * 4 + 79), 56, fill=255)
    tile.putalpha(big.resize((W, W + 20), PILImage.LANCZOS).crop((0, 0, W, W)))
    return tile
