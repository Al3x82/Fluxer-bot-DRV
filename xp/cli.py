import argparse
import os

import yaml

from database.db import Database
from xp.levels import level_for_xp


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


def print_leaderboard(
    db,
    limit,
):
    rows = db.leaderboard(
        limit
    )

    if not rows:
        print(
            "Nessun giocatore registrato."
        )
        return

    print()
    print(
        "DRV XP LEADERBOARD"
    )
    print(
        "=" * 72
    )

    for position, row in enumerate(
        rows,
        1,
    ):
        level = level_for_xp(
            row["xp"]
        )

        print(
            f"{position:>2}. "
            f"{row['display_name']:<24} "
            f"XP {row['xp']:>6}  "
            f"LV {level:<2}  "
            f"Rating {row['rating']:<4}  "
            f"[{row['external_id']}]"
        )

    print()


def print_profile(
    db,
    external_id,
    config,
):
    player = db.get_player(
        external_id
    )

    if not player:

        print(
            "Giocatore non trovato:"
            f" {external_id}"
        )

        return

    xp_cfg = config.get(
        "xp",
        {},
    )

    timezone_name = xp_cfg.get(
        "daily_cap_timezone",
        "Europe/Rome",
    )

    daily_cap = int(
        xp_cfg.get(
            "daily_cap",
            250,
        )
    )

    today = db.get_xp_today(
        external_id,
        timezone_name,
    )

    level = level_for_xp(
        player["xp"]
    )

    remaining = (
        max(
            0,
            daily_cap - today,
        )
        if daily_cap > 0
        else "illimitato"
    )

    print()
    print(
        f"Giocatore : "
        f"{player['display_name']}"
    )
    print(
        f"ID        : "
        f"{player['external_id']}"
    )
    print(
        f"XP        : "
        f"{player['xp']}"
    )
    print(
        f"Livello   : "
        f"{level}"
    )
    print(
        f"Rating    : "
        f"{player['rating']}"
    )
    print(
        f"XP oggi   : "
        f"{today}/{daily_cap}"
    )
    print(
        f"Disponibili oggi: "
        f"{remaining}"
    )
    print()


def print_history(
    db,
    external_id,
    limit,
):
    rows = db.get_xp_history(
        external_id,
        limit,
    )

    if not rows:

        print(
            "Nessuna transazione XP."
        )

        return

    print()
    print(
        f"XP HISTORY: {external_id}"
    )
    print(
        "=" * 90
    )

    for row in rows:

        print(
            f"{row['created_at']} | "
            f"{row['amount']:+5} XP | "
            f"{row['reason']:<24} | "
            f"{row['source']}"
        )

    print()


def main():

    parser = argparse.ArgumentParser(
        description=(
            "DRV Bot XP administration"
        )
    )

    sub = parser.add_subparsers(
        dest="command",
        required=True,
    )

    leaderboard = sub.add_parser(
        "leaderboard"
    )

    leaderboard.add_argument(
        "--limit",
        type=int,
        default=10,
    )

    profile = sub.add_parser(
        "profile"
    )

    profile.add_argument(
        "external_id"
    )

    history = sub.add_parser(
        "history"
    )

    history.add_argument(
        "external_id"
    )

    history.add_argument(
        "--limit",
        type=int,
        default=20,
    )

    args = parser.parse_args()

    config = load_config()

    db = Database()

    if (
        args.command
        == "leaderboard"
    ):

        print_leaderboard(
            db,
            args.limit,
        )

    elif (
        args.command
        == "profile"
    ):

        print_profile(
            db,
            args.external_id,
            config,
        )

    elif (
        args.command
        == "history"
    ):

        print_history(
            db,
            args.external_id,
            args.limit,
        )


if __name__ == "__main__":
    main()
