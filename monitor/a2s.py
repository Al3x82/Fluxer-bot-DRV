import time
import a2s


def _safe_name(value):
    if value is None:
        return ""

    value = str(value).strip()

    # evita nomi vuoti o costituiti solo da spazi
    return value


def query_players(address, timeout=5):
    """
    Esegue A2S_PLAYER.

    Il fallimento di A2S_PLAYER NON deve far risultare
    offline il server, perché A2S_INFO potrebbe funzionare.
    """

    try:
        response = a2s.players(
            address,
            timeout=timeout,
        )

        players = []

        for player in response:

            name = _safe_name(
                getattr(player, "name", "")
            )

            if not name:
                continue

            players.append({
                "name": name,
                "score": getattr(
                    player,
                    "score",
                    None,
                ),
                "duration": getattr(
                    player,
                    "duration",
                    None,
                ),
                "index": getattr(
                    player,
                    "index",
                    None,
                ),
            })

        players.sort(
            key=lambda p: p["name"].lower()
        )

        return {
            "ok": True,
            "players": players,
            "error": None,
        }

    except Exception as exc:

        return {
            "ok": False,
            "players": [],
            "error": (
                f"{type(exc).__name__}: {exc}"
            ),
        }


def check_a2s(host, port, timeout=5):
    """
    Query completa del server.

    A2S_INFO:
      stato
      numero giocatori
      slot
      mappa
      nome server

    A2S_PLAYER:
      nomi
      score
      durata connessione
    """

    address = (
        str(host),
        int(port),
    )

    start = time.monotonic()

    try:

        info = a2s.info(
            address,
            timeout=timeout,
        )

    except Exception as exc:

        return {
            "online": False,
            "host": str(host),
            "port": int(port),
            "error": (
                f"{type(exc).__name__}: {exc}"
            ),
            "players": None,
            "max_players": None,
            "player_names": [],
            "player_details": [],
            "player_query_ok": False,
        }

    latency = round(
        (time.monotonic() - start) * 1000
    )

    # -------------------------------------------------
    # A2S_PLAYER
    # -------------------------------------------------

    player_result = query_players(
        address,
        timeout=timeout,
    )

    player_details = player_result[
        "players"
    ]

    player_names = [
        player["name"]
        for player in player_details
    ]

    return {
        "online": True,

        "host": str(host),
        "port": int(port),

        # A2S_INFO
        "players": getattr(
            info,
            "player_count",
            None,
        ),

        "max_players": getattr(
            info,
            "max_players",
            None,
        ),

        "map": getattr(
            info,
            "map_name",
            None,
        ),

        "server_name": getattr(
            info,
            "server_name",
            None,
        ),

        "game": getattr(
            info,
            "game",
            None,
        ),

        "latency": latency,

        # A2S_PLAYER
        "player_names": player_names,

        "player_details": player_details,

        "visible_players": len(
            player_details
        ),

        "player_query_ok": (
            player_result["ok"]
        ),

        "player_query_error": (
            player_result["error"]
        ),
    }
