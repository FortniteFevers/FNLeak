"""Creator code lookup and public island analytics."""
from datetime import datetime, timedelta, timezone
import re

import requests

CREATORS = "https://fortnite-api.com/v2/creatorcode"
ISLANDS = "https://api.fortnite.com/ecosystem/v1/islands"
METRICS = ("peakCCU", "plays", "uniquePlayers", "minutesPlayed")


def creator(code):
    if not code or len(code) > 64:
        raise ValueError("Enter a creator code.")
    response = requests.get(CREATORS, params={"name": code}, timeout=10)
    if response.status_code == 404:
        return {"found": False}
    response.raise_for_status()
    item = response.json().get("data")
    if not item:
        return {"found": False}
    return {"found": True, "code": item.get("code") or code,
            "active": item.get("status") == "ACTIVE", "verified": bool(item.get("verified")),
            "name": (item.get("account") or {}).get("name")}


def normalize_island(code):
    match = re.fullmatch(r"([0-9]{4})-?([0-9]{4})-?([0-9]{4})", "".join(code.split()))
    if not match:
        raise ValueError("Island codes must contain 12 digits.")
    return "-".join(match.groups())


def daily_metrics(body, day):
    values = {}
    for metric in (*METRICS, "retention"):
        for row in body.get(metric) or []:
            if not isinstance(row, dict) or not str(row.get("timestamp", "")).startswith(day):
                continue
            keys = ("d1", "d7") if metric == "retention" else ("value",)
            for key in keys:
                value = row.get(key)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    values[metric if key == "value" else key] = value
    return values


def island(raw_code):
    code = normalize_island(raw_code)
    url = f"{ISLANDS}/{code}"
    response = requests.get(url, timeout=10)
    if response.status_code in (400, 404):
        return {"found": False, "code": code}
    response.raise_for_status()
    item = response.json()
    end = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=1)
    day = start.date().isoformat()
    try:
        response = requests.get(url + "/metrics/day", timeout=10, params={
            "from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "to": end.strftime("%Y-%m-%dT%H:%M:%SZ")})
        response.raise_for_status()
        metrics = daily_metrics(response.json(), day)
    except (requests.RequestException, ValueError):
        metrics = {}
    return {"found": True, "code": code, "title": item.get("title") or code,
            "creator": item.get("creatorCode"), "date": day, "metrics": metrics}
