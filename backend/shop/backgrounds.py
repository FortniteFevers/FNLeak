"""Section backdrops from Epic's public multiplayer shop content."""
from functools import lru_cache
from time import monotonic
from urllib.parse import urlsplit

import requests

CONTENT_URL = (
    "https://fortnitecontent-website-prod07.ol.epicgames.com/"
    "content/api/pages/fortnite-game/mp-item-shop"
)
CDN_HOSTS = {"cdn2.unrealengine.com", "cdn1.epicgames.com", "cdn2.epicgames.com"}


def _texture(metadata):
    url = (metadata.get("background") or {}).get("customTexture")
    if isinstance(url, str):
        try:
            parsed = urlsplit(url)
        except ValueError:
            return None
        if parsed.scheme == "https" and parsed.netloc in CDN_HOSTS:
            return url
    return None


@lru_cache(maxsize=2)
def _fetch_sections(_time_bucket):
    try:
        response = requests.get(CONTENT_URL, timeout=4)
        response.raise_for_status()
        return response.json()["shopData"]["sections"]
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return []


def apply_backgrounds(layout, sections=None):
    """Decorate a layout only with textures listed for its UTC rotation."""
    day = layout.get("date")
    if not day or all(section.get("background") for section in layout.get("sections", [])):
        return layout
    if sections is None:
        sections = _fetch_sections(int(monotonic() // 300))
    by_id, by_name = {}, {}
    for section in sections or []:
        metadata = section.get("metadata") or {}
        if not any(str(rank.get("startDate", ""))[:10] == day
                   for rank in metadata.get("stackRanks") or []):
            continue
        texture = _texture(metadata)
        section_id = section.get("sectionID")
        if section_id:
            by_id.setdefault(section_id, set()).add(texture)
        name = section.get("displayName")
        if name:
            by_name.setdefault(name.strip().casefold(), []).append(texture)

    for section in layout["sections"]:
        if section.get("background"):
            continue
        ids = section.get("sectionIds") or []
        if ids:
            matches = set().union(*(by_id.get(section_id, {None}) for section_id in ids))
        else:
            # Older archives have no IDs. Only use an unambiguous same-day name.
            names = by_name.get(section["name"].strip().casefold(), [])
            matches = set(names) if len(names) == 1 else set()
        if len(matches) == 1 and (texture := matches.pop()):
            section["background"] = texture
    return layout
