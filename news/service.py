import logging
import re
import time
from datetime import datetime, timezone

from news.steam import SteamNewsSource
from news.store import NewsStore
from news.wordpress import WordPressNewsSource

log = logging.getLogger("drv-news")


class NewsService:
    def __init__(self, database, publisher, config):
        self.db = database
        self.publisher = publisher
        cfg = config.get("news") or {}

        self.enabled = bool(cfg.get("enabled", True))
        self.poll_interval = max(60, int(cfg.get("poll_interval", 300)))
        self.bootstrap_without_posting = bool(
            cfg.get("bootstrap_without_posting", True)
        )
        self.max_age_hours = max(0, int(cfg.get("max_age_hours", 72)))
        self.max_posts_per_poll = max(
            1,
            min(int(cfg.get("max_posts_per_poll", 5)), 20),
        )

        exclude_regex = str(cfg.get("exclude_title_regex", "") or "").strip()
        self.exclude_title_re = (
            re.compile(exclude_regex, re.IGNORECASE)
            if exclude_regex else None
        )

        steam_cfg = cfg.get("steam") or {}
        default_feeds = steam_cfg.get(
            "feeds", "steam_community_announcements"
        )
        default_count = int(steam_cfg.get("fetch_count", 20))
        default_summary = int(steam_cfg.get("summary_length", 1000))

        raw_sources = steam_cfg.get("sources") or [
            {"key": "arma3", "label": "Arma 3", "appid": 107410, "enabled": True},
            {"key": "reforger", "label": "Arma Reforger", "appid": 1874880, "enabled": True},
        ]

        # -------------------------
        # Steam sources
        # -------------------------
        self.sources = []
        for raw in raw_sources:
            source = SteamNewsSource(
                key=raw.get("key", raw["appid"]),
                label=raw.get("label", raw.get("key", raw["appid"])),
                appid=raw["appid"],
                enabled=raw.get("enabled", True),
                feeds=raw.get("feeds", default_feeds),
                count=raw.get("fetch_count", default_count),
                summary_length=raw.get("summary_length", default_summary),
            )
            if source.enabled:
                self.sources.append(source)

        # -------------------------
        # WordPress sources
        # -------------------------
        wordpress_cfg = cfg.get("wordpress") or {}

        default_wp_summary = int(
            wordpress_cfg.get(
                "summary_length",
                1000,
            )
        )

        raw_wp_sources = (
            wordpress_cfg.get("sources")
            or []
        )

        for raw in raw_wp_sources:
            source = WordPressNewsSource(
                key=raw["key"],
                label=raw.get(
                    "label",
                    raw["key"],
                ),
                feed_url=raw["feed_url"],
                enabled=raw.get(
                    "enabled",
                    True,
                ),
                summary_length=raw.get(
                    "summary_length",
                    default_wp_summary,
                ),
                timeout=raw.get(
                    "timeout",
                    15,
                ),
            )

            if source.enabled:
                self.sources.append(source)

        self.store = NewsStore(database)
        self.store.initialize()

    def _is_recent(self, published_at):
        if self.max_age_hours <= 0 or published_at is None:
            return True
        age = datetime.now(timezone.utc) - published_at
        return age.total_seconds() <= self.max_age_hours * 3600

    def _filtered(self, item):
        return bool(
            self.exclude_title_re
            and self.exclude_title_re.search(item.get("title") or "")
        )

    def poll_source(self, source):
        initialized = self.store.source_initialized(source.source_key)
        log.info(
            "Poll %s (%s), initialized=%s",
            source.label,
            source.source_key,
            initialized,
        )

        try:
            items = source.fetch()
            inserted = queued = skipped = 0

            for item in items:
                is_bootstrap = (
                    not initialized
                    and self.bootstrap_without_posting
                )
                should_post = (
                    not is_bootstrap
                    and self._is_recent(item.get("published_at"))
                    and not self._filtered(item)
                )

                news_id = self.store.insert_item(item, should_post)
                if not news_id:
                    continue

                inserted += 1
                if should_post:
                    queued += 1
                else:
                    skipped += 1

            self.store.mark_source_success(source.source_key)
            log.info(
                "%s: ricevute=%s nuove=%s in_coda=%s ignorate=%s",
                source.label,
                len(items),
                inserted,
                queued,
                skipped,
            )
            return {
                "ok": True,
                "received": len(items),
                "inserted": inserted,
                "queued": queued,
                "skipped": skipped,
            }

        except Exception as exc:
            self.store.mark_source_error(source.source_key, exc)
            log.exception("Errore news source %s", source.label)
            return {"ok": False, "error": str(exc)}

    def deliver_pending(self):
        stale = self.store.discard_stale_pending(self.max_age_hours)
        if stale:
            log.warning("News stale rimosse dalla coda: %s", stale)

        pending = self.store.pending_items(self.max_posts_per_poll)
        posted = 0

        for item in pending:
            try:
                self.publisher.send(item)
                self.store.mark_posted(item["id"], self.publisher.channel_id)
                posted += 1
                log.info(
                    "Pubblicata news: %s | %s",
                    item.get("source"),
                    item.get("title"),
                )
            except Exception as exc:
                self.store.mark_post_error(item["id"], exc)
                log.exception("Errore pubblicazione news id=%s", item["id"])

        return posted

    def run_once(self):
        if not self.enabled:
            log.info("News feed disabilitato")
            return {"enabled": False}

        results = {}
        for source in self.sources:
            results[source.source_key] = self.poll_source(source)

        return {
            "enabled": True,
            "sources": results,
            "posted": self.deliver_pending(),
        }

    def run_forever(self):
        log.info(
            "News service avviato | sources=%s | interval=%ss",
            len(self.sources),
            self.poll_interval,
        )
        while True:
            started = time.monotonic()
            try:
                self.run_once()
            except KeyboardInterrupt:
                raise
            except Exception:
                log.exception("Errore ciclo news")

            elapsed = time.monotonic() - started
            time.sleep(max(1, self.poll_interval - elapsed))
