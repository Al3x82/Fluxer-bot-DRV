#!/usr/bin/env python3
import logging
import os

import yaml

from database.db import Database
from news.publisher import FluxerNewsPublisher
from news.service import NewsService


def load_config():
    path = os.getenv("NEWS_CONFIG", "/opt/drv-bot/config/news.yml")
    with open(path, "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def main():
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    db = Database()
    db.initialize()
    service = NewsService(
        database=db,
        publisher=FluxerNewsPublisher(),
        config=load_config(),
    )
    service.run_forever()


if __name__ == "__main__":
    main()
