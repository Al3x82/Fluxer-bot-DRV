import logging
import os
from datetime import datetime, timezone

from xp.levels import level_for_xp


log = logging.getLogger("drv-bot")


def normalize_player_name(name):
    return " ".join(
        str(name or "").split()
    ).casefold()


class XPEngine:

    def __init__(
        self,
        database,
        config,
    ):
        self.db = database

        cfg = config.get(
            "xp",
            {},
        )

        self.enabled = bool(
            cfg.get(
                "enabled",
                True,
            )
        )

        self.game_interval_minutes = int(
            cfg.get(
                "game_interval_minutes",
                30,
            )
        )

        self.game_interval_xp = int(
            cfg.get(
                "game_interval_xp",
                10,
            )
        )

        self.daily_cap = int(
            cfg.get(
                "daily_cap",
                250,
            )
        )

        self.daily_cap_timezone = str(
            cfg.get(
                "daily_cap_timezone",
                "Europe/Rome",
            )
        )

        check_interval = max(
            1,
            int(
                os.getenv(
                    "CHECK_INTERVAL",
                    "30",
                )
            ),
        )

        self.max_credit_seconds = int(
            cfg.get(
                "session_max_credit_seconds",
                check_interval,
            )
        )

        self.max_gap_seconds = int(
            cfg.get(
                "session_max_gap_seconds",
                check_interval * 3,
            )
        )

    def on_event(
        self,
        event,
    ):
        if not self.enabled:
            return

        if event.event_type in (
            "PLAYER_JOINED",
            "PLAYER_LEFT",
            "TS_USER_JOINED",
            "TS_USER_LEFT",
        ):
            return

    def _identity(
        self,
        server,
        display_name,
    ):
        return (
            f"{server.lower()}:"
            f"{normalize_player_name(display_name)}"
        )

    def sync_game_presence(
        self,
        results,
    ):
        if not self.enabled:
            return

        observed_at = datetime.now(
            timezone.utc
        )

        for server in (
            "ARMA3",
            "REFORGER",
        ):
            result = results.get(
                server
            )

            if not result:
                continue

            if not result.get(
                "online"
            ):
                closed = (
                    self.db.close_all_game_sessions(
                        server
                    )
                )

                if closed:
                    log.info(
                        "%s: chiuse %s "
                        "sessioni gioco",
                        server,
                        closed,
                    )

                continue

            if not result.get(
                "player_query_ok"
            ):
                log.warning(
                    "%s: elenco giocatori "
                    "non disponibile, "
                    "sessioni invariate",
                    server,
                )
                continue

            players = []

            for display_name in result.get(
                "player_names",
                [],
            ):
                normalized = (
                    normalize_player_name(
                        display_name
                    )
                )

                if not normalized:
                    continue

                players.append(
                    {
                        "external_id":
                            self._identity(
                                server,
                                display_name,
                            ),

                        "display_name":
                            display_name,
                    }
                )

            sessions = (
                self.db.sync_game_sessions(
                    server=server,
                    drv_engine=self,
                    players=players,
                    observed_at=observed_at,
                    max_credit_seconds=(
                        self.max_credit_seconds
                    ),
                    max_gap_seconds=(
                        self.max_gap_seconds
                    ),
                )
            )

            for session in sessions:
                if session.get("_drv_handled"):
                    continue
                self._award_due_intervals(
                    session
                )

    def _award_due_intervals(
        self,
        session,
    ):
        interval_seconds = max(
            60,
            self.game_interval_minutes
            * 60,
        )

        active_seconds = int(
            session.get(
                "active_seconds",
                0,
            )
        )

        awarded_intervals = int(
            session.get(
                "awarded_intervals",
                0,
            )
        )

        due_intervals = (
            active_seconds
            // interval_seconds
        )

        if (
            due_intervals
            <= awarded_intervals
        ):
            return

        for interval_number in range(
            awarded_intervals + 1,
            due_intervals + 1,
        ):
            event_key = (
                f"playtime:"
                f"{session['server'].lower()}:"
                f"session-{session['id']}:"
                f"interval-{interval_number}"
            )

            self.award(
                external_id=(
                    session[
                        "external_id"
                    ]
                ),
                display_name=(
                    session[
                        "display_name"
                    ]
                ),
                amount=(
                    self.game_interval_xp
                ),
                reason=(
                    f"PLAYTIME_"
                    f"{self.game_interval_minutes}M"
                ),
                source=(
                    session[
                        "server"
                    ].lower()
                ),
                event_key=event_key,
            )

            self.db.set_game_session_awarded_intervals(
                session["id"],
                interval_number,
            )

    def award(
        self,
        external_id,
        display_name,
        amount,
        reason,
        source,
        event_key,
    ):
        if (
            not self.enabled
            or amount <= 0
        ):
            return False

        result = (
            self.db.add_xp_capped(
                external_id=external_id,
                display_name=display_name,
                amount=amount,
                reason=reason,
                source=source,
                event_key=event_key,
                daily_cap=(
                    self.daily_cap
                ),
                timezone_name=(
                    self.daily_cap_timezone
                ),
            )
        )

        if result.get(
            "duplicate"
        ):
            log.debug(
                "XP duplicato ignorato: %s",
                event_key,
            )
            return False

        awarded = int(
            result.get(
                "awarded",
                0,
            )
        )

        if awarded <= 0:
            if result.get(
                "capped"
            ):
                log.info(
                    "XP cap raggiunto -> %s "
                    "(%s XP/giorno)",
                    display_name,
                    self.daily_cap,
                )

            return False

        player = self.db.get_player(
            external_id
        )

        if player:
            log.info(
                "XP +%s -> %s | "
                "%s | totale=%s | "
                "livello=%s | "
                "oggi=%s/%s",
                awarded,
                display_name,
                reason,
                player["xp"],
                level_for_xp(
                    player["xp"]
                ),
                result.get(
                    "daily_earned"
                ),
                self.daily_cap,
            )

        if result.get(
            "capped"
        ):
            log.info(
                "Award ridotto dal cap: "
                "richiesti=%s assegnati=%s",
                amount,
                awarded,
            )

        return True

    def profile(
        self,
        external_id,
    ):
        player = self.db.get_player(
            external_id
        )

        if not player:
            return None

        today = self.db.get_xp_today(
            external_id,
            self.daily_cap_timezone,
        )

        return {
            **player,

            "level":
                level_for_xp(
                    player["xp"]
                ),

            "xp_today":
                today,

            "daily_cap":
                self.daily_cap,

            "daily_remaining":
                max(
                    0,
                    self.daily_cap
                    - today,
                )
                if self.daily_cap > 0
                else None,
        }
