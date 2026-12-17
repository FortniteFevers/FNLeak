"""Saved copies of the game's hotfix files, so a change can be read against the
version before it. Mirrors V1's ALmodules/epic_data.py hotfix history."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import difflib
import json
import os
import re

from backend import ROOT, epic_ini, epic_views

HOTFIX_DIR = ROOT / "cache" / "epic_hotfix"
CATALOG_PATH = HOTFIX_DIR / "_catalog.json"
MAX_VERSIONS = 30
_VERSION_NAME = re.compile(r"^\d{8}T\d{4}_[0-9a-f]*\.txt$")


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", name or "")


def catalog() -> list:
    """Every hotfix file last seen in a check: [{name, length, uploaded, status, versions}],
    changed files first, then by upload time. Empty until the first signed-in check."""
    try:
        return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def versions(name: str) -> list:
    """Saved copies of a hotfix file, newest first: [{'label', 'path'}]."""
    if not name or name in (".", ".."):
        return []
    folder = HOTFIX_DIR / _safe(name)
    try:
        files = sorted((p for p in folder.iterdir() if _VERSION_NAME.match(p.name) and p.is_file()),
                       key=lambda p: p.name, reverse=True)
    except OSError:
        return []
    out = []
    for f in files:
        stamp = f.name.split("_")[0]
        try:
            label = datetime.strptime(stamp, "%Y%m%dT%H%M").strftime("%b %d, %H:%M").replace(" 0", " ")
        except ValueError:
            label = stamp
        out.append({"label": label, "path": str(f)})
    return out


def read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def detail(name: str, index: int = 0, context: int = 4) -> dict:
    """Everything the file reader needs for version `index`, computed in one pass
    (one directory listing, two file reads): the unified diff, the readable entries,
    and the whole text with which of its lines were added or changed since the
    version before it."""
    found = versions(name)
    if index >= len(found):
        return {"versions": [v["label"] for v in found], "index": 0,
                "diff": [], "entries": [], "text": "", "added": []}
    new_text = read_text(found[index]["path"])
    new_lines = new_text.splitlines()
    old_lines = read_text(found[index + 1]["path"]).splitlines() if index + 1 < len(found) else []

    diff = list(difflib.unified_diff(old_lines, new_lines, "before", "after", lineterm="", n=context))

    if index + 1 >= len(found):
        added = list(range(len(new_lines)))
    else:
        added = []
        for tag, _, _, b1, b2 in difflib.SequenceMatcher(None, old_lines, new_lines).get_opcodes():
            if tag in ("insert", "replace"):
                added.extend(range(b1, b2))

    entries = []
    if diff:
        sections, here = [], ""
        for line in new_lines:
            if line.startswith("[") and line.rstrip().endswith("]"):
                here = line.strip()
            sections.append(here)
        entries = epic_ini.entries(diff, lambda n: sections[min(max(n - 1, 0), len(sections) - 1)]
                                   if sections else "")

    return {"versions": [v["label"] for v in found], "index": index,
            "diff": diff, "entries": entries, "text": new_text, "added": added}


def save(session) -> list:
    """Download any hotfix file whose content changed since the last saved copy, and
    refresh the on-disk catalog (status/size/version count) for every known file.
    Returns the fresh catalog. Safe to call often: an unchanged file costs one cheap
    listing call and no download."""
    listing = session.get_json(epic_views.FN + "/cloudstorage/system")
    first_run = not HOTFIX_DIR.exists() or not any(HOTFIX_DIR.iterdir())

    def one(entry):
        name = entry.get("filename")
        length, uploaded = entry.get("length", 0), entry.get("uploaded", "")
        digest = entry.get("hash256") or entry.get("hash") or ""
        unique = entry.get("uniqueFilename")
        if not name or not unique:
            return None
        folder = HOTFIX_DIR / _safe(name)
        have = versions(name)
        tail = digest[:8]
        if have and have[0]["path"].endswith(f"_{tail}.txt"):
            return {"name": name, "length": length, "uploaded": uploaded, "status": "same",
                    "versions": len(have)}
        try:
            r = session.call("GET", f"{epic_views.FN}/cloudstorage/system/{unique}")
            r.raise_for_status()
        except Exception:
            # Keep reporting the last good copy rather than dropping the file from view.
            return {"name": name, "length": length, "uploaded": uploaded, "status": "same",
                    "versions": len(have)} if have else None
        try:
            when = datetime.fromisoformat((uploaded or "").replace("Z", "+00:00"))
        except ValueError:
            when = datetime.now(timezone.utc)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{when.strftime('%Y%m%dT%H%M')}_{tail}.txt"
        try:
            path.write_text(r.content.decode("utf-8", "replace"), encoding="utf-8")
            (folder / "_name.txt").write_text(name, encoding="utf-8")
        except OSError:
            return {"name": name, "length": length, "uploaded": uploaded, "status": "same",
                    "versions": len(have)} if have else None
        for old in versions(name)[MAX_VERSIONS:]:
            try:
                os.remove(old["path"])
            except OSError:
                pass
        status = "same" if first_run else ("new" if not have else "changed")
        return {"name": name, "length": length, "uploaded": uploaded, "status": status,
                "versions": len(versions(name))}

    with ThreadPoolExecutor(8) as pool:
        rows = [r for r in pool.map(one, listing) if r]
    rows.sort(key=lambda f: f["uploaded"], reverse=True)
    rows.sort(key=lambda f: f["status"] == "same")
    HOTFIX_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CATALOG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CATALOG_PATH)
    return rows
