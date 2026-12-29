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
PUBLIC = {'entra', 'partecipa', 'riserva', 'lascia'}


def clean(value):
    return re.sub(r'([\\`*_~|<>])', r'\\\1', str(value).replace('@', '＠'))


def target(value):
    match = re.fullmatch(r'(?:<@!?(\d+)>|(\d+))', value)
    if not match:
        raise ValueError('Indica una menzione o un ID utente.')
    return match.group(1) or match.group(2)


def ordered_names(items, order=None):
    """Keep explicit JSON array order; append legacy/unlisted dictionary keys."""
    names = []
    for name in list(order or []) + list(items):
        if name in items and name not in names:
            names.append(name)
    return names


def render(m):
    if m.get('kind') == 'training':
        from fluxer.training import render_training
        return render_training(m)
    lines = [f"## 🎯 {clean(m['title'])}", f"**{m['status']}** · {clean(m.get('game', 'Da definire'))}",
             f"📅 {clean(m.get('date', 'Da definire'))} · Europe/Rome",
             f"**Briefing:** {clean(m.get('briefing', 'Da compilare'))}", '**Obiettivi**']
    for i, obj in enumerate(m['objectives'], 1):
        lines.append(f"{i}. [{obj['status']}] {clean(obj['text'])}")
    for squad in ordered_names(m['squads'], m.get('squad_order')):
        data = m['squads'][squad]
        lines.append(f'\n**{clean(squad)}** ({data["capacity"]} posti)')
        for role in ordered_names(data['slots'], data.get('slot_order')):
            uid = data['slots'][role]
            requirement = data.get('requirements', {}).get(role)
            mode = data.get('requirement_modes', {}).get(role, 'obbligatoria')
            suffix = f' · Qualifica {mode}: {clean(requirement)}' if requirement else ''
            if data.get('waivers', {}).get(role, {}).get('uid') == uid and uid:
                suffix += ' · deroga staff'
            lines.append(f"• {clean(role)} — " + (f'<@{uid}>' if uid else 'disponibile') + suffix)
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
                data.get('waivers', {}).pop(role, None)
    if uid in m['reserves']:
        m['reserves'].remove(uid)


def qualification_catalog(config):
    raw = (config.get('war_room') or {}).get('qualification_role_ids') or {}
    if not isinstance(raw, dict):
        raise ValueError('qualification_role_ids deve essere una mappa nome: ID ruolo.')
    result = {}
    for name, role_id in raw.items():
        name, role_id = str(name).strip(), str(role_id).strip()
        if not name or name.casefold() == 'nessuno' or not role_id.isdecimal() or int(role_id) <= 0:
            raise ValueError('Nome qualifica o ID ruolo non valido nella configurazione.')
        if name.casefold() in {n.casefold() for n in result} or role_id in result.values():
            raise ValueError('Qualifiche duplicate per nome o ID nella configurazione.')
        result[name] = role_id
    return result


class MissingQualification(ValueError):
    pass


def require_qualification(name, uid, qualifications, member_lookup):
    role_id = qualifications.get(name)
    if not role_id:
        raise ValueError(f'Qualifica {clean(name)} non configurata: contatta lo staff.')
    if member_lookup is None:
        raise ValueError('Impossibile verificare la qualifica: iscrizione non salvata.')
    try:
        member = member_lookup(uid)
        roles = member['roles']
        if not isinstance(roles, list):
            raise ValueError('Risposta ruoli non valida')
    except Exception as exc:
        raise ValueError('Impossibile verificare la qualifica su Fluxer. Riprova più tardi; modifica non salvata.') from exc
    if (member.get('user') or {}).get('bot'):
        raise ValueError('Non puoi assegnare un bot.')
    if role_id not in {str(role) for role in roles}:
        raise MissingQualification(f'Utente {uid}: manca la qualifica {clean(name)} richiesta per questo posto. Contatta lo staff per l’addestramento.')


def apply(current, args, actor, staff, qualifications=None, member_lookup=None, default_mode='obbligatoria', recipient=target):
    """Pure transition: invalid operations never change the original state."""
    qualifications = qualifications or {}
    if current and current.get('kind') == 'training':
        raise ValueError('Questa è una sessione: usa .training ID comando.')
    m = copy.deepcopy(current)
    if m and m.get('notice', '').startswith('⚠️'):
        m.pop('notice')
    if not args:
        raise ValueError('Usa .war aiuto.')
    action, *a = args
    action = action.casefold()
    if action not in PUBLIC and not staff:
        raise ValueError('Operazione riservata agli organizzatori.')
    if action == 'crea':
        if not a:
            raise ValueError('Uso: .war crea "Titolo"')
        m = dict(title=' '.join(a), status='preparazione', squads={}, squad_order=[], objectives=[], reserves=[])
    else:
        if not m or m['status'] in CLOSED:
            raise ValueError('Nessuna missione attiva.')
        # JSONB objects do not preserve insertion order. Persist arrays instead.
        m['squad_order'] = ordered_names(m['squads'], m.get('squad_order'))
        for data in m['squads'].values():
            data['slot_order'] = ordered_names(data['slots'], data.get('slot_order'))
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
            m['squads'][name] = dict(capacity=capacity, slots={}, slot_order=[])
            m['squad_order'].append(name)
        elif action == 'ruolo' and a and a[0] == 'aggiungi':
            if len(a) < 3:
                raise ValueError('Uso: .war ID ruolo aggiungi Squadra Ruolo 1; Ruolo 2')
            data = m['squads'].get(a[1])
            roles = [name.strip() for name in ' '.join(a[2:]).split(';')]
            if data is None:
                raise ValueError('Squadra inesistente; usa .war mostra.')
            if any(not name for name in roles):
                raise ValueError('Nome ruolo vuoto: inserisci un nome tra ogni separatore ;. Nessun ruolo aggiunto.')
            if len(set(roles)) != len(roles) or any(name in data['slots'] for name in roles):
                raise ValueError('Ruolo duplicato nella lista o già presente nella squadra. Nessun ruolo aggiunto.')
            if len(data['slots']) + len(roles) > data['capacity']:
                raise ValueError('Capienza della squadra superata. Nessun ruolo aggiunto.')
            for role in roles:
                data['slots'][role] = None
                data['slot_order'].append(role)
        elif action == 'ruolo' and a and a[0] == 'rimuovi':
            if len(a) != 3:
                raise ValueError('Uso: .war ID ruolo rimuovi Squadra Ruolo')
            squad, role = a[1:]
            data = m['squads'].get(squad)
            if data is None or role not in data['slots']:
                raise ValueError('Squadra o ruolo inesistente; usa .war mostra.')
            if data['slots'][role] is not None:
                raise ValueError('Posto occupato: sposta il giocatore oppure usa .war ID rimuovi @utente prima di eliminare il ruolo.')
            del data['slots'][role]
            data['slot_order'].remove(role)
            for key in ('requirements', 'requirement_modes', 'waivers'):
                data.get(key, {}).pop(role, None)
        elif action == 'ruolo' and len(a) in {4, 5} and a[0] == 'requisito':
            squad, role, requested = a[1:4]
            mode = a[4] if len(a) == 5 else default_mode
            if mode not in {'consigliata', 'obbligatoria'}:
                raise ValueError('Modalità: consigliata oppure obbligatoria.')
            data = m['squads'].get(squad)
            if data is None or role not in data['slots']:
                raise ValueError('Squadra o ruolo inesistente; usa .war mostra.')
            requirements = data.setdefault('requirements', {})
            if requested.casefold() == 'nessuno':
                requirements.pop(role, None)
                data.get('requirement_modes', {}).pop(role, None)
            else:
                name = next((n for n in qualifications if n.casefold() == requested.casefold()), None)
                if name is None:
                    raise ValueError('Qualifica sconosciuta: usa .war qualifiche.')
                if data['slots'][role]:
                    try:
                        require_qualification(name, data['slots'][role], qualifications, member_lookup)
                    except MissingQualification:
                        if mode == 'obbligatoria':
                            raise
                        m['notice'] = f'⚠️ Qualifica consigliata {name} mancante per utente {data["slots"][role]}.'
                requirements[role] = name
                data.setdefault('requirement_modes', {})[role] = mode
            data.get('waivers', {}).pop(role, None)
        elif action == 'obiettivo' and len(a) >= 2:
            if a[0] == 'aggiungi':
                m['objectives'].append(dict(text=' '.join(a[1:]), status='da fare'))
            else:
                i = int(a[0]) - 1
                status = ' '.join(a[1:])
                if not 0 <= i < len(m['objectives']) or status not in {'da fare', 'in corso', 'completato', 'fallito'}:
                    raise ValueError('Numero o stato obiettivo non valido.')
                m['objectives'][i]['status'] = status
        elif action in {'partecipa', 'assegna', 'deroga'}:
            if (action == 'deroga' and len(a) < 4) or (action != 'deroga' and len(a) != (3 if action == 'assegna' else 2)):
                raise ValueError('Uso: .war partecipa Squadra Ruolo / .war assegna @utente Squadra Ruolo')
            uid = recipient(a.pop(0)) if action in {'assegna', 'deroga'} else actor
            squad, role = a[:2]
            reason = ' '.join(a[2:]).strip() if action == 'deroga' else ''
            if action == 'deroga' and (not reason or len(reason) > 200):
                raise ValueError('La deroga richiede una motivazione di massimo 200 caratteri.')
            data = m['squads'].get(squad)
            if data is None or role not in data['slots']:
                raise ValueError('Squadra o ruolo inesistente; usa .war mostra.')
            if data['slots'][role] not in {None, uid}:
                raise ValueError('Posto occupato: sposta o rimuovi prima il giocatore presente.')
            requirement = data.get('requirements', {}).get(role)
            warning = ''
            if requirement and action != 'deroga':
                try:
                    require_qualification(requirement, uid, qualifications, member_lookup)
                except MissingQualification:
                    if data.get('requirement_modes', {}).get(role, 'obbligatoria') == 'obbligatoria':
                        raise
                    warning = f'⚠️ Iscrizione accettata: manca la qualifica consigliata {requirement} per utente {uid}.'
            remove_user(m, uid)
            data['slots'][role] = uid
            if action == 'deroga':
                data.setdefault('waivers', {})[role] = dict(uid=uid, actor=actor, reason=reason)
                m['notice'] = f'Deroga staff {actor} per utente {uid}: {reason}'
            elif warning:
                m['notice'] = warning
            elif action == 'assegna':
                m['notice'] = f'Ultima assegnazione staff: utente {uid} → {squad}, {role}.'
        elif action == 'riserva' and not a:
            remove_user(m, actor)
            m['reserves'].append(actor)
        elif action == 'lascia' and not a:
            remove_user(m, actor)
        elif action == 'rimuovi' and len(a) == 1:
            remove_user(m, recipient(a[0]))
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


HELP = '''**War Room — più operazioni, modalità mista**
`.war crea "Titolo"` — crea una nuova operazione e restituisce il suo ID.
`.war lista [pagina]` — operazioni attive; `.war storico [pagina]` — tutte.
`.war ID mostra` (anche `.war mostra ID`)
`.war ID entra N` — posto numerato. Destinatari staff: @utente oppure DRV-000001.
`.war ID partecipa Alpha Medico` / `.war ID riserva` / `.war ID lascia`
**Organizzatori**
`.war ID titolo <testo>` / `.war ID briefing <testo>`
`.war ID gioco arma3|reforger` / `.war ID data 2026-10-17 21:30`
`.war ID squadra crea Alpha 4`
`.war ID ruolo aggiungi Alpha "Fuciliere 1"`
`.war ID ruolo aggiungi Alpha Caposquadra; Medico; Fuciliere 1; Fuciliere 2` — inserimento multiplo, in ordine.
`.war ID ruolo rimuovi Alpha "Fuciliere 1"` — elimina un posto libero e il suo requisito.
`.war qualifiche` — elenco qualifiche configurate.
`.war ID ruolo requisito Alpha Medico "Medico" [consigliata|obbligatoria]`
`.war ID ruolo requisito Alpha Medico nessuno` — rimuove il requisito.
`.war ID obiettivo aggiungi <testo>`
`.war ID obiettivo 1 completato` (anche: "da fare", "in corso", fallito)
`.war ID deroga @utente Alpha Medico "Motivo"` — assegna in deroga, solo staff.
`.war ID assegna @utente Alpha Medico` / `.war ID rimuovi @utente`
`.war ID apri` / `.war ID blocca` / `.war ID sblocca` / `.war ID avvia`
`.war ID termina <esito>` / `.war ID annulla <motivo>`
`.war ID collega ID_MESSAGGIO` — recupera un invio incerto.
Sostituisci ID con l'ID dell'operazione. Con una sola operazione attiva puoi ometterlo.
Nomi con spazi tra virgolette; nell'aggiunta multipla separa i posti con ; (riservato come separatore).
I posti mantengono l'ordine inserito. Un posto per persona in ciascuna operazione.'''


def parse_args(raw):
    args = shlex.split(raw)
    mission_id = None
    if args and args[0].isdecimal():
        mission_id = int(args.pop(0))
    if not args:
        args = ['mostra'] if mission_id is not None else ['aiuto']
    args[0] = args[0].casefold()
    if args[0] == 'mostra' and len(args) == 2 and mission_id is None:
        if not args[1].isdecimal():
            raise ValueError('Uso: .war mostra ID')
        mission_id = int(args.pop())
    if mission_id is not None and (mission_id < 1 or mission_id > 9223372036854775807):
        raise ValueError('ID operazione non valido.')
    if mission_id is not None and args[0] in {'crea', 'lista', 'storico', 'aiuto', 'qualifiche'}:
        raise ValueError('Questo comando non richiede un ID operazione.')
    if args[0] == 'mostra' and len(args) != 1:
        raise ValueError('Uso: .war ID mostra')
    return mission_id, args


def select_mission(conn, guild, mission_id, action):
    if action == 'crea':
        return None
    if mission_id is not None:
        row = conn.execute('SELECT * FROM drv_war_missions WHERE guild=%s AND id=%s',
                           (guild, mission_id)).fetchone()
        if not row:
            raise ValueError('Operazione non trovata nella community.')
        if row['data'].get('kind') == 'training':
            raise ValueError('Questa è una sessione: usa .training ID comando.')
        return row
    rows = conn.execute("SELECT * FROM drv_war_missions WHERE guild=%s AND NOT closed AND COALESCE(data->>'kind','mission') <> 'training' ORDER BY id LIMIT 2",
                        (guild,)).fetchall()
    if len(rows) > 1:
        raise ValueError('Più operazioni attive: usa .war lista e poi .war ID comando.')
    if rows:
        return rows[0]
    if action == 'mostra':
        return conn.execute("SELECT * FROM drv_war_missions WHERE guild=%s AND COALESCE(data->>'kind','mission') <> 'training' ORDER BY id DESC LIMIT 1",
                            (guild,)).fetchone()
    raise ValueError('Nessuna operazione attiva. Specifica un ID per recuperare una scheda archiviata.')


SCHEMA = '''
CREATE TABLE IF NOT EXISTS drv_war_missions (
 id BIGSERIAL PRIMARY KEY, guild TEXT NOT NULL, channel TEXT NOT NULL,
 data JSONB NOT NULL, closed BOOLEAN NOT NULL DEFAULT FALSE,
 message_id TEXT, publishing BOOLEAN NOT NULL DEFAULT FALSE,
 dirty BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMPTZ DEFAULT now()
);
-- Upgrade from single-operation mode; existing rows and message IDs are preserved.
DROP INDEX IF EXISTS drv_war_active;
CREATE INDEX IF NOT EXISTS drv_war_open ON drv_war_missions(guild, id) WHERE NOT closed;
CREATE TABLE IF NOT EXISTS drv_war_audit (
 message_id TEXT PRIMARY KEY, mission_id BIGINT NOT NULL REFERENCES drv_war_missions(id),
 actor TEXT NOT NULL, command TEXT NOT NULL, created_at TIMESTAMPTZ DEFAULT now()
);
'''


class WarRoom:
    def __init__(self, community, db):
        self.c, self.db = community, db
        self.channel = os.getenv('WAR_ROOM_CHANNEL_ID', '').strip()
        self.qualifications = qualification_catalog(community.cfg)
        self.default_mode = (community.cfg.get('war_room') or {}).get('default_requirement_mode', 'consigliata')
        if self.default_mode not in {'consigliata', 'obbligatoria'}:
            raise ValueError('default_requirement_mode: consigliata oppure obbligatoria.')
        if self.c.guild in self.qualifications.values():
            raise ValueError('Una qualifica non può usare il ruolo everyone.')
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
        mission_id, args = parse_args(raw[1] if len(raw) > 1 else '')
        action = args[0]
        import war_shared as shared
        if action == 'aiuto':
            return HELP.replace('.war', self.c.commands.prefix + 'war')
        if action == 'qualifiche':
            if len(args) != 1:
                raise ValueError('Uso: .war qualifiche')
            return '**Qualifiche configurate**\n' + ('\n'.join(
                f'• {clean(name)}' for name in self.qualifications) or 'Nessuna qualifica configurata.')
        staff = self.c.is_staff(actor) if action not in PUBLIC | {'mostra', 'storico', 'lista'} else False
        with self.db.connection() as conn:
            conn.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ('drv-war:' + self.c.guild,))
            if action in {'storico', 'lista'}:
                if len(args) > 2 or (len(args) == 2 and not args[1].isdecimal()):
                    raise ValueError('Uso: .war lista [pagina] / .war storico [pagina]')
                page = int(args[1]) if len(args) == 2 else 1
                if not 1 <= page <= 1000000:
                    raise ValueError('Pagina non valida.')
                active_filter = ' AND NOT closed' if action == 'lista' else ''
                rows = conn.execute("SELECT id,data FROM drv_war_missions WHERE guild=%s AND COALESCE(data->>'kind','mission') <> 'training'" + active_filter +
                                    ' ORDER BY id DESC LIMIT 16 OFFSET %s', (self.c.guild, (page - 1) * 15)).fetchall()
                lines = [f"**War Room — {action}, pagina {page}**"]
                lines += [f"#{r['id']} — {clean(r['data']['title'])[:100]} ({r['data']['status']})" for r in rows[:15]]
                if not rows:
                    lines.append('Nessuna operazione in questa pagina.')
                if len(rows) > 15:
                    lines.append(f'Continua: {self.c.commands.prefix}war {action} {page + 1}')
                return '\n'.join(lines)
            mid = str(message.get('id') or '')
            # Check before resolving an implicit target: replay must not hit another mission.
            if action != 'mostra' and mid and conn.execute(
                    'SELECT 1 FROM drv_war_audit WHERE message_id=%s', (mid,)).fetchone():
                return 'Comando già registrato.'
            row = select_mission(conn, self.c.guild, mission_id, action)
            lookup = shared.directory(conn, self.c.guild)
            if action == 'mostra':
                return (shared.board(row['data'], lookup[1], row['id']) + f"\nOperazione #{row['id']}") if row else 'Nessuna operazione.'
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
                if str((remote.get('author') or {}).get('id')) != self.c.client.bot_user_id or marker not in remote.get('content', '').splitlines():
                    raise ValueError('Il messaggio non appartiene a questa operazione e al bot.')
                conn.execute('UPDATE drv_war_missions SET message_id=%s,publishing=FALSE,dirty=TRUE WHERE id=%s', (args[1], row['id']))
            else:
                if action in {'assegna', 'deroga'} and staff and len(args) >= 2 and not args[1].lower().startswith('drv-'):
                    member = self.c.member(target(args[1]))
                    if (member.get('user') or {}).get('bot'):
                        raise ValueError('Non puoi assegnare un bot.')
                data = shared.transition(row['data'] if row else None, args, 'fluxer', actor, staff,
                                         lookup, self.qualifications, self.default_mode)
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
            return f"✅ Operazione #{row['id']} salvata. ⚠️ Uno o più riepiloghi non aggiornati: verifica i log; .war {row['id']} mostra visualizza i dati correnti."
        notice = data.get("notice", "") if action != "collega" else ""
        warning = "\n" + clean(notice) if notice.startswith("⚠️") else ""
        return f"✅ Operazione #{row['id']} aggiornata." + warning

    def sync(self):
        if not self.channel:
            return
        with self.db.connection() as conn:
            conn.execute('SELECT pg_advisory_lock(hashtext(%s))', ('drv-war:' + self.c.guild,))
            try:
                rows = conn.execute('SELECT * FROM drv_war_missions WHERE guild=%s AND dirty ORDER BY id', (self.c.guild,)).fetchall()
                import war_shared as shared
                names = shared.directory(conn, self.c.guild)[1] if rows else {}
                failures = []
                for row in rows:
                    try:
                        body = {'content': shared.board(row['data'], names, row['id']) + f"\nOperazione #{row['id']}", 'allowed_mentions': {'parse': []}}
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
                                raise RuntimeError(f"Operazione #{row['id']}: invio incerto, recuperare con .war {row['id']} collega ID_MESSAGGIO")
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
                    except Exception:
                        conn.rollback()
                        failures.append(row['id'])
                        log.exception('Pubblicazione operazione #%s fallita', row['id'])
                if failures:
                    raise RuntimeError(f'Riepiloghi non aggiornati: {failures}')
            finally:
                conn.rollback()
                conn.execute('SELECT pg_advisory_unlock(hashtext(%s))', ('drv-war:' + self.c.guild,))
