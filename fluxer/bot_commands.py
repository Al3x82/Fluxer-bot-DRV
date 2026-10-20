import logging
import os
import re

from xp.levels import level_for_xp, level_name_for_xp
from fluxer.link_store import LinkStore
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


def _clean_reason(value):
    value = re.sub(r"\s+", "_", str(value or "").strip().upper())
    value = re.sub(r"[^A-Z0-9_+-]", "", value)
    return value[:64] or "MANUAL"


class BotCommands:
    def __init__(self, database, xp_engine, config=None):
        self.db = database
        self.xp = xp_engine
        self.links = LinkStore(database)
        self.links.initialize()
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
            "`.fxleaderboard [N]` — classifica XP dei membri Fluxer",
            "`.whoami` — mostra ID Fluxer e identità collegate",
            "`.link <arma3|reforger> <nome>` — collega il profilo di gioco",
            "`.unlink <arma3|reforger>` — rimuove un collegamento",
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
                "`.bind <fluxer_id> <arma3|reforger> <nome>`",
                "`.award <arma3|reforger> <nome> <xp> <motivo>`",
                "`.rolesync [utente]` — sincronizza i gradi XP",
            ]

        lines += ["", "**Staff (se abilitato)**",
                  "`.roster sync` / `.roster refresh @utente` — schede roster",
                  "`.roster bind @utente <gioco> <nome>` / `.roster unbind @utente <gioco>`",
                  "`.mission` — registro missioni, eventi e sticker",
                  "`.warn <utente> <motivo>` / `.warnings <utente>`",
                  "`.kick <utente> <motivo>` / `.ban <utente> <motivo>`",
                  "`.unban <utente> <motivo>` / `.purge <1-100>`",
                  "`.confirm <codice>` — conferma una richiesta entro 2 minuti"]
        if self.allow_text_slash:
            lines.append("Gli alias `/comando` sono messaggi testuali, non slash nativi.")

        return "\n".join(lines).replace("`.", f"`{self.prefix}")

    def profile_text(self, user_id):
            profile = self.links.profile_for_user(
                user_id
            )

            if not profile:
                return (
                    "Non hai ancora un'identità di gioco collegata.\n"
                    "Usa `.link arma3 <nome>` oppure "
                    "`.link reforger <nome>` "
                    "se il self-link è abilitato."
                )

            identities = profile["identities"]

            total_xp = int(
                profile.get("xp") or 0
            )

            total_seconds = int(
                profile.get("active_seconds") or 0
            )

            total_hours = total_seconds // 3600
            total_minutes = (
                total_seconds % 3600
            ) // 60

            rank_name = level_name_for_xp(
                total_xp
            )

            timezone_name = getattr(
                self.xp,
                "daily_cap_timezone",
                "Europe/Rome",
            )

            cap = int(
                getattr(
                    self.xp,
                    "daily_cap",
                    0,
                )
            )

            total_today = 0

            for item in identities:
                total_today += int(
                    self.db.get_xp_today(
                        item["external_id"],
                        timezone_name,
                    )
                    or 0
                )

            lines = [
                "## 🏅 **Profilo DRV**",
                f"Grado: **{rank_name}**",
                f"XP totali: `{total_xp}`",
                (
                    f"Tempo di gioco: "
                    f"`{total_hours}h {total_minutes:02d}m`"
                ),
            ]

            if cap > 0:
                lines.append(
                    f"Oggi: `{total_today}/{cap} XP`"
                )

            lines.append("")

            for item in identities:
                xp = int(
                    item.get("xp") or 0
                )

                rating = int(
                    item.get("rating") or 1000
                )

                seconds = int(
                    item.get("active_seconds") or 0
                )

                hours = seconds // 3600
                minutes = (
                    seconds % 3600
                ) // 60

                lines.append(
                    f"## 🎮 **{item['server']} — "
                    f"## {item['display_name']}**"
                )

                lines.append(
                    f"XP: `{xp}` • "
                    f"Tempo: `{hours}h {minutes:02d}m` • "
                    f"Rating: `{rating}`"
                )

                lines.append("")

            return "\n".join(lines).strip()

    def rank_text(self, user_id):
        row = self.links.unified_rank_for_user(
            user_id
        )

        if not row:
            return (
                "Non hai ancora un'identità di gioco collegata."
            )

        xp = int(row["xp"] or 0)
        rank_name = level_name_for_xp(xp)

        return "\n".join(
            [
                "📊 **Posizione DRV**",
                "",
                f"Posizione: `#{row['rank']}`",
                f"Grado: **{rank_name}**",
                f"XP totali: `{xp}`",
            ]
        )

    def leaderboard_text(self, server=None, limit=10):
        rows = self.links.leaderboard(
            server=server,
            limit=limit,
        )

        if not rows:
            return "🏆 **DRV XP Leaderboard**\n\nNessun giocatore classificato."

        lines = [
            "🏆 **DRV XP Leaderboard**",
            "",
        ]

        for pos, row in enumerate(rows, 1):
            xp = int(row["xp"] or 0)
            rank_name = level_name_for_xp(xp)

            source = (
                row["external_id"]
                .split(":", 1)[0]
                .upper()
            )

            lines.append(
                f"`{pos:>2}.` "
                f"**{row['display_name']}** "
                f"— `{xp} XP` • "
                f"**{rank_name}** • "
                f"{source}"
            )

        return "\n".join(lines)

    def fxleaderboard_text(self, limit=10):
            rows = self.links.unified_leaderboard(
                limit
            )
    
            if not rows:
                return (
                    "🏆 **DRV Fluxer Leaderboard**\n\n"
                    "Nessun membro Fluxer classificato."
                )
    
            lines = [
                "🏆 **DRV Fluxer Leaderboard**",
                "",
            ]
    
            for pos, row in enumerate(
                rows,
                1,
            ):
                xp = int(row["xp"] or 0)
    
                rank_name = level_name_for_xp(
                    xp
                )
    
                servers = " + ".join(
                    row.get("servers") or []
                )
    
                lines.append(
                    f"`{pos:>2}.` "
                    f"**{row['display_name']}** "
                    f"— `{xp} XP` • "
                    f"**{rank_name}**"
                    + (
                        f" • {servers}"
                        if servers
                        else ""
                    )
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

        if command in {"xp", "profile", "profilo"}:
            return self.profile_text(
                author_id
            )

        if command in {"rank", "posizione"}:
            return self.rank_text(
                author_id
            )

        if command in {"leaderboard", "top", "classifica"}:
            usage = (
                f"Uso: `{self.prefix}leaderboard [arma3|reforger] [N]`\n"
                f"Esempi: `{self.prefix}leaderboard`, "
                f"`{self.prefix}leaderboard 10`, "
                f"`{self.prefix}leaderboard arma3 10`"
            )
            server = None
            limit = 10

            if args:
                if args[0].casefold() in {"arma3", "reforger"}:
                    server = args[0].casefold()
                    limit_args = args[1:]
                else:
                    limit_args = args

                if len(limit_args) > 1:
                    return usage

                if limit_args:
                    try:
                        limit = int(limit_args[0])
                    except ValueError:
                        return usage

            limit = max(1, min(limit, 25))

            return self.leaderboard_text(
                server=server,
                limit=limit,
            )

        if command in {
            "fxleaderboard",
            "fxtop",
            "fxclassifica",
        }:
            limit = 10

            if args:
                try:
                    limit = int(args[0])
                except (ValueError, TypeError):
                    return (
                        "Uso: `.fxleaderboard [N]`\n"
                        "Esempio: `.fxleaderboard 10`"
                    )

            limit = max(1, min(limit, 25))

            return self.fxleaderboard_text(
                limit=limit
            )

        if command in {"link", "unlink"} and (self.community_config.get("roster") or {}).get("enabled", False):
            return "Roster attivo: collegamenti gestiti esclusivamente dallo staff."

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


