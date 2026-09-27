import html
import re
from datetime import datetime, timezone

import requests

STEAM_NEWS_URL = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/"


def clean_text(value, limit=1200):
    value = html.unescape(str(value or ""))
    value = re.sub(r"\[/?[a-zA-Z0-9_*=-]+(?:=[^\]]+)?\]", " ", value)
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    if len(value) > limit:
        value = value[: max(0, limit - 1)].rstrip() + "…"
    return value


class SteamNewsSource:
    def __init__(self, key, label, appid, enabled=True, feeds=None,
                 count=20, summary_length=1000, timeout=15):
        self.key = str(key)
        self.label = str(label)
        self.appid = int(appid)
        self.enabled = bool(enabled)
        self.feeds = str(feeds).strip() if feeds else None
        self.count = max(1, min(int(count), 100))
        self.summary_length = max(100, min(int(summary_length), 4000))
        self.timeout = int(timeout)

    @property
    def source_key(self):
        return f"steam:{self.appid}"

    def fetch(self):
        params = {
            "appid": self.appid,
            "count": self.count,
            "maxlength": self.summary_length,
            "format": "json",
        }
        if self.feeds:
            params["feeds"] = self.feeds

        response = requests.get(
            STEAM_NEWS_URL,
            params=params,
            timeout=self.timeout,
            headers={"User-Agent": "DRV-News-Bot/1.0"},
        )
        response.raise_for_status()
        raw_items = (response.json().get("appnews") or {}).get("newsitems") or []

        items = []
        for raw in raw_items:
            gid = str(raw.get("gid") or "").strip()
            title = clean_text(raw.get("title"), 300)
            if not gid or not title:
                continue

            timestamp = int(raw.get("date") or 0)
            published_at = (
                datetime.fromtimestamp(timestamp, tz=timezone.utc)
                if timestamp > 0 else None
            )

            items.append({
                "item_key": f"steam:{self.appid}:{gid}",
                "guid": gid,
                "source_key": self.source_key,
                "source": self.label,
                "appid": self.appid,
                "title": title,
                "url": str(raw.get("url") or "").strip(),
                "summary": clean_text(raw.get("contents"), self.summary_length),
                "published_at": published_at,
                "feed_name": raw.get("feedname"),
                "feed_label": raw.get("feedlabel"),
            })

        items.sort(key=lambda x: x["published_at"] or datetime.min.replace(tzinfo=timezone.utc))
        return items
