"""Visible Battle Royale headlines, normalized for the dashboard."""
import requests


def fetch_news(lang, log):
    for source, url, params in (
        ("Fortnite-API", "https://fortnite-api.com/v2/news", {"language": lang}),
        ("Osirion", "https://fnapi.osirion.gg/v1/news", {"lang": lang}),
    ):
        try:
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
            rows = (data["data"]["br"]["motds"] if source == "Fortnite-API"
                    else data["news"])
            items = [
                {"title": row.get("title") or row.get("teaserTitle"),
                 "body": row.get("body") or "", "pil": None,
                 "url": row.get("tileImage") or row.get("teaserImage") or row.get("image")}
                for row in rows if isinstance(row, dict) and not row.get("hidden")
                and (row.get("title") or row.get("teaserTitle"))
            ]
            if not items:
                raise ValueError("No visible BR headlines")
            return items[:8]
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            log(f"[News] {source}: {type(exc).__name__}: {exc}", warn=True)
    return []
