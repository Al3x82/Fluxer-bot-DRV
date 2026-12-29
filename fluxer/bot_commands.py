import logging
import os

from fluxer.players import players_text


log = logging.getLogger("drv-fluxer-bot")


def _env_bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in {
        "1", "true", "yes", "on"
    }


def _split_ids(value):
    return {
        x.strip()
        for x in str(value or "").split(",")
        if x.strip()
    }


class BotCommands:
    def __init__(self, database, xp_engine, config=None):
        self.db = database
        self.xp = xp_engine
        self.community = None
        self.community_config = (config or {}).get("community") or {}
        self.allow_text_slash = bool(self.community_config.get("text_slash_aliases", True))

        self.prefix = os.getenv(
            "FLUXER_BOT_PREFIX",
            "!",
        )

        self.admin_ids = _split_ids(
            os.getenv(
                "FLUXER_BOT_ADMIN_IDS",
                "",
            )
        )

        self.allow_self_link = _env_bool(
            "FLUXER_BOT_ALLOW_SELF_LINK",
            False,
        )

    def is_admin(self, user_id):
        return str(user_id) in self.admin_ids

    def help_text(self, admin=False):
        lines = [
            "🤖 **DRV Bot — comandi**",
            "",
            "`.xp` — mostra il tuo XP collegato",
            "`.rank` — mostra la tua posizione",
            "`.leaderboard [arma3|reforger] [N]` — classifica XP",
            "`.drv` — profilo e account DRV",
            "`.top [arma3|reforger] [N]` — classifica DRV",
            "`.ping` — test del bot",
            "`.war aiuto` — missioni, squadre e iscrizioni",
            "`.training aiuto` — corsi, sessioni, valutazioni e qualifiche",
            "`.qualifiche [@utente]` — qualifiche attuali",
            "`.players [arma3|reforger|ts]` — ultima presenza rilevata",
            "`.ticket open <oggetto>` / `.ticket close` / `.ticket list`",
        ]

        if admin:
            lines += [
                "",
                "**Admin**",
                "`.drv award ID XP motivo` — assegna o rettifica XP",
                "`.drv awardlog ID` — storico XP amministrativi",
                "`.rolesync [utente]` — sincronizza i gradi XP",
            ]

        lines += ["", "**Staff (se abilitato)**",
                  "`.roster sync` / `.roster refresh @utente` — schede roster",
                  "`.mission` — registro missioni, eventi e sticker",
                  "`.warn <utente> <motivo>` / `.warnings <utente>`",
                  "`.kick <utente> <motivo>` / `.ban <utente> <motivo>`",
                  "`.unban <utente> <motivo>` / `.purge <1-100>`",
                  "`.confirm <codice>` — conferma una richiesta entro 2 minuti"]
        if self.allow_text_slash:
            lines.append("Gli alias `/comando` sono messaggi testuali, non slash nativi.")

        return "\n".join(lines).replace("`.", f"`{self.prefix}")


    def handle(self, message):
        content = str(message.get("content") or "").strip()

        active_prefix = self.prefix
        if self.allow_text_slash and content.startswith("/"):
            active_prefix = "/"
        if not content.startswith(active_prefix):
            return None

        author = message.get("author") or {}
        author_id = str(author.get("id") or "")

        raw = content[len(active_prefix):].strip()

        if not raw:
            return None

        parts = raw.split()
        command = parts[0].casefold()
        args = parts[1:]
        if command in {"bind", "unbind", "link", "unlink"}:
            return "Collegamenti gestiti dallo staff tramite DRV. Consulta `.drv`."
        if command in {"whoami", "id"}:
            command, args = "drv", []
        if command in {"classifica", "fxleaderboard", "fxtop", "fxclassifica"}:
            command = "top"

        if command in {"xp", "profile", "profilo", "rank", "posizione", "leaderboard", "top"}:
            from drv_progress import reply
            alias = {"profile": "xp", "profilo": "xp", "posizione": "rank"}
            return reply(
                self.db,
                "fluxer",
                author_id,
                alias.get(command, command),
                args,
            )

        if command == "drv":
            from identity.commands import fluxer_command
            return fluxer_command(self, message, args)

        if command == "players":
            return players_text(
                os.getenv("STATE_FILE", "/opt/drv-bot/state/drv-state.json"),
                args, self.prefix,
                max_age=max(30, int(self.community_config.get("state_max_age_seconds", 120))),
            )

        if command in {"corso", "training", "qualifiche", "war", "roster", "mission", "ticket", "rolesync", "warn", "warnings", "kick", "ban", "unban", "purge", "confirm"}:
            if self.community is None:
                return "Modulo community non inizializzato."
            return self.community.handle(message, command, args)

        if command in {"help", "commands", "comandi"}:
            return self.help_text(
                self.is_admin(author_id)
            )

        if command == "ping":
            return "🏓 Pong — DRV Bot online."

        if command == "award":
            return (
                "Usa `.drv award ID XP motivo`. "
                "Consulta `.drv lista` per gli ID."
            )

        return None


