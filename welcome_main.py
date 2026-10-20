#!/usr/bin/env python3
"""Pubblica un saluto DRV quando Fluxer invia GUILD_MEMBER_ADD."""

import json
import logging
import os
import sqlite3
import time
from pathlib import Path

import requests
import websocket


log = logging.getLogger("drv-bot.welcome")


def required(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Configurare {name} in /opt/drv-bot/.env")
    return value


def message_for(user_id, recruitment_id):
    root = Path(__file__).resolve().parent
    configured = os.getenv("WELCOME_MESSAGE_FILE", "").strip()
    path = Path(configured) if configured else Path("config/welcome.txt")
    if not path.is_absolute():
        path = root / path

    try:
        template = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"Impossibile leggere il welcome: {path}") from exc

    message = (
        template.replace("{user_id}", str(user_id))
        .replace("{recruitment_id}", str(recruitment_id))
        .strip()
    )
    if not message:
        raise ValueError(f"Il file welcome è vuoto: {path}")
    if len(message.encode("utf-16-le")) // 2 > 4000:
        raise ValueError("Il welcome supera il limite di 4000 caratteri.")
    return message


def initialize_db(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS welcomed (guild_id TEXT, user_id TEXT, "
               "PRIMARY KEY (guild_id, user_id))")
    db.commit()
    return db


def handle_member(db, payload, guild_id, recruitment_id, api_url, channel_id, token):
    if str(payload.get("guild_id")) != guild_id:
        return
    user = payload.get("user") or {}
    if user.get("bot"):
        return
    user_id = str(user.get("id") or payload.get("user_id") or "")
    if not user_id.isdecimal():
        log.warning("Evento membro senza ID valido")
        return
    if db.execute("SELECT 1 FROM welcomed WHERE guild_id=? AND user_id=?",
                  (guild_id, user_id)).fetchone():
        return
    response = requests.post(
        f"{api_url}/channels/{channel_id}/messages",
        headers={"Authorization": f"Bot {token}"}, json={
        "content": message_for(user_id, recruitment_id),
        "allowed_mentions": {"parse": [], "users": [user_id]},
    }, timeout=15)
    response.raise_for_status()
    db.execute("INSERT OR IGNORE INTO welcomed VALUES (?, ?)", (guild_id, user_id))
    db.commit()
    log.info("Benvenuto pubblicato per utente %s", user_id)


def listen(token, gateway_url, db, guild_id, recruitment_id, api_url, channel_id, gateway_token):
    ws = websocket.create_connection(gateway_url, timeout=30)
    try:
        interval = None
        next_heartbeat = float("inf")
        sequence = None
        while True:
            if time.monotonic() >= next_heartbeat:
                ws.send(json.dumps({"op": 1, "d": sequence}))
                next_heartbeat = time.monotonic() + interval
            ws.settimeout(min(5, max(.1, next_heartbeat - time.monotonic())))
            try:
                opcode, raw = ws.recv_data(control_frame=True)
                if opcode == websocket.ABNF.OPCODE_CLOSE:
                    import struct
                    code = struct.unpack("!H", raw[:2])[0] if len(raw) >= 2 else None
                    reason = raw[2:].decode("utf-8", errors="replace")
                    raise ConnectionError(
                        f"Gateway chiuso: codice={code}, motivo={reason}"
                    )
                if opcode in (
                    websocket.ABNF.OPCODE_PING,
                    websocket.ABNF.OPCODE_PONG,
                ):
                    continue
                if not raw:
                    raise ConnectionError("Gateway: risposta vuota")
                try:
                    packet = json.loads(raw)
                except (ValueError, UnicodeError):
                    raise ConnectionError(
                        f"Gateway: messaggio non JSON, opcode={opcode}, byte={len(raw)}"
                    ) from None
            except websocket.WebSocketTimeoutException:
                continue
            if packet.get("s") is not None:
                sequence = packet["s"]
            opcode = packet.get("op")
            if opcode == 10:
                interval = packet["d"]["heartbeat_interval"] / 1000
                next_heartbeat = time.monotonic() + interval
                ws.send(json.dumps({"op": 2, "d": {
                    "token": gateway_token,
                    "intents": 3,  # GUILDS | GUILD_MEMBERS
                    "properties": {"os": "linux", "browser": "drv-bot", "device": "drv-bot"},
                }}))
            elif opcode == 1:
                ws.send(json.dumps({"op": 1, "d": sequence}))
                if interval:
                    next_heartbeat = time.monotonic() + interval
            elif opcode in (7, 9):
                raise ConnectionError(f"Gateway richiede riconnessione: op={opcode}")
            elif opcode == 0 and packet.get("t") == "GUILD_MEMBER_ADD":
                handle_member(db, packet.get("d") or {}, guild_id,
                              recruitment_id, api_url, channel_id, token)
    finally:
        ws.close()


def main():
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    token = required("FLUXER_BOT_TOKEN").removeprefix("Bot ").strip()
    from fluxer.bot_client import _derive_urls
    bot_api, bot_gateway = _derive_urls()
    gateway_url = bot_gateway or required("FLUXER_GATEWAY_URL")
    if "?" not in gateway_url:
        gateway_url = gateway_url.rstrip("/") + "/?v=1&encoding=json"
    gateway_token = (
        token if os.getenv("FLUXER_GATEWAY_AUTH_STYLE", "bot").strip().lower() == "raw"
        else f"Bot {token}"
    )
    guild_id = required("FLUXER_GUILD_ID")
    recruitment_id = required("FLUXER_RECRUITMENT_CHANNEL_ID")
    api_url = (bot_api or required("FLUXER_API_URL")).rstrip("/")
    channel_id = required("FLUXER_WELCOME_CHANNEL_ID")
    if not api_url.startswith(("https://", "http://")):
        raise ValueError("FLUXER_API_URL deve essere un URL HTTP completo, incluso /api/v1")
    if not all(value.isdecimal() for value in (guild_id, recruitment_id, channel_id)):
        raise ValueError("Gli ID della community e del canale devono contenere solo cifre")
    if not gateway_url.startswith(("wss://", "ws://")):
        raise ValueError("FLUXER_GATEWAY_URL deve essere un URL WebSocket")
    db = initialize_db(Path(os.getenv("WELCOME_DB_PATH", "/opt/drv-bot/state/welcome.sqlite3")))
    while True:
        try:
            listen(token, gateway_url, db, guild_id, recruitment_id, api_url, channel_id, gateway_token)
        except KeyboardInterrupt:
            break
        except Exception:
            log.exception("Connessione Fluxer interrotta; nuovo tentativo tra 10 secondi")
            time.sleep(10)


if __name__ == "__main__":
    main()
