import logging
import os
import re

from xp.levels import level_for_xp, level_name_for_xp
from fluxer.link_store import LinkStore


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


def _clean_reason(value):
    value = re.sub(r"\s+", "_", str(value or "").strip().upper())
    value = re.sub(r"[^A-Z0-9_+-]", "", value)
    return value[:64] or "MANUAL"


class BotCommands:
    def __init__(self, database, xp_engine):
        self.db = database
        self.xp = xp_engine
        self.links = LinkStore(database)
        self.links.initialize()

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
            "`.whoami` — mostra ID Fluxer e identità collegate",
            "`.link <arma3|reforger> <nome>` — collega il profilo di gioco",
            "`.unlink <arma3|reforger>` — rimuove un collegamento",
            "`.ping` — test del bot",
        ]

        if admin:
            lines += [
                "",
                "**Admin**",
                "`.bind <fluxer_id> <arma3|reforger> <nome>`",
                "`.award <arma3|reforger> <nome> <xp> <motivo>`",
            ]

        return "\n".join(lines)

    def profile_text(self, user_id):
        links = self.links.links_for_user(user_id)

        if not links:
            return (
                "Non hai ancora un'identità di gioco collegata.\n"
                "Usa `!link arma3 <nome>` oppure `!link reforger <nome>` "
                "se il self-link è abilitato."
            )

        total_xp = 0
        lines = ["🏅 **Profilo XP DRV**", ""]

        for item in links:
            xp = int(item.get("xp") or 0)
            rating = int(item.get("rating") or 1000)
            total_xp += xp

            level = level_for_xp(xp)
            level_name = level_name_for_xp(xp)

            lines.append(
                f"**{item['server']} — {item['display_name']}**"
            )
            lines.append(
                 f"XP: `{xp}` • Grado: **{level_name}** • Rating: `{rating}`"
            )

            today = self.db.get_xp_today(
                item["external_id"],
                getattr(
                    self.xp,
                    "daily_cap_timezone",
                    "Europe/Rome",
                ),
            )

            cap = int(
                getattr(
                    self.xp,
                    "daily_cap",
                    0,
                )
            )

            if cap > 0:
                lines.append(
                    f"Oggi: `{today}/{cap} XP`"
                )

            lines.append("")

        if len(links) > 1:
            lines.append(
                f"**XP complessivi collegati:** `{total_xp}`"
            )

        return "\n".join(lines).strip()

    def rank_text(self, user_id):
        links = self.links.links_for_user(user_id)

        if not links:
            return "Nessuna identità di gioco collegata."

        lines = ["📊 **Posizione DRV**", ""]

        for item in links:
            row = self.links.rank_for_player(
                item["external_id"]
            )

            if not row:
                continue

            rank_xp = int(row["xp"] or 0)
            rank_name = level_name_for_xp(rank_xp)

            lines.append(
                f"**{item['server']} — {row['display_name']}**\n"
                f"Posizione: `#{row['rank']}` • "
                f"Grado: **{rank_name}** • "
                f"`{rank_xp} XP`"
            )

        return "\n".join(lines)

    def leaderboard_text(self, args):
        server = None
        limit = 10

        if args:
            first = args[0].casefold()

            if first in {"arma3", "reforger"}:
                server = first
                args = args[1:]

        if args:
            try:
                limit = max(1, min(int(args[0]), 20))
            except ValueError:
                return (
                    "Uso: `!leaderboard [arma3|reforger] [1-20]`"
                )

        rows = self.links.leaderboard(
            server=server,
            limit=limit,
        )

        if not rows:
            return "Nessun giocatore presente nella classifica."

        title = "🏆 **DRV XP Leaderboard"
        if server:
            title += f" — {server.upper()}"
        title += "**"

        lines = [title, ""]

        for pos, row in enumerate(rows, 1):
            source = row["external_id"].split(":", 1)[0].upper()
            xp = int(row["xp"] or 0)
            rank_name = level_name_for_xp(xp)

            lines.append(
                f"`{pos:>2}.` **{row['display_name']}** "
                f"— `{xp} XP` • **{rank_name}** "
                f"• {source}"
            )

        return "\n".join(lines)

    def link_self(self, user_id, args):
        if not self.allow_self_link:
            return (
                "Il collegamento autonomo è disabilitato. "
                "Un amministratore deve usare `!bind`."
            )

        if len(args) < 2:
            return "Uso: `!link <arma3|reforger> <nome giocatore>`"

        server = args[0]
        name = " ".join(args[1:]).strip()

        player = self.links.find_player(
            server,
            name,
        )

        if not player:
            return (
                "Giocatore non trovato nel database. "
                "Deve essere stato rilevato almeno una volta dal monitor A2S."
            )

        ok, error = self.links.link(
            user_id,
            server,
            player,
        )

        if not ok:
            return error or "Impossibile creare il collegamento."

        return (
            f"✅ Collegato **{player['display_name']}** "
            f"(`{player['external_id']}`) al tuo account Fluxer."
        )

    def unlink_self(self, user_id, args):
        if not args:
            return "Uso: `!unlink <arma3|reforger>`"

        ok = self.links.unlink(
            user_id,
            args[0],
        )

        return (
            "✅ Collegamento rimosso."
            if ok
            else "Nessun collegamento trovato."
        )

    def whoami_text(self, user_id):
        rows = self.links.links_for_user(
            user_id
        )

        lines = [
            "🪪 **Identità DRV**",
            f"Fluxer ID: `{user_id}`",
        ]

        if not rows:
            lines.append(
                "Nessuna identità di gioco collegata."
            )
            return "\n".join(lines)

        lines.append("")

        for row in rows:
            lines.append(
                f"• **{row['server']}** → "
                f"{row['display_name']} (`{row['external_id']}`)"
            )

        return "\n".join(lines)

    def admin_bind(self, author_id, args):
        if not self.is_admin(author_id):
            return "⛔ Comando riservato agli amministratori."

        if len(args) < 3:
            return (
                "Uso: `!bind <fluxer_user_id> "
                "<arma3|reforger> <nome giocatore>`"
            )

        target_user_id = args[0]
        server = args[1]
        name = " ".join(args[2:]).strip()

        player = self.links.find_player(
            server,
            name,
        )

        if not player:
            return "Giocatore non trovato nel database."

        ok, error = self.links.link(
            target_user_id,
            server,
            player,
        )

        if not ok:
            return error or "Impossibile creare il collegamento."

        return (
            f"✅ `{target_user_id}` → "
            f"**{player['display_name']}** "
            f"(`{player['external_id']}`)"
        )

    def admin_award(self, author_id, message_id, args):
        if not self.is_admin(author_id):
            return "⛔ Comando riservato agli amministratori."

        if len(args) < 4:
            return (
                "Uso: `!award <arma3|reforger> "
                "<nome> <xp> <motivo>`\n"
                "Per nomi con spazi usa l'external ID oppure rinomina "
                "temporaneamente il giocatore; esempio semplice: "
                "`!award arma3 Alex 50 MISSIONE_UFFICIALE`"
            )

        server = args[0]

        # Cerchiamo il primo argomento numerico dopo il server:
        amount_index = None
        for index in range(2, len(args)):
            try:
                int(args[index])
                amount_index = index
                break
            except ValueError:
                continue

        if amount_index is None:
            return "XP non valido."

        name = " ".join(args[1:amount_index]).strip()

        try:
            amount = int(args[amount_index])
        except ValueError:
            return "XP non valido."

        if amount == 0 or amount < -10000 or amount > 10000:
            return "XP consentito per singola operazione: da -10000 a +10000, escluso 0."

        reason = _clean_reason(
            " ".join(
                args[amount_index + 1:]
            )
        )

        player = self.links.find_player(
            server,
            name,
        )

        if not player:
            return "Giocatore non trovato."

        event_key = (
            f"fluxer-manual:{message_id}"
        )

        ok = self.db.add_xp(
            external_id=player["external_id"],
            display_name=player["display_name"],
            amount=amount,
            reason=reason,
            source="fluxer_admin",
            event_key=event_key,
        )

        if not ok:
            return (
                "Operazione già registrata oppure non applicabile."
            )

        updated = self.db.get_player(
            player["external_id"]
        )

        return (
            f"✅ **{player['display_name']}**: "
            f"`{amount:+d} XP` ({reason}). "
            f"Totale: `{updated['xp']} XP`."
        )

    def handle(self, message):
        content = str(message.get("content") or "").strip()

        if not content.startswith(self.prefix):
            return None

        author = message.get("author") or {}
        author_id = str(author.get("id") or "")

        raw = content[len(self.prefix):].strip()

        if not raw:
            return None

        parts = raw.split()
        command = parts[0].casefold()
        args = parts[1:]

        if command in {"help", "commands", "comandi"}:
            return self.help_text(
                self.is_admin(author_id)
            )

        if command == "ping":
            return "🏓 Pong — DRV Bot online."

        if command in {"xp", "profile", "profilo"}:
            return self.profile_text(
                author_id
            )

        if command in {"rank", "posizione"}:
            return self.rank_text(
                author_id
            )

        if command in {"leaderboard", "top", "classifica"}:
            return self.leaderboard_text(
                args
            )

        if command == "link":
            return self.link_self(
                author_id,
                args,
            )

        if command == "unlink":
            return self.unlink_self(
                author_id,
                args,
            )

        if command in {"whoami", "id"}:
            return self.whoami_text(
                author_id
            )

        if command == "bind":
            return self.admin_bind(
                author_id,
                args,
            )

        if command == "award":
            return self.admin_award(
                author_id,
                str(message.get("id") or ""),
                args,
            )

        return None
