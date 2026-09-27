#!/usr/bin/env python3
import argparse
import os

import requests
import yaml

from database.db import Database
from news.publisher import FluxerNewsPublisher
from news.service import NewsService
from news.steam import SteamNewsSource
from news.store import NewsStore


def load_config():
    path = os.getenv("NEWS_CONFIG", "/opt/drv-bot/config/news.yml")
    with open(path, "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def cmd_channels():
    instance = os.environ["FLUXER_INSTANCE_URL"].rstrip("/")
    token = os.environ["FLUXER_BOT_TOKEN"]
    guild_id = os.environ["FLUXER_BOT_GUILD_ID"]
    response = requests.get(
        f"{instance}/api/v1/guilds/{guild_id}/channels",
        headers={"Authorization": f"Bot {token}"},
        timeout=15,
    )
    response.raise_for_status()

    print("\nCHANNEL ID".ljust(23), "TYPE".ljust(6), "NAME")
    print("-" * 70)
    for channel in response.json():
        print(
            str(channel.get("id") or "").ljust(22),
            str(channel.get("type") or "").ljust(6),
            channel.get("name") or "",
        )
    print()


def cmd_test_steam(appid, label):
    source = SteamNewsSource(
        key=str(appid),
        label=label,
        appid=appid,
        feeds="steam_community_announcements",
        count=5,
    )
    for item in source.fetch():
        print()
        print(item["published_at"], item["source"])
        print(item["title"])
        print(item["url"])


def cmd_status():
    db = Database()
    db.initialize()
    store = NewsStore(db)
    store.initialize()
    status = store.status()
    print("\nNEWS COUNTS")
    print(dict(status["counts"]))
    print("\nSOURCES")
    for row in status["sources"]:
        print(dict(row))


def cmd_run_once():
    db = Database()
    db.initialize()
    service = NewsService(
        database=db,
        publisher=FluxerNewsPublisher(),
        config=load_config(),
    )
    print(service.run_once())


def main():
    parser = argparse.ArgumentParser(description="DRV News Feed utility")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("channels")
    steam = sub.add_parser("test-steam")
    steam.add_argument("appid", type=int)
    steam.add_argument("--label", default="Steam")
    sub.add_parser("status")
    sub.add_parser("run-once")
    args = parser.parse_args()

    if args.command == "channels":
        cmd_channels()
    elif args.command == "test-steam":
        cmd_test_steam(args.appid, args.label)
    elif args.command == "status":
        cmd_status()
    elif args.command == "run-once":
        cmd_run_once()


if __name__ == "__main__":
    main()
