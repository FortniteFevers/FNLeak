"""epic_ini.py — turn the raw lines of an .ini change into something a person can read.

A hotfix line like
    +TextReplacements=(Category=Game, Namespace="", Key="76CA…", NativeString="Harvest…")
becomes a heading (what kind of entry, added or removed or changed) plus one
"field  value" line each. Quoted JSON inside a value is unpacked as well.
"""
import json
import re

# the field that best says what an entry is about, in order of preference
HEADLINE = ("NativeString", "QuestTemplateId", "PlaylistName", "DisplayName", "Name", "Id",
            "ItemDefinition", "Key")
LONG = 400


def _split(body: str):
    """Split "a=1, b=\"x,y\", c=(d=2)" at the top-level commas."""
    parts, depth, quoted, esc, cur = [], 0, False, False, []
    for ch in body:
        if esc:
            esc = False
        elif ch == "\\" and quoted:
            esc = True
        elif ch == '"':
            quoted = not quoted
        elif not quoted:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif ch == "," and depth == 0:
                parts.append("".join(cur))
                cur = []
                continue
        cur.append(ch)
    if "".join(cur).strip():
        parts.append("".join(cur))
    return parts


def _unquote(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] == '"':
        v = v[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return v


def parse_value(value: str):
    """A struct "(a=1,b=2)" -> [(a, 1), (b, 2)]; anything else -> None."""
    value = value.strip()
    if not (value.startswith("(") and value.endswith(")")):
        return None
    fields = []
    for part in _split(value[1:-1]):
        if "=" not in part:
            return None
        k, v = part.split("=", 1)
        fields.append((k.strip(), _unquote(v)))
    return fields


def _flatten(obj, prefix=""):
    """Nested JSON -> flat (path, text) pairs."""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += _flatten(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out += _flatten(v, f"{prefix}[{i}]")
    else:
        out.append((prefix, json.dumps(obj) if not isinstance(obj, str) else obj))
    return out


def expand(fields):
    """Fields whose value is JSON are replaced by one row per leaf."""
    rows = []
    for k, v in fields:
        s = v.strip()
        if s[:1] in "{[" and s[-1:] in "}]":
            try:
                rows += [(f"{k}.{p}" if p else k, t) for p, t in _flatten(json.loads(s))]
                continue
            except ValueError:
                pass
        sub = parse_value(s)
        if sub:
            rows += [(f"{k}.{a}", b) for a, b in expand(sub)]
        else:
            rows.append((k, v))
    return rows


_LINE = re.compile(r"^([+\-.!]?)([^=\[\]\s][^=]*?)=(.*)$")


def parse_line(text: str):
    """One ini line -> {op, name, value, fields} or None if it is not Name=Value."""
    m = _LINE.match(text.strip())
    if not m:
        return None
    op, name, value = m.groups()
    fields = parse_value(value)
    return {"op": op, "name": name.strip(), "value": value.strip(),
            "fields": expand(fields) if fields is not None else None}


def _identity(p):
    if p["fields"]:
        for want in ("Key", "QuestTemplateId", "Name", "Id", "PlaylistName"):
            for k, v in p["fields"]:
                if k == want:
                    return (p["name"], v)
        return (p["name"], p["fields"][0][1])
    return (p["name"], "")


def headline(p) -> str:
    if p["fields"]:
        d = dict(p["fields"])
        for k in HEADLINE:
            if d.get(k):
                v = d[k]
                return v if len(v) <= 90 else v[:89] + "…"
        return ""
    v = p["value"]
    return _unquote(v) if len(v) <= 90 else _unquote(v)[:89] + "…"


def entries(diff, section_at):
    """Turn unified-diff lines into a list of readable entries.

    diff        lines from epic_data.file_diff
    section_at  function(line_number) -> section header text of the new file
    Each entry: {kind: added|removed|changed, section, name, head, rows}
    rows are (field, old, new); old is None for added and new is None for removed.
    """
    removed, added, number, other = [], [], 0, []
    for line in diff:
        if line.startswith(("---", "+++")):
            continue
        if line.startswith("@@"):
            number = int(re.search(r"\+(\d+)", line).group(1))
            continue
        sign, body = line[:1], line[1:]
        if sign == "-":
            removed.append((number, body))
        elif sign == "+":
            added.append((number, body))
            number += 1
        else:
            number += 1
    gone = {}
    for n, body in removed:
        p = parse_line(body)
        if p:
            gone.setdefault(_identity(p), []).append((n, p))
        else:
            other.append(("removed", n, body))
    out = []
    for n, body in added:
        p = parse_line(body)
        if not p:
            other.append(("added", n, body))
            continue
        before = gone.get(_identity(p))
        old = before.pop(0)[1] if before else None
        if old and old["value"] == p["value"]:
            continue                                  # only the operator or spacing moved
        out.append(_entry("changed" if old else "added", section_at(n), p, old))
    for group in gone.values():
        for n, p in group:
            out.append(_entry("removed", section_at(n), None, p))
    for kind, n, body in other:
        body = body.strip()
        if body and not body.startswith((";", "#")):
            out.append({"kind": kind, "section": section_at(n), "name": "", "head": body, "rows": [],
                        "context": []})
    out.sort(key=lambda e: (e["section"], e["name"]))
    return out


def _entry(kind, section, new, old):
    p = new or old
    rows = []
    if kind == "changed":
        a, b = dict(old["fields"] or [("value", old["value"])]), dict(new["fields"] or [("value", new["value"])])
        for k in list(b) + [k for k in a if k not in b]:
            if a.get(k) != b.get(k):
                rows.append((k, a.get(k), b.get(k)))
    else:
        for k, v in (p["fields"] if p["fields"] is not None else [("value", p["value"])]):
            rows.append((k, v if kind == "removed" else None, v if kind == "added" else None))
    context = []
    if kind == "changed":
        changed = {r[0] for r in rows}
        context = [(k, v) for k, v in (new["fields"] or []) if k not in changed and len(v) <= 90]
    return {"kind": kind, "section": section, "name": p["name"], "head": headline(p),
            "rows": rows, "context": context}


def label(field: str) -> str:
    """NativeString -> Native String; Foo.barBaz[0] stays recognisable."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", field)


def short(value: str) -> str:
    value = value.replace("\n", " ")
    return value if len(value) <= LONG else value[:LONG - 1] + "…"
