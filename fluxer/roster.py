"""One editable card per Fluxer user. Never sorts or moves messages."""
import logging
import re
import threading
from urllib.parse import urlsplit

from fluxer.players import safe_text
from fluxer.roster_store import RosterStore

log = logging.getLogger('drv-roster')


def target_id(value):
    match = re.fullmatch(r'(?:<@!?(\d+)>|(\d+))', str(value))
    if not match:
        raise ValueError('Indica una menzione o un ID Fluxer numerico.')
    return match.group(1) or match.group(2)


def badge_url(value):
    if value == '-':
        return None
    url = urlsplit(value)
    if url.scheme != 'https' or not url.hostname or url.username or url.password or len(value) > 1500:
        raise ValueError('Usa un URL HTTPS diretto all’immagine dello sticker, oppure - per rimuoverla.')
    return value


def render_card(user, profile_text, awards, qualifications=()):
    counts = {game: sum(a['kind'] == 'mission' and a['game'] == game for a in awards)
              for game in ('arma3', 'reforger', 'community')}
    content = (f'# 📋 **Roster DRV · <@{user}>**\n\n' + profile_text.replace("@", "＠")
               + f"\n\n🎯 **Missioni completate: {sum(counts.values())}**"
               + f"\nArma 3: {counts['arma3']} · Reforger: {counts['reforger']}"
               + (f" · Community: {counts['community']}" if counts['community'] else ''))
    if qualifications:
        content += '\n\n🎖️ **Qualifiche**\n' + '\n'.join('• ' + safe_text(q) for q in qualifications)
    if len(content) > 3900:
        raise ValueError(f'Profilo {user} troppo lungo per una sola scheda; ridurre le identità collegate.')
    # Embed authors render an image beside its mission/event name.
    # Ten embeds per message; keep every completion in PostgreSQL.
    embeds = []
    for award in awards[-10:]:
        embed = {
            "title": award["title"][:180],
            "description": (
                "Missione completata"
                if award["kind"] == "mission"
                else "Evento"
            ) + " · " + award["game"],
            "color": 12756275,
        }

        if award.get("sticker_url"):
            embed["image"] = {"url": award["sticker_url"]}

        embeds.append(embed)

    if not awards:
        content += '\n\n🎖️ Nessuna missione/evento registrato.'
    elif len(awards) > 10:
        content += f'\n\n🎖️ Mostrati gli ultimi 10 distintivi su {len(awards)}; registro completo: `.mission history {user}`.'

    divider = "## ---------- 🍺 DRV 🍺 ----------\n"

    content = divider + "\n\n" + content
    
    if len(content) > 4000:
        raise ValueError('Scheda roster troppo lunga: riduci le etichette delle qualifiche o il profilo.')
    return {'content': content, 'embeds': embeds, 'allowed_mentions': {'parse': []}}


class RosterService:
    def __init__(self, community, database):
        self.community = community
        self.cfg = community.cfg.get('roster') or {}
        self.guild = community.guild
        self.channel = str(self.cfg.get('channel_id') or '')
        self.commands = community.commands
        self.store = RosterStore(database) if self.cfg.get('enabled', False) else None
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self.store is None or self._thread:
            return
        def worker():
            while not self._stop.is_set():
                try:
                    log.info(self.sync())
                except Exception:
                    log.exception('Sincronizzazione roster fallita')
                self._stop.wait(max(60, int(self.cfg.get('interval_seconds', 43200))))
        self._thread = threading.Thread(target=worker, daemon=True, name='drv-roster-sync')
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=20)

    def validate_channel(self):
        if not self.guild or not self.channel.isdecimal():
            raise ValueError('Configura community.roster.channel_id e FLUXER_BOT_GUILD_ID.')
        channel = self.community.api('GET', f'/channels/{self.channel}')
        if str(channel.get('guild_id')) != self.guild or channel.get('type') != 0:
            raise ValueError('Il roster deve essere un canale testuale della community configurata.')

    def sync(self, target=None):
        self.validate_channel()
        with self.store.lock(self.guild) as acquired:
            if not acquired:
                return 'Sincronizzazione roster già in corso.'
            users = set(self.store.users())
            if target and target not in users:
                raise ValueError('Utente non bindato.')
            cards = {r['user_id']: r for r in self.store.cards(self.guild, self.channel)}
            updated = failed = pending = 0
            for user in sorted(users if target is None else {target}):
                if self._stop.is_set():
                    break
                card = cards.get(user)
                if card and card['status'] != 'active':
                    pending += 1
                    continue
                try:
                    try:
                        member = self.community.member(user)
                    except Exception as exc:
                        if getattr(exc, 'status_code', None) == 404:
                            continue  # Not a current guild member; retain history.
                        raise
                    if (member.get('user') or {}).get('bot'):
                        continue
                    profile = self.commands.profile_text(user)
                    rank = self.commands.links.unified_rank_for_user(user)
                    if rank:
                        profile += f"\n🏆 Posizione DRV: #{int(rank['rank'])}"
                    qualifications = self.community.training.current_qualifications(member)
                    payload = render_card(user, profile, self.store.awards(self.guild, user), qualifications)
                    if card:
                        path = f"/channels/{self.channel}/messages/{card['message_id']}"
                        try:
                            self.community.api('PATCH', path, payload)
                        except Exception as exc:
                            if getattr(exc, 'status_code', None) != 404:
                                raise
                            # Confirm the channel still exists before discarding its message ID.
                            self.validate_channel()
                            self.store.forget(self.guild, self.channel, user)
                            card = None
                    if not card:
                        self.store.reserve(self.guild, self.channel, user)
                        result = self.community.api('POST', f'/channels/{self.channel}/messages', payload)
                        self.store.save_message(self.guild, self.channel, user, str(result['id']))
                    updated += 1
                except Exception:
                    failed += 1
                    log.exception('Scheda roster %s non aggiornata', user)
            # Only a successful complete DB enumeration can identify removed bindings.
            if target is None:
                for user in set(cards) - users:
                    card = cards[user]
                    if card['status'] != 'active':
                        pending += 1
                        continue
                    try:
                        self.community.api('DELETE', f"/channels/{self.channel}/messages/{card['message_id']}")
                    except Exception as exc:
                        if getattr(exc, 'status_code', None) != 404:
                            failed += 1
                            log.exception('Rimozione scheda non bindata %s fallita', user)
                            continue
                    self.store.forget(self.guild, self.channel, user)
            return f'Roster: {updated} schede aggiornate, {failed} errori, {pending} invii da verificare (.roster pending).'

    def handle(self, message, command, args):
        actor, _ = self.community.context(message)
        if (message.get('author') or {}).get('bot') or not self.community.is_staff(actor):
            raise ValueError('Roster e registro missioni sono riservati allo staff umano.')
        if self.store is None:
            raise ValueError('Abilita community.roster nella configurazione.')
        if command == 'roster':
            if args and args[0] in ('bind', 'unbind'):
                if len(args) < 3 or args[2].lower() not in ('arma3', 'reforger'):
                    return 'Uso: .roster bind @utente <arma3|reforger> <nome> | .roster unbind @utente <arma3|reforger>'
                user = target_id(args[1])
                if args[0] == 'bind':
                    if len(args) < 4:
                        raise ValueError('Indica il nome del giocatore.')
                    member = self.community.member(user)
                    if (member.get('user') or {}).get('bot'):
                        raise ValueError('Non puoi registrare un bot nel roster.')
                    player = self.commands.links.find_player(args[2], ' '.join(args[3:]))
                    if not player:
                        raise ValueError('Giocatore non trovato nel database.')
                    ok, error = self.commands.links.link(user,args[2],player)
                    if not ok:
                        raise ValueError(error or 'Collegamento non riuscito.')
                else:
                    if len(args) != 3:
                        raise ValueError('Uso: .roster unbind @utente <arma3|reforger>')
                    self.commands.links.unlink(user,args[2])
                self.community.notify_log(f'Roster: {args[0]} {user} {args[2]}, staff {actor}.')
                return 'Collegamento aggiornato. Usa .roster sync oppure attendi il prossimo ciclo.'
            if args == ['sync']:
                return self.sync()
            if len(args) == 2 and args[0] == 'refresh':
                return self.sync(target_id(args[1]))
            if args == ['pending']:
                rows = [r['user_id'] for r in self.store.cards(self.guild,self.channel) if r['status'] != 'active']
                return 'Invii da verificare: ' + (', '.join(rows) or 'nessuno')
            if len(args) == 3 and args[0] == 'recover':
                user = target_id(args[1])
                with self.store.lock(self.guild) as acquired:
                    if not acquired:
                        raise ValueError('Sincronizzazione in corso; riprova dopo.')
                    cards = {r['user_id']: r for r in self.store.cards(self.guild,self.channel)}
                    if user not in cards or cards[user]['status'] == 'active':
                        raise ValueError('Nessun invio incerto per questo utente.')
                    if args[2] == 'absent':
                        self.store.forget(self.guild,self.channel,user)
                    else:
                        msg_id = target_id(args[2])
                        msg = self.community.api('GET', f'/channels/{self.channel}/messages/{msg_id}')
                        author = str((msg.get('author') or {}).get('id') or msg.get('author_id') or '')
                        if author != self.community.client.bot_user_id or not str(msg.get('content','')).startswith(f'📋 **Roster DRV · <@{user}>**'):
                            raise ValueError('Il messaggio non è una scheda di questo utente pubblicata dal bot.')
                        self.store.save_message(self.guild,self.channel,user,msg_id)
                self.community.notify_log(f'Roster: recupero invio {user} effettuato da {actor}: {args[2]}.')
                return 'Recupero registrato. Esegui .roster sync.'
            return 'Uso: .roster sync | refresh @utente | pending | recover @utente <id_messaggio|absent>'
        if not args:
            return self.usage()
        sub = args[0].lower()
        if sub in ('list', 'history'):
            if sub == 'history' and len(args) not in (2,3):
                return 'Uso: .mission history @utente [pagina]'
            if sub == 'list' and len(args) > 2:
                return 'Uso: .mission list [pagina]'
            rows = self.store.events(self.guild) if sub == 'list' else self.store.awards(self.guild,target_id(args[1]))
            page_arg = args[1:] if sub == 'list' else args[2:]
            page = int(page_arg[0]) if page_arg else 1
            pages = max(1, (len(rows)+9)//10)
            if not 1 <= page <= pages:
                raise ValueError(f'Pagina consentita: 1–{pages}.')
            return f'Registro {page}/{pages}\n' + ('\n'.join(f"`{r['code']}` · {safe_text(r['title'])} · {r['kind']} · {r['game']}" for r in rows[(page-1)*10:page*10]) or 'Nessuna registrazione.')
        if len(args) < 3:
            return self.usage()
        code = args[1].lower()
        if not re.fullmatch(r'[a-z0-9_-]{1,48}', code):
            raise ValueError('Codice: massimo 48 caratteri, lettere, cifre, trattino o underscore.')
        if sub == 'create' and len(args) >= 5:
            values = (code,args[2],args[3],' '.join(args[4:]))
        elif sub in ('complete','revoke'):
            targets = list(dict.fromkeys(target_id(a) for a in args[2:]))
            if sub == 'complete' and not set(targets).issubset(set(self.store.users())):
                raise ValueError('Tutti i destinatari devono essere bindati; nessuna assegnazione effettuata.')
            values = (code,*targets)
        elif sub == 'sticker' and len(args) == 3:
            values = (code,badge_url(args[2]))
        elif sub == 'title':
            values = (code,' '.join(args[2:]))
        else:
            return self.usage()
        if sub == 'create':
            if values[1] not in ('mission','event') or values[2] not in ('arma3','reforger','community'):
                raise ValueError('Tipo: mission/event. Gioco: arma3/reforger/community.')
        if sub in ('create','title') and len(values[-1]) > 180:
            raise ValueError('Titolo massimo: 180 caratteri.')
        self.store.record(self.guild,actor,sub,values)
        self.community.notify_log(f'Registro roster: {sub} {code}, staff {actor}.')
        return '✅ Registrazione salvata. Schede aggiornate al prossimo ciclo di 12 ore; usa .roster sync per anticiparlo.'

    @staticmethod
    def usage():
        return ('Uso staff:\n.mission create <codice> <mission|event> <arma3|reforger|community> <titolo>\n'
                '.mission sticker <codice> <URL_HTTPS|->\n.mission title <codice> <titolo>\n'
                '.mission complete <codice> @utente ...\n.mission revoke <codice> @utente ...\n'
                '.mission list [pagina]\n.mission history @utente [pagina]')

