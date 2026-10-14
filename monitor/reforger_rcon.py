"""Read-only Reforger RCON player queries (including asynchronous replies)."""
import asyncio
import os
from uuid import UUID


HEADER = "Players on server: [Player#] ; [Player UID] ; [Player Name]"


def parse_players(message):
    """Reject incomplete/unrecognised replies rather than reporting zero players."""
    lines = str(message).strip().splitlines()
    if not lines or lines[0].strip() != HEADER:
        raise ValueError("Formato elenco RCON non riconosciuto")
    players = []
    seen_ids = set()
    seen_names = set()
    for line in lines[1:]:
        if not line.strip():
            continue
        fields = line.split(";", 2)
        if len(fields) != 3:
            raise ValueError("Riga elenco RCON incompleta")
        number, uid, name = (field.strip() for field in fields)
        if not number.isdecimal() or not name:
            raise ValueError("Giocatore RCON non valido")
        uid = str(UUID(uid))
        normalized = " ".join(name.split()).casefold()
        if uid in seen_ids or normalized in seen_names or normalized == "player":
            raise ValueError("Identita RCON ambigua per gli XP basati sul nome")
        seen_ids.add(uid)
        seen_names.add(normalized)
        players.append({"name": name, "uid": uid, "index": int(number)})
    return sorted(players, key=lambda player: player["name"].casefold())


async def _query(host, port, password, timeout):
    # Lazy import lets installations with RCON disabled keep working.
    from berconpy import RCONClient

    client = RCONClient()
    reply = asyncio.get_running_loop().create_future()

    def accept(message):
        text = str(message).strip()
        if not reply.done() and text.startswith("Players on server:"):
            try:
                reply.set_result(parse_players(text))
            except ValueError as exc:
                reply.set_exception(exc)

    @client.dispatch.on_message
    async def on_message(message):
        accept(message)

    async def read():
        async with client.connect(host, port, password):
            try:
                # Reforger acknowledges the command with an empty response and
                # publishes the actual table through on_message afterwards.
                direct = await client.send_command("#players")
                accept(direct)
                return await reply
            finally:
                try:
                    await asyncio.wait_for(client.send_command("@logout"), timeout=1)
                except Exception:
                    pass

    return await asyncio.wait_for(read(), timeout=timeout)


def query_players(host, port, password, timeout=10):
    """Bounded synchronous adapter for Monitor's existing polling loop."""
    if not host or not password:
        return {"ok": False, "players": [], "error": "Host o password RCON mancanti"}
    try:
        players = asyncio.run(_query(str(host), int(port), password, timeout))
        return {"ok": True, "players": players, "error": None}
    except Exception as exc:
        # Do not log exception text from networking libraries: it may contain secrets.
        return {"ok": False, "players": [], "error": type(exc).__name__}


def enrich_reforger(result):
    """Keep A2S status/count, use RCON exclusively for names when enabled."""
    enabled = os.getenv("REFORGER_RCON_ENABLED", "false").lower() in (
        "1", "true", "yes", "on"
    )
    result["player_source"] = "rcon" if enabled else "a2s"
    if enabled:
        if result.get("online"):
            try:
                port = int(os.getenv("REFORGER_RCON_PORT", "19999"))
                timeout = min(30, max(1, float(os.getenv("REFORGER_RCON_TIMEOUT", "10"))))
                query = query_players(
                    os.getenv("REFORGER_RCON_HOST") or os.getenv("REFORGER_HOST"),
                    port, os.getenv("REFORGER_RCON_PASSWORD", ""), timeout,
                )
            except ValueError:
                query = {"ok": False, "players": [], "error": "Configurazione RCON non valida"}
        else:
            query = {"ok": False, "players": [], "error": "Server A2S non raggiungibile"}
        result.update(
            player_query_ok=query["ok"], player_query_error=query["error"],
            player_details=query["players"],
            player_names=[player["name"] for player in query["players"]],
            visible_players=len(query["players"]),
        )
    elif any(str(name).strip().casefold() == "player" for name in result.get("player_names", [])):
        result.update(
            player_query_ok=False, player_query_error="A2S restituisce nomi generici; abilitare RCON",
            player_details=[], player_names=[], visible_players=0,
        )
    return result


if __name__ == "__main__":
    import json
    state = enrich_reforger({"online": True, "player_names": []})
    if state.get("player_source") != "rcon":
        raise SystemExit("Impostare REFORGER_RCON_ENABLED=true")
    print(json.dumps({
        "ok": state["player_query_ok"],
        "names": state["player_names"],
        "error": state["player_query_error"],
    }, ensure_ascii=False, indent=2))
    raise SystemExit(0 if state["player_query_ok"] else 1)
