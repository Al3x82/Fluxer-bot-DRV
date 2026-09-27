import hashlib
import logging

import feedparser


log = logging.getLogger("drv-bot")


def item_key(entry):
    raw = (
        entry.get("id")
        or entry.get("guid")
        or entry.get("link")
        or entry.get("title")
        or ""
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def read_feed(name, url):
    feed = feedparser.parse(url)
    items = []

    for entry in feed.entries:
        items.append({
            "item_key": item_key(entry),
            "title": entry.get("title", "Senza titolo"),
            "url": entry.get("link"),
            "summary": entry.get("summary"),
            "source": name,
            "published_at": entry.get("published_parsed"),
        })

    return items


class NewsManager:
    def __init__(self, database, config, bus):
        self.db = database
        self.bus = bus
        cfg = config.get("news", {})
        self.enabled = bool(cfg.get("enabled", True))
        self.sources = cfg.get("sources", [])

    def poll(self):
        if not self.enabled:
            return []

        created = []

        for source in self.sources:
            name = source.get("name", "RSS")
            url = source.get("url")

            if not url:
                continue

            try:
                for item in read_feed(name, url):
                    if self.db.insert_news(item):
                        created.append(item)
                        self.bus.emit(
                            "NEWS_ITEM",
                            f"news:{item['item_key']}",
                            item,
                        )
            except Exception:
                log.exception("RSS source failed: %s", name)

        return created
