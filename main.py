#!/usr/bin/env python3

import logging
import os
import time

import yaml

from database.db import Database
from events.event_bus import EventBus
from fluxer.webhook import FluxerWebhook
from monitor.service import Monitor
from news.rss import NewsManager
from xp.engine import XPEngine
from xp.rating import RatingEngine


def load_config():
    path = os.getenv("DRV_CONFIG", "config/config.yml")
    with open(path, "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def main():
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    log = logging.getLogger("drv-bot")
    config = load_config()

    db = Database()
    db.initialize()

    bus = EventBus()
    fluxer = FluxerWebhook()

    xp = XPEngine(db, config)
    rating = RatingEngine(db, config)
    news = NewsManager(db, config, bus)

    bus.subscribe(db_event_handler(db))
    bus.subscribe(xp.on_event)

    monitor = Monitor(
        bus=bus,
        database=db,
        fluxer=fluxer,
    )

    interval = int(os.getenv("CHECK_INTERVAL", "30"))
    news_interval = int(config.get("news", {}).get("interval", 300))
    last_news = 0.0

    log.info("DRV Bot avviato")
    log.info("Monitor interval=%ss", interval)

    while True:
        try:
            results = monitor.run_once()

            xp.sync_game_presence(results)

            now = time.monotonic()
            if now - last_news >= news_interval:
                items = news.poll()
                if items:
                    log.info("Nuove news: %s", len(items))
                last_news = now

            ts = results.get("TEAMSPEAK")
            if ts and ts.get("online"):
                log.info(
                    "TeamSpeak ONLINE utenti=%s stanze=%s ping=%sms",
                    ts.get("players"),
                    ts.get("channels"),
                    ts.get("latency"),
                )

            time.sleep(interval)

        except KeyboardInterrupt:
            log.info("Arresto richiesto")
            break

        except Exception:
            log.exception("Errore nel ciclo principale")
            time.sleep(interval)


def db_event_handler(db):
    def handle(event):
        db.record_event(
            event.event_type,
            event.event_key,
            event.payload,
        )
    return handle


if __name__ == "__main__":
    main()
