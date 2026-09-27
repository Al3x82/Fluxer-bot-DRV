import logging
import os
from pathlib import Path

import requests


log = logging.getLogger("drv-bot")


class FluxerWebhook:
    def __init__(self):
        self.webhook = os.getenv("FLUXER_WEBHOOK_URL", "").strip()
        self.message_id_file = Path(
            os.getenv(
                "MESSAGE_ID_FILE",
                "/opt/drv-bot/state/fluxer_status_message_id",
            )
        )

    def load_message_id(self):
        try:
            return self.message_id_file.read_text().strip()
        except FileNotFoundError:
            return None

    def save_message_id(self, message_id):
        self.message_id_file.parent.mkdir(parents=True, exist_ok=True)
        self.message_id_file.write_text(str(message_id))

    def send(self, message):
        if not self.webhook:
            log.warning("FLUXER_WEBHOOK_URL non configurato")
            return False

        response = requests.post(
            self.webhook + "?wait=true",
            json={"content": message},
            timeout=10,
        )

        if response.status_code >= 300:
            log.error(
                "Fluxer webhook HTTP %s: %s",
                response.status_code,
                response.text[:500],
            )
            return False

        try:
            message_id = response.json().get("id")
            if message_id:
                self.save_message_id(message_id)
        except Exception:
            log.warning("Impossibile leggere il message ID Fluxer")

        return True

    def update(self, message):
        if not self.webhook:
            return False

        message_id = self.load_message_id()
        if not message_id:
            return self.send(message)

        url = self.webhook.rstrip("/") + f"/messages/{message_id}"

        try:
            response = requests.patch(
                url,
                json={"content": message},
                timeout=10,
            )

            if response.status_code < 300:
                return True

            if response.status_code == 404:
                try:
                    self.message_id_file.unlink()
                except FileNotFoundError:
                    pass
                return self.send(message)

            log.warning(
                "Fluxer update HTTP %s: %s",
                response.status_code,
                response.text[:500],
            )
            return False

        except Exception:
            log.exception("Errore aggiornamento Fluxer")
            return False
