"""Project world coordinates onto the minimap."""
import math


def project(meta):
    center = meta.get("minimapCenterLocation")
    size = meta.get("sizeCm")
    if not center or not size:
        return []
    angle = math.radians(meta.get("rotationOffset") or 0)
    c, s = math.cos(angle), math.sin(angle)
    points = []
    for p in meta.get("pois") or []:
        pos = p.get("position")
        if not pos or not p.get("name"):
            continue
        east = (pos["y"] - center["y"]) / size
        south = (center["x"] - pos["x"]) / size
        u = .5 + east*c - south*s
        v = .5 + east*s + south*c
        if 0 <= u <= 1 and 0 <= v <= 1:
            tags = (p.get("locationTag") or "").casefold().split(".")
            landmark = "unnamedpoi" in tags or "landmark" in tags
            points.append((p["name"], u, v, landmark))
    return sorted(points)
