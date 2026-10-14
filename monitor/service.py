import json
import logging
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from monitor.a2s import check_a2s
from monitor.reforger_rcon import enrich_reforger
from monitor.teamspeak import check_teamspeak


log = logging.getLogger("drv-bot")


def env_bool(name, default=False):
    return os.getenv(name, str(default)).lower() in ("1", "true", "yes", "on")


def env_int(name, default):
    try:
        return int(os.getenv(name, str(default)))
    except (ValueError, TypeError):
        return default


def normalize_player_name(name):
    return " ".join(str(name or "").split()).casefold()


def atomic_json_write(path, data):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=target.parent,
    )

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(tmp, target)

    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


def format_arma(name, result):
    if not result.get("online"):
        return f"🔴 **{name}** — OFFLINE"

    players = result.get("players")
    maximum = result.get("max_players")

    player_text = (
        f"{players}/{maximum}"
        if players is not None and maximum is not None
        else str(players)
        if players is not None
        else "N/D"
    )

    lines = [
        f"🟢 **{name}** — ONLINE",
        f"   👥 Players: `{player_text}`",
        f"   🗺️ Map: `{result.get('map') or 'N/D'}`",
        f"   📡 Ping: `{result.get('latency', 'N/D')} ms`",
    ]

    if result.get("player_query_ok"):
        names = result.get("player_names", [])

        if names:
            limit = max(
                1,
                env_int("STATUS_PLAYER_LIMIT", 20),
            )

            lines.append(
                "   👤 **Giocatori online:**"
            )

            for player_name in names[:limit]:
                lines.append(
                    f"      • {player_name}"
                )

            hidden = len(names) - limit

            if hidden > 0:
                lines.append(
                    f"      • … e altri {hidden}"
                )

        elif players == 0:
            lines.append(
                "   👤 Nessun giocatore online"
            )

        elif players:
            lines.append(
                "   👤 Nomi giocatori non restituiti"
            )

    elif players:
        lines.append(
            "   ⚠️ Nomi giocatori non disponibili"
        )

    return "\n".join(lines)


def format_teamspeak(result):
    if not result.get("online"):
        return "🔴 **TeamSpeak** — OFFLINE"

    lines = [
        "🟢 **TeamSpeak** — ONLINE",
        f"   👥 Utenti: `{result.get('players', 'N/D')}`",
        f"   🏠 Stanze: `{result.get('channels', 'N/D')}`",
        f"   📡 Ping: `{result.get('latency', 'N/D')} ms`",
        "",
        "👤 **Utenti online**",
    ]

    users = result.get("users", [])

    if not users:
        lines.append(
            "   Nessun utente online"
        )
        return "\n".join(lines)

    grouped = {}

    for user in users:
        grouped.setdefault(
            user.get("channel") or "N/D",
            [],
        ).append(
            user.get("nickname", "N/D")
        )

    for channel in sorted(
        grouped,
        key=str.lower,
    ):
        lines.append("")
        lines.append(
            f"🎙️ **{channel}**"
        )

        for nickname in sorted(
            grouped[channel],
            key=str.lower,
        ):
            lines.append(
                f"   • {nickname}"
            )

    return "\n".join(lines)


def build_status(results, interval):
    lines = [
        "🖥️ **DRV SERVER STATUS**",
        "",
    ]

    if "ARMA3" in results:
        lines += [
            format_arma(
                "Arma 3",
                results["ARMA3"],
            ),
            "",
        ]

    if "REFORGER" in results:
        lines += [
            format_arma(
                "Reforger",
                results["REFORGER"],
            ),
            "",
        ]

    if "TEAMSPEAK" in results:
        lines += [
            format_teamspeak(
                results["TEAMSPEAK"]
            ),
            "",
        ]

    lines.append(
        f"🔄 Aggiornamento ogni `{interval}` secondi"
    )

    return "\n".join(lines)


class Monitor:

    def __init__(
        self,
        bus,
        database,
        fluxer,
    ):
        self.bus = bus
        self.database = database
        self.fluxer = fluxer

        self.interval = env_int(
            "CHECK_INTERVAL",
            30,
        )

        self.fail_threshold = env_int(
            "FAIL_THRESHOLD",
            3,
        )

        self.state_file = os.getenv(
            "STATE_FILE",
            "/opt/drv-bot/state/drv-state.json",
        )

        self.states = {
            "ARMA3": {
                "online": None,
                "fails": 0,
            },

            "REFORGER": {
                "online": None,
                "fails": 0,
            },

            "TEAMSPEAK": {
                "online": None,
                "fails": 0,
            },
        }

    def _confirm_state(
        self,
        name,
        result,
    ):
        state = self.states[name]
        online = result["online"]

        if online:
            state["fails"] = 0
            confirmed = True

        else:
            state["fails"] += 1

            confirmed = (
                False
                if state["fails"]
                >= self.fail_threshold
                else state["online"]
                if state["online"]
                is not None
                else True
            )

        previous = state["online"]

        state["online"] = confirmed
        result["online"] = confirmed

        if (
            previous is not None
            and previous != confirmed
        ):
            event_type = (
                "SERVER_ONLINE"
                if confirmed
                else "SERVER_OFFLINE"
            )

            self.bus.emit(
                event_type,
                (
                    f"{event_type}:"
                    f"{name}:"
                    f"{int(time.time() // self.interval)}"
                ),
                {
                    "server": name,
                    "result": result,
                },
            )

    def collect(self):
        results = {}

        if env_bool(
            "ARMA3_ENABLED",
            True,
        ):
            results["ARMA3"] = check_a2s(
                os.getenv(
                    "ARMA3_HOST"
                ),
                env_int(
                    "ARMA3_A2S_PORT",
                    2303,
                ),
            )

        if env_bool(
            "REFORGER_ENABLED",
            True,
        ):
            results["REFORGER"] = check_a2s(
                os.getenv(
                    "REFORGER_HOST"
                ),
                env_int(
                    "REFORGER_A2S_PORT",
                    17777,
                ),
            )

            enrich_reforger(results["REFORGER"])
            if results["REFORGER"].get("online") and not results["REFORGER"].get("player_query_ok"):
                log.warning("REFORGER: nomi non disponibili (%s)",
                            results["REFORGER"].get("player_query_error"))

        if env_bool(
            "TS_ENABLED",
            True,
        ):
            results["TEAMSPEAK"] = (
                check_teamspeak(
                    os.getenv(
                        "TS_HOST"
                    ),
                    env_int(
                        "TS_QUERY_PORT",
                        10011,
                    ),
                    env_int(
                        "TS_VOICE_PORT",
                        9987,
                    ),
                )
            )

        for name, result in results.items():
            self._confirm_state(
                name,
                result,
            )

        return results

    def detect_player_events(
        self,
        server_name,
        previous,
        current,
    ):
        # Se una delle due query A2S_PLAYER
        # non è valida, non generiamo falsi
        # JOIN/LEAVE.

        if not previous.get(
            "player_query_ok"
        ):
            return

        if not current.get(
            "player_query_ok"
        ):
            return

        old_players = {
            normalize_player_name(name): name
            for name
            in previous.get(
                "player_names",
                [],
            )
            if normalize_player_name(name)
        }

        new_players = {
            normalize_player_name(name): name
            for name
            in current.get(
                "player_names",
                [],
            )
            if normalize_player_name(name)
        }

        joined = sorted(
            new_players.keys()
            - old_players.keys()
        )

        left = sorted(
            old_players.keys()
            - new_players.keys()
        )

        details_by_name = {
            normalize_player_name(
                item.get("name")
            ): item
            for item
            in current.get(
                "player_details",
                [],
            )
            if normalize_player_name(
                item.get("name")
            )
        }

        # ---------------------------------------------
        # PLAYER JOINED
        # ---------------------------------------------

        for normalized in joined:

            player_name = (
                new_players[normalized]
            )

            event_key = (
                f"player-join:"
                f"{server_name.lower()}:"
                f"{normalized}:"
                f"{time.time_ns()}"
            )

            payload = {
                "server": server_name,
                "player_name": player_name,
                "normalized_name": normalized,
                "source": current.get("player_source", "a2s"),
                "details": (
                    details_by_name.get(
                        normalized,
                        {},
                    )
                ),
            }

            self.bus.emit(
                "PLAYER_JOINED",
                event_key,
                payload,
            )

            log.info(
                "%s PLAYER_JOINED: %s",
                server_name,
                player_name,
            )

        # ---------------------------------------------
        # PLAYER LEFT
        # ---------------------------------------------

        for normalized in left:

            player_name = (
                old_players[normalized]
            )

            event_key = (
                f"player-left:"
                f"{server_name.lower()}:"
                f"{normalized}:"
                f"{time.time_ns()}"
            )

            payload = {
                "server": server_name,
                "player_name": player_name,
                "normalized_name": normalized,
                "source": current.get("player_source", "a2s"),
            }

            self.bus.emit(
                "PLAYER_LEFT",
                event_key,
                payload,
            )

            log.info(
                "%s PLAYER_LEFT: %s",
                server_name,
                player_name,
            )

    def detect_user_events(
        self,
        previous,
        current,
    ):
        old = {
            (
                u.get("nickname"),
                u.get("channel"),
            )
            for u
            in previous.get(
                "users",
                [],
            )
        }

        new = {
            (
                u.get("nickname"),
                u.get("channel"),
            )
            for u
            in current.get(
                "users",
                [],
            )
        }

        for nickname, channel in sorted(
            new - old
        ):
            key = (
                f"ts-join:"
                f"{nickname}:"
                f"{channel}:"
                f"{int(time.time() // 60)}"
            )

            self.bus.emit(
                "TS_USER_JOINED",
                key,
                {
                    "nickname": nickname,
                    "channel": channel,
                },
            )

        for nickname, channel in sorted(
            old - new
        ):
            key = (
                f"ts-leave:"
                f"{nickname}:"
                f"{channel}:"
                f"{int(time.time() // 60)}"
            )

            self.bus.emit(
                "TS_USER_LEFT",
                key,
                {
                    "nickname": nickname,
                    "channel": channel,
                },
            )

    def run_once(self):
        previous = getattr(
            self,
            "_last_results",
            {},
        )

        results = self.collect()

        # =============================================
        # ARMA / REFORGER PLAYER EVENTS
        # =============================================

        for server_name in (
            "ARMA3",
            "REFORGER",
        ):
            if (
                server_name in previous
                and server_name in results
                and previous[
                    server_name
                ].get("online")
                and results[
                    server_name
                ].get("online")
            ):
                self.detect_player_events(
                    server_name,
                    previous[
                        server_name
                    ],
                    results[
                        server_name
                    ],
                )

        # =============================================
        # TEAMSPEAK EVENTS
        # =============================================

        if (
            "TEAMSPEAK" in previous
            and "TEAMSPEAK" in results
            and previous[
                "TEAMSPEAK"
            ].get("online")
            and results[
                "TEAMSPEAK"
            ].get("online")
        ):
            self.detect_user_events(
                previous[
                    "TEAMSPEAK"
                ],
                results[
                    "TEAMSPEAK"
                ],
            )

        self._last_results = results

        state = {
            "generated_at": (
                datetime.now(
                    timezone.utc
                ).isoformat()
            ),
            "servers": results,
        }

        atomic_json_write(
            self.state_file,
            state,
        )

        status = build_status(
            results,
            self.interval,
        )

        if self.fluxer:
            self.fluxer.update(
                status
            )

        return results
