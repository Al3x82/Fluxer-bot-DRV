#!/usr/bin/env python3

import logging
import os

import yaml

from database.db import Database
from fluxer.bot_client import FluxerBotClient
from fluxer.bot_commands import BotCommands
from fluxer.community import CommunityService
from xp.engine import XPEngine


def load_config():
    path = os.getenv(
        "DRV_CONFIG",
        "config/config.yml",
    )

    with open(
        path,
        "r",
        encoding="utf-8",
    ) as handle:
        return yaml.safe_load(
            handle
        ) or {}


def main():
    logging.basicConfig(
        level=os.getenv(
            "LOG_LEVEL",
            "INFO",
        ),
        format=(
            "%(asctime)s "
            "%(levelname)s "
            "%(name)s "
            "%(message)s"
        ),
    )

    log = logging.getLogger(
        "drv-fluxer-bot"
    )

    config = load_config()

    db = Database()
    db.initialize()

    xp = XPEngine(
        db,
        config,
    )

    commands = BotCommands(
        db,
        xp,
        config,
    )

    client = FluxerBotClient(
        commands
    )
    commands.community = CommunityService(db, client, commands, config)

    log.info(
        "Avvio DRV Fluxer Bot"
    )

    try:
        client.run_forever()
    finally:
        commands.community.stop()


if __name__ == "__main__":
    main()
