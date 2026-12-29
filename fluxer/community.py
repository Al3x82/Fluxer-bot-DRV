"""Configurable XP roles, private tickets and explicit staff moderation."""
import logging
import os
import re
import secrets
import threading

from fluxer.community_store import CommunityStore
from fluxer.roster import RosterService
from fluxer.war_room import WarRoom
from fluxer.training import TrainingService
from fluxer.players import safe_text
from xp.levels import level_for_xp

log = logging.getLogger("drv-community")
VIEW = 1 << 10
SEND = 1 << 11
HISTORY = 1 << 16
ATTACH = 1 << 15
READ_WRITE = VIEW | SEND | HISTORY | ATTACH
MANAGE_CHANNELS = 1 << 4
MANAGE_ROLES = 1 << 28
MANAGE_MESSAGES = 1 << 13
KICK = 1 << 1
BAN = 1 << 2
ADMIN = 1 << 3


def user_id(value):
    match = re.fullmatch(r"(?:<@!?(\d+)>|(\d+))", str(value))
    if not match:
        raise ValueError("Indica un ID utente numerico o una menzione.")
    return match.group(1) or match.group(2)


class CommunityService:
    def __init__(self, database, client, commands, config):
        self.client = client
        self.commands = commands
        self.cfg = config.get("community") or {}
        self.guild = client.guild_id
        self.store = CommunityStore(database)
        self.store.initialize()
        self.operator_ids = {x.strip() for x in os.getenv("BOT_OPERATOR_IDS", "").split(",") if x.strip()}
        self.staff_roles = {str(x) for x in self.cfg.get("staff_role_ids", [])}
        self.role_cfg = self.cfg.get("roles") or {}
        self.ticket_cfg = self.cfg.get("tickets") or {}
        self.mod_cfg = self.cfg.get("moderation") or {}
        self.log_channel = str(self.cfg.get("log_channel_id") or "")
        self._stop = threading.Event()
        self._role_lock = threading.Lock()
        self._thread = None
        self.roster = RosterService(self, database)
        self.war = WarRoom(self, database)
        self.training = TrainingService(self, database)

    def api(self, method, path, body=None):
        return self.client.api_request(method, path, json_body=body)

    def member(self, target):
        return self.api("GET", f"/guilds/{self.guild}/members/{target}")

    def is_staff(self, actor):
        if self.commands.is_admin(actor) or actor in self.operator_ids:
            return True
        if not self.staff_roles:
            return False
        return bool(self.staff_roles.intersection(str(x) for x in self.member(actor).get("roles", [])))

    def context(self, message):
        if not self.guild or str(message.get("guild_id") or "") != self.guild:
            raise ValueError("Comando disponibile soltanto nella community configurata.")
        actor = str((message.get("author") or {}).get("id") or "")
        channel = str(message.get("channel_id") or "")
        if not actor.isdecimal() or not channel.isdecimal():
            raise ValueError("Contesto del comando non valido.")
        return actor, channel

    def permissions(self, roles, member):
        ids = {self.guild, *(str(x) for x in member.get("roles", []))}
        result = 0
        for role in roles:
            if str(role["id"]) in ids:
                result |= int(role.get("permissions") or 0)
        return result

    @staticmethod
    def highest(roles, member):
        ids = {str(x) for x in member.get("roles", [])}
        return max((int(r.get("position") or 0) for r in roles if str(r["id"]) in ids), default=0)

    def bot_permission(self, permission, roles=None):
        if not self.client.bot_user_id:
            raise ValueError("Bot non ancora autenticato.")
        roles = roles if roles is not None else self.api("GET", f"/guilds/{self.guild}/roles")
        bot = self.member(self.client.bot_user_id)
        perms = self.permissions(roles, bot)
        if not (perms & ADMIN or perms & permission == permission):
            raise ValueError("Il bot non ha i permessi necessari nella community.")
        return roles, bot

    def protect_target(self, actor, target, permission):
        info = self.api("GET", f"/guilds/{self.guild}")
        protected = {actor, self.client.bot_user_id, str(info.get("owner_id") or ""), *self.commands.admin_ids, *self.operator_ids}
        if target in protected:
            raise ValueError("Non puoi moderare te stesso, il bot, il proprietario o un membro dello staff configurato.")
        roles, bot = self.bot_permission(permission)
        member = self.member(target)
        if self.staff_roles.intersection(str(x) for x in member.get("roles", [])) or self.permissions(roles, member) & ADMIN:
            raise ValueError("Il membro dello staff o amministratore è protetto.")
        if self.highest(roles, member) >= self.highest(roles, bot):
            raise ValueError("Il ruolo del destinatario non è inferiore al ruolo del bot.")
        if actor != str(info.get("owner_id") or ""):
            if self.highest(roles, member) >= self.highest(roles, self.member(actor)):
                raise ValueError("Il ruolo del destinatario non è inferiore al tuo ruolo.")

    def notify_log(self, text):
        if self.log_channel:
            try:
                self.client.send_message(self.log_channel, text, guild_id=self.guild)
            except Exception:
                log.exception("Invio log community fallito; dati conservati nel database")

    def ticket_overwrites(self, owner, closed=False):
        grants = {}
        for role in self.staff_roles:
            if role == self.guild or not role.isdecimal():
                raise ValueError("Configura ruoli staff validi, diversi da @everyone.")
            grants[(role, 0)] = {"id": role, "type": 0, "allow": str(READ_WRITE), "deny": "0"}
        staff_users = self.commands.admin_ids | self.operator_ids | {self.client.bot_user_id}
        staff_users.discard(owner)
        for staff in staff_users:
            if not staff or not staff.isdecimal():
                raise ValueError("ID staff o bot non valido.")
            grants[(staff, 1)] = {"id": staff, "type": 1, "allow": str(READ_WRITE), "deny": "0"}
        grants[(owner, 1)] = {"id": owner, "type": 1, "allow": str(VIEW | HISTORY if closed else READ_WRITE), "deny": str(SEND | ATTACH if closed else 0)}
        return [{"id": self.guild, "type": 0, "allow": "0", "deny": str(VIEW)}, *grants.values()]

    def validate_private_channel(self, channel, owner):
        overwrites = channel.get("permission_overwrites") or []
        allowed = {(self.guild, 0), (owner, 1), (self.client.bot_user_id, 1)}
        allowed.update((uid, 1) for uid in self.commands.admin_ids | self.operator_ids)
        allowed.update((rid, 0) for rid in self.staff_roles)
        everyone = next((o for o in overwrites if str(o.get("id")) == self.guild and int(o.get("type", -1)) == 0), {})
        if not int(everyone.get("deny") or 0) & VIEW or int(everyone.get("allow") or 0) & VIEW:
            raise ValueError("La categoria e i canali ticket devono negare Visualizza canale a @everyone.")
        for overwrite in overwrites:
            key = (str(overwrite.get("id")), int(overwrite.get("type", -1)))
            if int(overwrite.get("allow") or 0) & VIEW and key not in allowed:
                raise ValueError("La categoria o il canale ticket concede accesso a ruoli o utenti estranei allo staff configurato.")

    def ticket_command(self, message, args):
        if not self.ticket_cfg.get("enabled", False):
            return "Ticket disabilitati: configura community.tickets."
        actor, channel = self.context(message)
        if (message.get("author") or {}).get("bot"):
            raise ValueError("I ticket possono essere gestiti soltanto da utenti umani.")
        sub = args[0].casefold() if args else ""
        if sub == "open" and len(args) > 1:
            self.bot_permission(MANAGE_CHANNELS | MANAGE_ROLES)
            category = str(self.ticket_cfg.get("category_id") or "")
            if not category.isdecimal():
                raise ValueError("Configura community.tickets.category_id.")
            parent = self.api("GET", f"/channels/{category}")
            if str(parent.get("guild_id")) != self.guild or parent.get("type") != 4:
                raise ValueError("La categoria ticket deve appartenere alla community configurata.")
            self.validate_private_channel(parent, actor)
            overwrites = self.ticket_overwrites(actor)
            subject = " ".join(args[1:])[:250]
            message_id = str(message.get("id") or "")
            if not message_id.isdecimal():
                raise ValueError("ID messaggio necessario per evitare ticket duplicati.")
            row, created = self.store.reserve_ticket(self.guild, actor, subject, message_id)
            if not created:
                if row and row.get("channel_id"):
                    return f"Ticket già registrato ({row['status']}): <#{row['channel_id']}>."
                return "Un ticket è già in creazione o richiede verifica dello staff. Non verrà duplicato."
            try:
                result = self.api("POST", f"/guilds/{self.guild}/channels", {
                    "type": 0, "name": f"ticket-{row['id']}", "parent_id": category,
                    "topic": f"DRV ticket #{row['id']} · owner {actor}", "permission_overwrites": overwrites,
                })
                ticket_channel = str(result["id"])
                # Retain the channel ID even if the subsequent verification fails.
                self.store.set_ticket_channel(row["id"], ticket_channel)
                actual = self.api("GET", f"/channels/{ticket_channel}")
                if str(actual.get("guild_id")) != self.guild:
                    raise ValueError("Canale ticket restituito da un'altra community.")
                self.validate_private_channel(actual, actor)
            except Exception as exc:
                self.store.ticket_error(row["id"], type(exc).__name__)
                raise
            try:
                self.client.send_message(ticket_channel, f"🎫 **Ticket #{row['id']}**\nRichiedente: `{actor}`\nOggetto: {safe_text(subject)}\nLo staff risponderà qui. Chiusura: `{self.commands.prefix}ticket close`.", guild_id=self.guild)
            except Exception:
                log.exception("Ticket creato; invio intestazione fallito")
            self.notify_log(f"🎫 Ticket #{row['id']} aperto da `{actor}`: <#{ticket_channel}>.")
            return f"🎫 Ticket aperto: <#{ticket_channel}>."
        if sub == "close" and len(args) == 1:
            row = self.store.ticket(self.guild, channel)
            if not row or row["status"] == "closed":
                return "Questo canale non è un ticket aperto."
            if actor != row["owner_id"] and not self.is_staff(actor):
                raise ValueError("Soltanto richiedente e staff possono chiudere il ticket.")
            self.bot_permission(MANAGE_CHANNELS | MANAGE_ROLES)
            self.api("PATCH", f"/channels/{channel}", {"name": f"closed-ticket-{row['id']}", "permission_overwrites": self.ticket_overwrites(row["owner_id"], closed=True)})
            self.store.close_ticket(row["id"], actor)
            self.notify_log(f"🎫 Ticket #{row['id']} chiuso da `{actor}`. Cronologia conservata in <#{channel}>.")
            return "✅ Ticket chiuso. Il richiedente conserva accesso alla cronologia in sola lettura."
        if sub == "list" and len(args) == 1:
            owner = None if self.is_staff(actor) else actor
            rows = self.store.tickets(self.guild, owner)
            return "🎫 **Ticket recenti**\n" + ("\n".join(f"#{r['id']} · {r['status']} · " + (f"<#{r['channel_id']}>" if r.get('channel_id') else 'in verifica') for r in rows) or "Nessun ticket.")
        return f"Uso: `{self.commands.prefix}ticket open <oggetto>` · `ticket close` · `ticket list`"

    def sync_roles(self, target=None):
        if not self.role_cfg.get("enabled", False):
            return "Sincronizzazione ruoli disabilitata."
        if not self.guild:
            raise ValueError("Configura FLUXER_BOT_GUILD_ID.")
        if not self._role_lock.acquire(blocking=False):
            return "Sincronizzazione già in corso."
        try:
            mapping = {int(level): str(role) for level, role in (self.role_cfg.get("level_role_ids") or {}).items()}
            if set(mapping) != set(range(1, 11)) or len(set(mapping.values())) != 10 or any(not x.isdecimal() or x == self.guild for x in mapping.values()):
                raise ValueError("Configura dieci ID di ruolo distinti, uno per ogni livello da 1 a 10.")
            roles, bot = self.bot_permission(MANAGE_ROLES)
            by_id = {str(r['id']): r for r in roles}
            for role in mapping.values():
                data = by_id.get(role)
                if not data or data.get("managed") or int(data.get("permissions") or 0) != 0 or int(data.get("position") or 0) >= self.highest(roles, bot):
                    raise ValueError("I ruoli XP devono esistere, avere permessi zero, essere non gestiti e inferiori al ruolo del bot.")
            changed = errors = 0
            from drv_roles import fluxer_users

            rows = list(fluxer_users(self.store.db, self.guild))
            linked = {str(r["user_id"]) for r in rows}
            detached = set(self.store.detached_role_users(self.guild)) - linked
            rows.extend({"user_id": uid} for uid in sorted(detached))
            for row in rows:
                uid = str(row["user_id"])
                if target and target != uid:
                    continue
                try:
                    member = self.member(uid)
                    if (member.get("user") or {}).get("bot"):
                        continue
                    current = {str(x) for x in member.get("roles", [])}
                    if uid in detached:
                        if uid not in self.store.detached_role_users(self.guild):
                            continue
                        desired = None
                    else:
                        desired = mapping[row["level"]]
                        self.store.track_role_user(self.guild, uid, True)
                    if desired and desired not in current:
                        self.api("PUT", f"/guilds/{self.guild}/members/{uid}/roles/{desired}")
                        changed += 1
                    for role in sorted((current & set(mapping.values())) - ({desired} if desired else set())):
                        self.api("DELETE", f"/guilds/{self.guild}/members/{uid}/roles/{role}")
                        changed += 1
                    if uid in detached:
                        self.store.track_role_user(self.guild, uid, False)
                except Exception as exc:
                    if getattr(exc, "status_code", None) != 404:
                        errors += 1
                        log.exception("Sincronizzazione ruolo fallita per %s", uid)
            return f"Ruoli: {changed} modifiche, {errors} errori."
        finally:
            self._role_lock.release()

    def start(self):
        self.roster.start()
        self.war.start()
        self.training.start()
        if not self.role_cfg.get("enabled", False) or self._thread:
            return
        def worker():
            while not self._stop.is_set():
                try:
                    log.info(self.sync_roles())
                except Exception:
                    log.exception("Ciclo sincronizzazione ruoli fallito")
                self._stop.wait(max(30, int(self.role_cfg.get("interval_seconds", 300))))
        self._thread = threading.Thread(target=worker, daemon=True, name="drv-role-sync")
        self._thread.start()

    def stop(self):
        self.roster.stop()
        self.training.stop()
        self.war.stop()
        self._stop.set()

    def moderation(self, message, command, args):
        if not self.mod_cfg.get("enabled", False):
            return "Moderazione disabilitata: configura community.moderation."
        actor, channel = self.context(message)
        if (message.get("author") or {}).get("bot") or not self.is_staff(actor):
            raise ValueError("Comando di moderazione riservato allo staff umano.")
        if command == "warnings":
            if len(args) != 1:
                return f"Uso: `{self.commands.prefix}warnings <utente>`"
            rows = self.store.warnings(self.guild, user_id(args[0]))
            return "⚠️ **Richiami registrati**\n" + ("\n".join(f"#{r['id']} · {r['created_at']} · {safe_text(r['reason'])}" for r in rows) or "Nessun richiamo.")
        if command == "confirm":
            if len(args) != 1:
                return f"Uso: `{self.commands.prefix}confirm <codice>`"
            row = self.store.claim_action(self.guild, actor, channel, args[0])
            if not row:
                return "Codice scaduto, già usato o riferito a un altro utente/canale."
            return self.execute_action(row)
        target = None
        payload = {}
        message_id = str(message.get("id") or "")
        if not message_id.isdecimal():
            raise ValueError("ID messaggio necessario per registrare la richiesta una sola volta.")
        if command == "purge":
            if len(args) != 1 or not args[0].isdecimal() or not 1 <= int(args[0]) <= 100:
                return f"Uso: `{self.commands.prefix}purge <1-100>`"
            self.bot_permission(MANAGE_MESSAGES)
            if not str(message.get("id") or "").isdecimal():
                raise ValueError("ID messaggio necessario per delimitare la pulizia.")
            messages = self.api("GET", f"/channels/{channel}/messages?limit={int(args[0])}&before={message['id']}")
            payload["message_ids"] = [str(m["id"]) for m in messages if not m.get("pinned")]
            if not payload["message_ids"]:
                return "Nessun messaggio eliminabile; i messaggi fissati sono esclusi."
            reason = f"Pulizia di {len(payload['message_ids'])} messaggi selezionati"
        else:
            if len(args) < 2:
                return f"Uso: `{self.commands.prefix}{command} <utente> <motivo>`"
            target = user_id(args[0])
            reason = " ".join(args[1:])[:500]
            if command in {"kick", "ban"}:
                self.protect_target(actor, target, KICK if command == "kick" else BAN)
            elif command == "unban":
                self.bot_permission(BAN)
            elif command == "warn":
                # A warning is local; it does not require kick/ban API rights.
                self.member(target)
        token = secrets.token_hex(6)
        row = self.store.action(self.guild, actor, command, reason, target, channel,
                                message_id, payload, token)
        if not row:
            return "Questa richiesta è già registrata."
        if command == "warn":
            self.store.finish_action(row["id"], "done", "Richiamo registrato")
            self.notify_log(f"⚠️ Richiamo #{row['id']} · staff `{actor}` · utente `{target}` · {safe_text(reason)}")
            return f"⚠️ Richiamo #{row['id']} registrato per `{target}`. Non è un messaggio privato."
        return f"Conferma **{command}** · {safe_text(reason)}" + (f" · utente `{target}`" if target else "") + f"\nEntro 2 minuti, nello stesso canale: `{self.commands.prefix}confirm {token}`."

    def execute_action(self, row):
        count = 0
        try:
            kind, target = row["kind"], row["target_id"]
            if kind in {"kick", "ban"}:
                self.protect_target(row["actor_id"], target, KICK if kind == "kick" else BAN)
                method, path = ("DELETE", f"/guilds/{self.guild}/members/{target}") if kind == "kick" else ("PUT", f"/guilds/{self.guild}/bans/{target}")
                self.api(method, path, {} if kind == "ban" else None)
            elif kind == "unban":
                self.bot_permission(BAN)
                self.api("DELETE", f"/guilds/{self.guild}/bans/{target}")
            elif kind == "purge":
                self.bot_permission(MANAGE_MESSAGES)
                for mid in row["payload"]["message_ids"]:
                    # Re-check pin state immediately before deletion.
                    message = self.api("GET", f"/channels/{row['channel_id']}/messages/{mid}")
                    if not message.get("pinned"):
                        self.api("DELETE", f"/channels/{row['channel_id']}/messages/{mid}")
                        count += 1
            else:
                raise ValueError("Azione sconosciuta.")
            result = f"{count} messaggi eliminati" if kind == "purge" else "Azione completata"
            self.store.finish_action(row["id"], "done", result)
            self.notify_log(f"🛡️ #{row['id']} {kind} · staff `{row['actor_id']}` · utente `{target or '-'}` · {safe_text(row['reason'])} · {result}")
            return f"✅ #{row['id']}: {result}."
        except Exception as exc:
            # No automatic retry: the remote side may have applied a timed-out mutation.
            self.store.finish_action(row["id"], "error", f"{type(exc).__name__}; eliminati={count}; verificare esito remoto")
            log.exception("Azione moderazione %s fallita o con esito incerto", row["id"])
            return f"⚠️ Azione #{row['id']} fallita o con esito incerto; {count} messaggi eliminati confermati. Verifica i log prima di riprovare."

    def handle(self, message, command, args):
        try:
            if command in {"corso", "training", "qualifiche"}:
                return self.training.handle(message, command, args)
            if command == "war":
                return self.war.handle(message, args)
            if command in {"roster", "mission"}:
                return self.roster.handle(message, command, args)
            if command == "ticket":
                return self.ticket_command(message, args)
            if command == "rolesync":
                actor, _ = self.context(message)
                if not self.commands.is_admin(actor) or (message.get("author") or {}).get("bot"):
                    raise ValueError("Sincronizzazione manuale riservata agli admin umani.")
                if len(args) > 1:
                    return f"Uso: `{self.commands.prefix}rolesync [utente]`"
                return self.sync_roles(user_id(args[0]) if args else None)
            return self.moderation(message, command, args)
        except ValueError as exc:
            return f"⚠️ {exc}"
        except Exception:
            log.exception("Comando community %s fallito", command)
            return "⚠️ Operazione non completata. Verifica permessi, configurazione e log del bot prima di riprovare."


