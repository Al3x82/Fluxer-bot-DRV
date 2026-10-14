"""War Room: transactional mission planning and one persistent Fluxer board."""
import copy
import json
import logging
import os
import re
import shlex
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

log = logging.getLogger('drv-war')
CLOSED = {'conclusa', 'annullata'}
PUBLIC = {'partecipa', 'riserva', 'lascia'}


def clean(value):
    return re.sub(r'([\\`*_~|<>])', r'\\\1', str(value).replace('@', '＠'))


def target(value):
    match = re.fullmatch(r'(?:<@!?(\d+)>|(\d+))', value)
    if not match:
        raise ValueError('Indica una menzione o un ID utente.')
    return match.group(1) or match.group(2)


def render(m):
    lines = [f"## 🎯 {clean(m['title'])}", f"**{m['status']}** · {clean(m.get('game', 'Da definire'))}",
             f"📅 {clean(m.get('date', 'Da definire'))} · Europe/Rome",
             f"**Briefing:** {clean(m.get('briefing', 'Da compilare'))}", '**Obiettivi**']
    for i, obj in enumerate(m['objectives'], 1):
        lines.append(f"{i}. [{obj['status']}] {clean(obj['text'])}")
    for squad, data in m['squads'].items():
        lines.append(f'\n**{clean(squad)}** ({data["capacity"]} posti)')
        for role, uid in data['slots'].items():
            lines.append(f"• {clean(role)} — " + (f'<@{uid}>' if uid else 'disponibile'))
    lines.append('\n**Riserve:** ' + (', '.join(f'<@{u}>' for u in m['reserves']) or 'nessuna'))
    if m.get('notice'):
        lines.append('\n' + clean(m['notice']))
    if m.get('outcome'):
        lines.append('**Esito:** ' + clean(m['outcome']))
    return '\n'.join(lines)


def remove_user(m, uid):
    for data in m['squads'].values():
        for role, assigned in data['slots'].items():
            if assigned == uid:
                data['slots'][role] = None
    if uid in m['reserves']:
        m['reserves'].remove(uid)


def apply(current, args, actor, staff):
    """Pure transition: invalid operations never change the original state."""
    m = copy.deepcopy(current)
    if not args:
        raise ValueError('Usa .war aiuto.')
    action, *a = args
    action = action.casefold()
    if action not in PUBLIC and not staff:
        raise ValueError('Operazione riservata agli organizzatori.')
    if action == 'crea':
        if m and m['status'] not in CLOSED:
            raise ValueError('Esiste già una missione attiva.')
        if not a:
            raise ValueError('Uso: .war crea "Titolo"')
        m = dict(title=' '.join(a), status='preparazione', squads={}, objectives=[], reserves=[])
    else:
        if not m or m['status'] in CLOSED:
            raise ValueError('Nessuna missione attiva.')
        if action in PUBLIC and m['status'] != 'iscrizioni aperte':
            raise ValueError('Le modifiche dei giocatori sono chiuse.')
        if action in {'titolo', 'briefing', 'gioco', 'data'} and a:
            key = {'titolo': 'title', 'briefing': 'briefing', 'gioco': 'game', 'data': 'date'}[action]
            value = ' '.join(a)
            if action == 'gioco' and value not in {'arma3', 'reforger'}:
                raise ValueError('Gioco: arma3 oppure reforger.')
            if action == 'data':
                dt = datetime.strptime(value, '%Y-%m-%d %H:%M').replace(tzinfo=ZoneInfo('Europe/Rome'))
                value = dt.strftime('%Y-%m-%d %H:%M')
            m[key] = value
        elif action == 'squadra' and len(a) == 3 and a[0] == 'crea':
            name, capacity = a[1], int(a[2])
            if name in m['squads'] or not 1 <= capacity <= 32:
                raise ValueError('Squadra già presente oppure capienza fuori intervallo 1–32.')
            m['squads'][name] = dict(capacity=capacity, slots={})
        elif action == 'ruolo' and len(a) == 3 and a[0] == 'aggiungi':
            data = m['squads'].get(a[1])
            if data is None or a[2] in data['slots'] or len(data['slots']) >= data['capacity']:
                raise ValueError('Squadra assente, ruolo duplicato o capienza raggiunta.')
            data['slots'][a[2]] = None
        elif action == 'obiettivo' and len(a) >= 2:
            if a[0] == 'aggiungi':
                m['objectives'].append(dict(text=' '.join(a[1:]), status='da fare'))
            else:
                i = int(a[0]) - 1
                status = ' '.join(a[1:])
                if not 0 <= i < len(m['objectives']) or status not in {'da fare', 'in corso', 'completato', 'fallito'}:
                    raise ValueError('Numero o stato obiettivo non valido.')
                m['objectives'][i]['status'] = status
        elif action in {'partecipa', 'assegna'}:
            if len(a) != (3 if action == 'assegna' else 2):
                raise ValueError('Uso: .war partecipa Squadra Ruolo / .war assegna @utente Squadra Ruolo')
            uid = target(a.pop(0)) if action == 'assegna' else actor
            squad, role = a
            data = m['squads'].get(squad)
            if data is None or role not in data['slots']:
                raise ValueError('Squadra o ruolo inesistente; usa .war mostra.')
            if data['slots'][role] not in {None, uid}:
                raise ValueError('Posto occupato: sposta o rimuovi prima il giocatore presente.')
            remove_user(m, uid)
            data['slots'][role] = uid
            if action == 'assegna':
                m['notice'] = f'Ultima assegnazione staff: utente {uid} → {squad}, {role}.'
        elif action == 'riserva' and not a:
            remove_user(m, actor)
            m['reserves'].append(actor)
        elif action == 'lascia' and not a:
            remove_user(m, actor)
        elif action == 'rimuovi' and len(a) == 1:
            remove_user(m, target(a[0]))
        elif action in {'apri', 'sblocca', 'blocca', 'avvia', 'termina', 'annulla'}:
            transitions = {'apri': ({'preparazione', 'bloccata'}, 'iscrizioni aperte'),
                           'sblocca': ({'bloccata'}, 'iscrizioni aperte'),
                           'blocca': ({'iscrizioni aperte'}, 'bloccata'),
                           'avvia': ({'bloccata'}, 'in corso'),
                           'termina': ({'in corso'}, 'conclusa'),
                           'annulla': ({'preparazione', 'iscrizioni aperte', 'bloccata', 'in corso'}, 'annullata')}
            allowed, dest = transitions[action]
            if m['status'] not in allowed or (a and action not in {'termina', 'annulla'}):
                raise ValueError('Transizione non consentita per lo stato attuale.')
            m['status'] = dest
            if a:
                m['outcome'] = ' '.join(a)
        else:
            raise ValueError('Sintassi non valida: usa .war aiuto.')
    if len(render(m)) > 3800:
        raise ValueError('La scheda supera 3800 caratteri: riduci testi o posti. Modifica non salvata.')
    return m


HELP = '''**War Room — modalità mista**
`.war mostra` / `.war storico` / `.war mostra ID`
`.war partecipa Alpha Medico` / `.war riserva` / `.war lascia`
**Organizzatori**
`.war crea "Titolo"`
`.war titolo <testo>` / `.war briefing <testo>`
`.war gioco arma3|reforger` / `.war data 2026-10-17 21:30`
`.war squadra crea Alpha 4`
`.war ruolo aggiungi Alpha "Fuciliere 1"`
`.war obiettivo aggiungi <testo>`
`.war obiettivo 1 completato` (anche: "da fare", "in corso", fallito)
`.war assegna @utente Alpha Medico` / `.war rimuovi @utente`
`.war apri` / `.war blocca` / `.war sblocca` / `.war avvia`
`.war termina <esito>` / `.war annulla <motivo>`
`.war collega ID_MESSAGGIO` — recupera una pubblicazione dall'esito incerto.
Nomi con spazi tra virgolette; ruoli ripetuti: "Fuciliere 1", "Fuciliere 2".'''

SCHEMA = '''
CREATE TABLE IF NOT EXISTS drv_war_missions (
 id BIGSERIAL PRIMARY KEY, guild TEXT NOT NULL, channel TEXT NOT NULL,
 data JSONB NOT NULL, closed BOOLEAN NOT NULL DEFAULT FALSE,
 message_id TEXT, publishing BOOLEAN NOT NULL DEFAULT FALSE,
 dirty BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMPTZ DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS drv_war_active ON drv_war_missions(guild) WHERE NOT closed;
CREATE TABLE IF NOT EXISTS drv_war_audit (
 message_id TEXT PRIMARY KEY, mission_id BIGINT NOT NULL REFERENCES drv_war_missions(id),
 actor TEXT NOT NULL, command TEXT NOT NULL, created_at TIMESTAMPTZ DEFAULT now()
);
'''


class WarRoom:
    def __init__(self, community, db):
        self.c, self.db = community, db
        self.channel = os.getenv('WAR_ROOM_CHANNEL_ID', '').strip()
        self.stop_event = threading.Event()
        self.thread = None
        if self.channel:
            if not self.channel.isdecimal():
                raise ValueError('WAR_ROOM_CHANNEL_ID deve essere numerico.')
            with db.connection() as conn:
                conn.execute(SCHEMA)

    def start(self):
        if not self.channel or self.thread:
            return
        def worker():
            while not self.stop_event.is_set():
                try:
                    self.sync()
                except Exception:
                    log.exception('Sincronizzazione War Room fallita')
                self.stop_event.wait(30)
        self.thread = threading.Thread(target=worker, daemon=True, name='drv-war')
        self.thread.start()

    def stop(self):
        self.stop_event.set()

    def handle(self, message, args):
        if not self.channel:
            return 'War Room disabilitata: configura WAR_ROOM_CHANNEL_ID.'
        actor, channel = self.c.context(message)
        if (message.get('author') or {}).get('bot'):
            raise ValueError('War Room riservata agli utenti umani.')
        if channel != self.channel:
            raise ValueError('Usa i comandi nel canale War Room configurato.')
        raw = str(message.get('content') or '').split(maxsplit=1)
        args = shlex.split(raw[1]) if len(raw) > 1 else []
        action = args[0].casefold() if args else 'aiuto'
        if action == 'aiuto':
            return HELP.replace('.war', self.c.commands.prefix + 'war')
        staff = self.c.is_staff(actor) if action not in PUBLIC | {'mostra', 'storico'} else False
        with self.db.connection() as conn:
            conn.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ('drv-war:' + self.c.guild,))
            if action == 'storico':
                rows = conn.execute('SELECT id,data FROM drv_war_missions WHERE guild=%s ORDER BY id DESC LIMIT 15', (self.c.guild,)).fetchall()
                return '\n'.join(f"#{r['id']} — {clean(r['data']['title'])[:100]} ({r['data']['status']})" for r in rows) or 'Nessuna operazione.'
            row = conn.execute('SELECT * FROM drv_war_missions WHERE guild=%s ORDER BY id DESC LIMIT 1', (self.c.guild,)).fetchone()
            if action == 'mostra':
                if len(args) == 2:
                    row = conn.execute('SELECT * FROM drv_war_missions WHERE guild=%s AND id=%s', (self.c.guild, int(args[1]))).fetchone()
                return render(row['data']) if row else 'Nessuna operazione.'
            mid = str(message.get('id') or '')
            if not mid:
                raise ValueError('ID messaggio mancante.')
            if conn.execute('SELECT 1 FROM drv_war_audit WHERE message_id=%s', (mid,)).fetchone():
                return 'Comando già registrato.'
            if action == 'collega':
                if not staff or not row or len(args) != 2 or not args[1].isdecimal():
                    raise ValueError('Uso staff: .war collega ID_MESSAGGIO')
                remote = self.c.api('GET', f"/channels/{row['channel']}/messages/{args[1]}")
                marker = f"Operazione #{row['id']}"
                if str((remote.get('author') or {}).get('id')) != self.c.client.bot_user_id or marker not in remote.get('content', ''):
                    raise ValueError('Il messaggio non appartiene a questa operazione e al bot.')
                conn.execute('UPDATE drv_war_missions SET message_id=%s,publishing=FALSE,dirty=TRUE WHERE id=%s', (args[1], row['id']))
            else:
                if action == 'assegna' and staff and len(args) >= 2:
                    member = self.c.member(target(args[1]))
                    if (member.get('user') or {}).get('bot'):
                        raise ValueError('Non puoi assegnare un bot.')
                data = apply(row['data'] if row else None, args, actor, staff)
                if action == 'crea':
                    row = conn.execute('INSERT INTO drv_war_missions(guild,channel,data) VALUES (%s,%s,%s::jsonb) RETURNING *',
                                       (self.c.guild, self.channel, json.dumps(data))).fetchone()
                else:
                    conn.execute('UPDATE drv_war_missions SET data=%s::jsonb,closed=%s,dirty=TRUE WHERE id=%s',
                                 (json.dumps(data), data['status'] in CLOSED, row['id']))
            conn.execute('INSERT INTO drv_war_audit(message_id,mission_id,actor,command) VALUES (%s,%s,%s,%s)',
                         (mid, row['id'], actor, json.dumps(args)))
        try:
            self.sync()
        except Exception:
            log.exception('Dati War Room salvati, pubblicazione fallita')
            return '✅ Dati salvati. ⚠️ Riepilogo non aggiornato: verifica i log; .war mostra visualizza i dati correnti.'
        return '✅ War Room aggiornata.'

    def sync(self):
        if not self.channel:
            return
        with self.db.connection() as conn:
            conn.execute('SELECT pg_advisory_lock(hashtext(%s))', ('drv-war:' + self.c.guild,))
            try:
                rows = conn.execute('SELECT * FROM drv_war_missions WHERE guild=%s AND dirty ORDER BY id', (self.c.guild,)).fetchall()
                for row in rows:
                    body = {'content': render(row['data']) + f"\nOperazione #{row['id']}", 'allowed_mentions': {'parse': []}}
                    path = f"/channels/{row['channel']}/messages"
                    if row['message_id']:
                        try:
                            self.c.api('PATCH', path + '/' + row['message_id'], body)
                        except Exception as exc:
                            if getattr(exc, 'status_code', None) != 404:
                                raise
                            conn.execute('UPDATE drv_war_missions SET message_id=NULL,publishing=FALSE WHERE id=%s', (row['id'],))
                            conn.commit()
                            continue
                    else:
                        if row['publishing']:
                            raise RuntimeError(f"Operazione #{row['id']}: invio incerto, recuperare con .war collega ID_MESSAGGIO")
                        conn.execute('UPDATE drv_war_missions SET publishing=TRUE WHERE id=%s', (row['id'],))
                        conn.commit()
                        try:
                            sent = self.c.api('POST', path, body)
                        except Exception as exc:
                            if 400 <= getattr(exc, 'status_code', 0) < 500:
                                conn.execute('UPDATE drv_war_missions SET publishing=FALSE WHERE id=%s', (row['id'],))
                                conn.commit()
                            raise
                        conn.execute('UPDATE drv_war_missions SET message_id=%s,publishing=FALSE WHERE id=%s', (str(sent['id']), row['id']))
                    conn.execute('UPDATE drv_war_missions SET dirty=FALSE WHERE id=%s', (row['id'],))
                    conn.commit()
            finally:
                conn.rollback()
                conn.execute('SELECT pg_advisory_unlock(hashtext(%s))', ('drv-war:' + self.c.guild,))
