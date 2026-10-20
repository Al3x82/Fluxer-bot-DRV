import json
import shlex
import logging
import os
import platform
import threading
import time
from urllib.parse import urlparse

import requests
import websocket


log = logging.getLogger("drv-fluxer-bot")


class FluxerAPIError(RuntimeError):
    def __init__(self, status_code, detail):
        self.status_code = status_code
        super().__init__(f"Fluxer HTTP {status_code}: {detail}")


def _env_int(name, default):
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _split_ids(value):
    return {
        item.strip()
        for item in str(value or "").split(",")
        if item.strip()
    }


def _derive_urls():
    instance = os.getenv(
        "FLUXER_INSTANCE_URL",
        "",
    ).strip().rstrip("/")

    api_base = os.getenv(
        "FLUXER_BOT_API_BASE",
        "",
    ).strip().rstrip("/")

    gateway_url = os.getenv(
        "FLUXER_BOT_GATEWAY_URL",
        "",
    ).strip()

    if instance:
        if not api_base:
            api_base = instance + "/api/v1"

        if not gateway_url:
            parsed = urlparse(instance)
            scheme = (
                "wss"
                if parsed.scheme == "https"
                else "ws"
            )
            gateway_url = (
                f"{scheme}://{parsed.netloc}/gateway"
            )

    return api_base, gateway_url


class FluxerBotClient:
    def __init__(self, commands):
        self.commands = commands

        self.token = os.getenv(
            "FLUXER_BOT_TOKEN",
            "",
        ).strip()

        self.api_base, self.gateway_url = (
            _derive_urls()
        )

        # Fluxer Gateway richiede versione protocollo
        # e encoding nella query string.
        if (
            self.gateway_url
            and "?" not in self.gateway_url
        ):
            self.gateway_url = (
                self.gateway_url.rstrip("/")
                + "/?v=1&encoding=json"
            )

        self.intents = _env_int(
            "FLUXER_BOT_INTENTS",
            513,
        )

        self.guild_id = os.getenv(
            "FLUXER_BOT_GUILD_ID",
            "",
        ).strip()

        self.allowed_channels = _split_ids(
            os.getenv(
                "FLUXER_BOT_CHANNEL_IDS",
                "",
            )
        )

        auth_style = os.getenv(
            "FLUXER_GATEWAY_AUTH_STYLE",
            "bot",
        ).strip().casefold()

        self.gateway_token = (
            self.token
            if auth_style == "raw"
            else f"Bot {self.token}"
        )

        self.http = requests.Session()
        self._http_lock = threading.Lock()
        self.http.headers.update(
            {
                "Authorization":
                    f"Bot {self.token}",

                "Content-Type":
                    "application/json",

                "User-Agent":
                    "DRV-Fluxer-Bot/1.0",
            }
        )

        self.ws = None
        self.sequence = None
        self.session_id = None
        self.bot_user_id = None

        self._heartbeat_stop = (
            threading.Event()
        )

        self._identified = False

    def validate_config(self):
        missing = []

        if not self.token:
            missing.append(
                "FLUXER_BOT_TOKEN"
            )

        if not self.api_base:
            missing.append(
                "FLUXER_BOT_API_BASE "
                "o FLUXER_INSTANCE_URL"
            )

        if not self.gateway_url:
            missing.append(
                "FLUXER_BOT_GATEWAY_URL "
                "o FLUXER_INSTANCE_URL"
            )

        if missing:
            raise RuntimeError(
                "Configurazione Fluxer mancante: "
                + ", ".join(missing)
            )

    def api_request(
        self,
        method,
        path,
        json_body=None,
        timeout=15,
        attempts=4,
    ):
        url = (
            self.api_base.rstrip("/")
            + "/"
            + path.lstrip("/")
        )
        # Do not replay a mutation after an ambiguous server/transport failure.
        if method.upper() != "GET":
            attempts = 1

        for attempt in range(
            1,
            attempts + 1,
        ):
            with self._http_lock:
                response = self.http.request(
                    method,
                    url,
                    json=json_body,
                    timeout=timeout,
                )

            if response.status_code == 429:
                retry_after = 1.0

                try:
                    payload = response.json()
                    retry_after = float(
                        payload.get(
                            "retry_after",
                            1.0,
                        )
                    )
                except Exception:
                    header = response.headers.get(
                        "Retry-After"
                    )
                    if header:
                        try:
                            retry_after = float(
                                header
                            )
                        except ValueError:
                            pass

                log.warning(
                    "Fluxer rate limit: %.2fs",
                    retry_after,
                )

                time.sleep(
                    max(
                        0.2,
                        min(
                            retry_after,
                            30.0,
                        ),
                    )
                )
                continue

            if (
                response.status_code >= 500
                and attempt < attempts
            ):
                time.sleep(
                    min(
                        2 ** (attempt - 1),
                        8,
                    )
                )
                continue

            if response.status_code >= 300:
                raise FluxerAPIError(response.status_code, response.text[:1000])

            if not response.content:
                return None

            try:
                return response.json()
            except ValueError:
                return response.text

        raise RuntimeError(
            "Richiesta Fluxer fallita "
            "dopo i tentativi previsti"
        )

    def test_rest(self):
        me = self.api_request(
            "GET",
            "/users/@me",
        )

        if isinstance(me, dict):
            self.bot_user_id = str(
                me.get("id") or ""
            )

            log.info(
                "REST Fluxer autenticato come %s (%s)",
                me.get("username")
                or me.get("global_name")
                or "bot",
                self.bot_user_id
                or "ID sconosciuto",
            )

        return me

    def send_message(
        self,
        channel_id,
        content,
        reply_to=None,
        guild_id=None,
    ):
        payload = {
            "content":
                str(content)[:4000],
            "allowed_mentions": {"parse": []},
        }

        # Send standalone DM responses: no guild reference or null guild_id.
        if reply_to and guild_id:
            payload[
                "message_reference"
            ] = {
                "message_id":
                    str(reply_to),

                "channel_id":
                    str(channel_id),

                "guild_id":
                    (
                        str(guild_id)
                        if guild_id
                        else None
                    ),

                "type": 0,
            }

        return self.api_request(
            "POST",
            f"/channels/{channel_id}/messages",
            json_body=payload,
        )

    def _send_gateway(
        self,
        payload,
    ):
        if not self.ws:
            return

        try:
            self.ws.send(
                json.dumps(
                    payload,
                    separators=(",", ":"),
                )
            )
        except Exception:
            log.exception(
                "Invio Gateway fallito"
            )

    def _heartbeat_loop(
        self,
        interval_seconds,
    ):
        while not self._heartbeat_stop.wait(
            interval_seconds
        ):
            self._send_gateway(
                {
                    "op": 1,
                    "d": self.sequence,
                }
            )

    def _start_heartbeat(
        self,
        interval_ms,
    ):
        self._heartbeat_stop.set()
        self._heartbeat_stop = (
            threading.Event()
        )

        thread = threading.Thread(
            target=self._heartbeat_loop,
            args=(
                max(
                    float(interval_ms)
                    / 1000.0,
                    1.0,
                ),
            ),
            daemon=True,
            name="fluxer-heartbeat",
        )

        thread.start()

    def _identify(self):
        if self._identified:
            return

        payload = {
            "op": 2,
            "d": {
                "token":
                    self.gateway_token,

                "intents":
                    self.intents,

                "properties": {
                    "os":
                        platform.system().lower(),

                    "browser":
                        "drv-fluxer-bot",

                    "device":
                        "drv-fluxer-bot",
                },
            },
        }

        self._send_gateway(
            payload
        )

        self._identified = True

        log.info(
            "Gateway IDENTIFY inviato "
            "(intents=%s)",
            self.intents,
        )

    def _message_allowed(
        self,
        message,
    ):
        author = (
            message.get("author")
            or {}
        )

        if author.get("bot"):
            trusted_bot_ids = {
                bot_id.strip()
                for bot_id in os.getenv(
                    "FLUXER_TRUSTED_BOT_IDS", ""
                ).split(",")
                if bot_id.strip()
            }

            if str(author.get("id") or "") not in trusted_bot_ids:
                return False

        author_id = str(
            author.get("id")
            or ""
        )

        if (
            self.bot_user_id
            and author_id
            == self.bot_user_id
        ):
            return False

        guild_id = str(
            message.get("guild_id")
            or ""
        )

        if not guild_id:
            cfg = getattr(self.commands, 'community_config', {})
            if author.get('bot') or not (cfg.get('training') or {}).get('enabled', False):
                return False
            content = str(message.get('content') or '').strip()
            prefix = '/' if self.commands.allow_text_slash and content.startswith('/') else self.commands.prefix
            if not content.startswith(prefix):
                return False
            try:
                parts = shlex.split(content[len(prefix):])
            except ValueError:
                return False
            return bool(parts and (
                (parts[0] == 'training' and len(parts) > 1 and
                 (parts[1] == 'percorso' or (len(parts) > 2 and parts[1].isdecimal() and parts[2] in {'nota', 'valutazione'}))) or
                (parts[0] == 'qualifiche' and len(parts) > 1 and parts[1] in {'registro', 'operazioni'})))

        if (
            self.guild_id
            and guild_id
            != self.guild_id
        ):
            return False

        channel_id = str(
            message.get("channel_id")
            or ""
        )

        if (
            self.allowed_channels
            and channel_id
            not in self.allowed_channels
        ):
            # An owner can close a registered ticket even outside command channels.
            content = str(message.get("content") or "").strip()
            prefixes = [self.commands.prefix]
            if self.commands.allow_text_slash:
                prefixes.append("/")
            war_channel = os.getenv("WAR_ROOM_CHANNEL_ID", "").strip()
            if war_channel and channel_id == war_channel and any(
                content.startswith(prefix) and content[len(prefix):].split()
                and content[len(prefix):].split()[0].casefold() in {"war", "corso", "training", "qualifiche"}
                for prefix in prefixes
            ):
                return True
            closing = any(content.startswith(prefix) and content[len(prefix):].casefold().split() == ["ticket", "close"] for prefix in prefixes)
            community = self.commands.community
            if not closing or community is None or not community.store.ticket(guild_id, channel_id):
                return False

        return True

    def _handle_message_create(
        self,
        message,
    ):
        if not self._message_allowed(
            message
        ):
            return

        try:
            response = self.commands.handle(message)
        except Exception:
            log.exception("Errore esecuzione comando Fluxer")
            response = "⚠️ Comando non completato. Verifica i log del bot."

        if not response:
            return

        try:
            self.send_message(
                channel_id=(
                    message[
                        "channel_id"
                    ]
                ),
                content=response,
                reply_to=(
                    message.get("id")
                ),
                guild_id=(
                    message.get(
                        "guild_id"
                    )
                ),
            )

        except Exception:
            log.exception(
                "Errore risposta comando Fluxer"
            )

    def _on_open(
        self,
        ws,
    ):
        log.info(
            "Gateway socket aperto: %s",
            self.gateway_url,
        )

    def _on_message(
        self,
        ws,
        raw,
    ):
        try:
            payload = json.loads(
                raw
            )
        except Exception:
            log.warning(
                "Gateway payload JSON non valido"
            )
            return

        if payload.get("s") is not None:
            self.sequence = payload["s"]

        op = payload.get("op")

        if op == 10:
            interval = (
                payload.get("d")
                or {}
            ).get(
                "heartbeat_interval",
                30000,
            )

            self._start_heartbeat(
                interval
            )

            self._identify()
            return

        if op == 11:
            return

        if op == 7:
            log.warning(
                "Gateway richiede reconnect"
            )
            try:
                ws.close()
            except Exception:
                pass
            return

        if op != 0:
            return

        event = payload.get("t")
        data = payload.get("d")

        if event == "READY":
            data = data or {}

            self.session_id = data.get(
                "session_id"
            )

            user = data.get("user") or {}

            if user.get("id"):
                self.bot_user_id = str(
                    user["id"]
                )

            log.info(
                "DRV Fluxer Bot READY come %s (%s)",
                user.get("username")
                or "bot",
                self.bot_user_id
                or "ID sconosciuto",
            )

            return

        if event == "MESSAGE_CREATE":
            if isinstance(data, dict):
                self._handle_message_create(
                    data
                )

    def _on_error(
        self,
        ws,
        error,
    ):
        log.error(
            "Gateway error: %s",
            error,
        )

    def _on_close(
        self,
        ws,
        status_code,
        message,
    ):
        self._heartbeat_stop.set()

        log.warning(
            "Gateway chiuso code=%s msg=%s",
            status_code,
            message,
        )

    def run_forever(
        self,
    ):
        self.validate_config()

        self.test_rest()
        if self.commands.community is not None:
            self.commands.community.start()

        backoff = 2

        while True:
            self.sequence = None
            self.session_id = None
            self._identified = False
            self._heartbeat_stop.set()

            self.ws = websocket.WebSocketApp(
                self.gateway_url,
                on_open=self._on_open,
                on_message=self._on_message,
                on_error=self._on_error,
                on_close=self._on_close,
            )

            try:
                self.ws.run_forever(
                    ping_interval=0,
                    ping_timeout=None,
                )
            except KeyboardInterrupt:
                self._heartbeat_stop.set()
                if self.commands.community is not None:
                    self.commands.community.stop()
                raise
            except Exception:
                log.exception(
                    "Gateway run_forever fallito"
                )

            log.info(
                "Reconnect Gateway tra %ss",
                backoff,
            )

            time.sleep(
                backoff
            )

            backoff = min(
                backoff * 2,
                30,
            )


