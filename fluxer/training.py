"""Courses, training sessions and private assessments backed by PostgreSQL.

Public boards share the War Room publisher. Qualification changes use a durable,
serialized queue: a timed-out role operation is reconciled against Fluxer before
retrying. Only DM handlers can return assessment details.
"""
import copy
import json
import logging
import shlex
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

from fluxer.war_room import clean, target, require_qualification

log = logging.getLogger('drv-training')
OUTCOMES = {'idoneo', 'da completare', 'da ripetere', 'assente'}
CLOSED = {'conclusa', 'annullata'}
MANAGE_ROLES = 1 << 28
SCHEMA = '''
CREATE TABLE IF NOT EXISTS drv_training_courses (
 id BIGSERIAL PRIMARY KEY, guild TEXT NOT NULL, data JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS drv_training_evaluations (
 session_id BIGINT NOT NULL REFERENCES drv_war_missions(id), user_id TEXT NOT NULL,
 outcome TEXT, note TEXT NOT NULL DEFAULT '', actor TEXT NOT NULL,
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(session_id,user_id)
);
CREATE TABLE IF NOT EXISTS drv_training_audit (
 id BIGSERIAL PRIMARY KEY, guild TEXT NOT NULL, message_id TEXT NOT NULL,
 actor TEXT NOT NULL, kind TEXT NOT NULL, subject TEXT NOT NULL,
 payload JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(guild,message_id)
);
CREATE TABLE IF NOT EXISTS drv_training_role_changes (
 id BIGSERIAL PRIMARY KEY, guild TEXT NOT NULL, actor TEXT NOT NULL, user_id TEXT NOT NULL,
 qualification TEXT NOT NULL, role_id TEXT NOT NULL, desired BOOLEAN NOT NULL,
 reason TEXT NOT NULL, request_key TEXT NOT NULL UNIQUE, source_session BIGINT,
 status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
 error TEXT NOT NULL DEFAULT '', next_attempt TIMESTAMPTZ NOT NULL DEFAULT now(),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), completed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS drv_training_pending ON drv_training_role_changes(guild,status,next_attempt);
'''

HELP = '''**Addestramento DRV**
`.corso lista [pagina]` / `.corso mostra ID_CORSO`
Staff: `.corso crea "Nome" arma3|reforger "Qualifica"` (oppure nessuno)
`.corso ID programma <testo>` / `mods <testo>` / `preparazione <testo>`
`.corso ID durata MINUTI` / `posti NUMERO` / `requisito "Qualifica"|nessuno`
`.corso ID obiettivo aggiungi <testo>` / `obiettivo rimuovi INDICE`
`.corso ID istruttore @utente abilita|revoca` / `.corso ID archivia`
`.training crea ID_CORSO "Titolo"`
`.training lista [pagina]` / `.training storico [pagina]` / `.training ID mostra`
Staff: `.training ID istruttore @utente` / `assistente @utente|nessuno`
Gestore: `.training ID data YYYY-MM-DD HH:MM` / `durata MINUTI` / `posti NUMERO`
Gestore: `.training ID mods <testo>` / `preparazione <testo>` / `briefing <testo>`
Gestore: `.training ID obiettivo aggiungi <testo>` / `obiettivo rimuovi INDICE`
`.training ID apri|blocca|sblocca|avvia|termina` / `annulla MOTIVO`
`.training ID partecipa|riserva|lascia`
`.training ID esito @utente "idoneo|da completare|da ripetere|assente"`
**Solo in DM al bot:** `.training ID nota @utente "parti da completare"`
**Solo in DM:** `.training ID valutazione [@utente]` / `.training percorso [@utente] [pagina]`
`.training ID collega ID_MESSAGGIO` — recupero pubblicazione incerta, staff.
`.qualifiche [@utente]`
Staff: `.qualifiche assegna|revoca @utente "Qualifica" "Motivo"`
Staff, in DM: `.qualifiche registro [pagina]` / `operazioni [pagina]`
Staff: `.qualifiche riprova ID` / `annulla ID "Motivo"`
Le note non vanno scritte nei canali pubblici. Nomi con spazi tra virgolette.'''


def bounded(text, limit=500):
    value = str(text).strip()
    if not value or len(value) > limit:
        raise ValueError(f'Testo obbligatorio, massimo {limit} caratteri.')
    return value


def number(value, maximum=9223372036854775807):
    if not str(value).isdecimal() or not 1 <= int(value) <= maximum:
        raise ValueError(f'Valore numerico richiesto tra 1 e {maximum}.')
    return int(value)


def qualify(name, catalog, optional=True):
    if optional and name.casefold() == 'nessuno':
        return None
    canonical = next((n for n in catalog if n.casefold() == name.casefold()), None)
    if canonical is None:
        raise ValueError('Qualifica sconosciuta: usa .war qualifiche.')
    return canonical


def change_objectives(data, args):
    if len(args) >= 2 and args[0] == 'aggiungi':
        if len(data['objectives']) >= 8:
            raise ValueError('Massimo 8 obiettivi pratici.')
        data['objectives'].append(bounded(' '.join(args[1:]), 180))
    elif len(args) == 2 and args[0] == 'rimuovi':
        index = number(args[1]) - 1
        if index >= len(data['objectives']):
            raise ValueError('Obiettivo inesistente.')
        data['objectives'].pop(index)
    else:
        raise ValueError('Uso: obiettivo aggiungi <testo> / obiettivo rimuovi INDICE')


def render_training(m):
    lines = [f"## 🎓 {clean(m['title'])}",
             f"**{m['status']}** · {clean(m['game'])} · Corso #{m['course_id']}",
             f"📅 {clean(m.get('date', 'Da definire'))} · Europe/Rome · {m['duration']} minuti",
             'Istruttore: ' + (f"<@{m['instructor']}>" if m.get('instructor') else 'Da assegnare'),
             'Assistente: ' + (f"<@{m['assistant']}>" if m.get('assistant') else 'nessuno'),
             f"Qualifica prevista: {clean(m.get('qualification') or 'nessuna')}",
             f"Requisito di accesso: {clean(m.get('prerequisite') or 'nessuno')}",
             f"**Mod richieste:** {clean(m.get('mods') or 'Nessuna indicata')}",
             f"**Preparazione:** {clean(m.get('preparation') or 'Nessuna indicata')}",
             f"**Programma:** {clean(m.get('briefing') or 'Da compilare')}", '**Obiettivi pratici**']
    lines += [f'{i}. {clean(obj)}' for i, obj in enumerate(m['objectives'], 1)]
    lines += [f"**Allievi ({len(m['students'])}/{m['capacity']}):** " +
              (', '.join(f'<@{u}>' for u in m['students']) or 'nessuno'),
              '**Riserve:** ' + (', '.join(f'<@{u}>' for u in m['reserves']) or 'nessuna')]
    if m.get('outcome'):
        lines.append('**Chiusura:** ' + clean(m['outcome']))
    return '\n'.join(lines)


def new_session(course_id, course, title):
    return dict(kind='training', title=bounded(title, 120), course_id=course_id,
                game=course['game'], qualification=course.get('qualification'),
                prerequisite=course.get('prerequisite'), duration=course['duration'],
                capacity=course['capacity'], mods=course.get('mods', ''),
                preparation=course.get('preparation', ''), briefing=course.get('program', ''),
                objectives=copy.deepcopy(course['objectives']), status='preparazione',
                students=[], reserves=[], instructor=None, assistant=None)


def can_teach(actor, course, session, assistant=False):
    assigned = {session.get('instructor')}
    if assistant:
        assigned.add(session.get('assistant'))
    return actor in course.get('instructors', []) and actor in assigned


def apply_session(current, action, args, actor, manager, catalog, member):
    m = copy.deepcopy(current)
    public = action in {'partecipa', 'riserva', 'lascia'}
    if not public and not manager:
        raise ValueError('Riservato allo staff o all’istruttore autorizzato della sessione.')
    if m['status'] in CLOSED:
        raise ValueError('Sessione chiusa.')
    if public:
        if args or m['status'] != 'iscrizioni aperte':
            raise ValueError('Iscrizioni chiuse oppure sintassi non valida.')
        if action != 'lascia' and actor in {m.get('instructor'), m.get('assistant')}:
            raise ValueError('Istruttore e assistente non possono iscriversi come allievi.')
        if action == 'partecipa':
            if actor not in m['students'] and len(m['students']) >= m['capacity']:
                raise ValueError('Posti esauriti: usa .training ID riserva.')
            if m.get('prerequisite'):
                require_qualification(m['prerequisite'], actor, catalog, member)
            if actor not in m['students']:
                m['students'].append(actor)
            if actor in m['reserves']:
                m['reserves'].remove(actor)
        else:
            for key in ('students', 'reserves'):
                if actor in m[key]:
                    m[key].remove(actor)
            if action == 'riserva':
                m['reserves'].append(actor)
    elif action in {'data', 'durata', 'posti', 'mods', 'preparazione', 'briefing'} and args:
        if action == 'data':
            value = datetime.strptime(' '.join(args), '%Y-%m-%d %H:%M').replace(tzinfo=ZoneInfo('Europe/Rome'))
            m['date'] = value.strftime('%Y-%m-%d %H:%M')
        elif action in {'durata', 'posti'} and len(args) == 1:
            value = number(args[0], 1440 if action == 'durata' else 32)
            if action == 'posti' and value < len(m['students']):
                raise ValueError('Capienza inferiore agli iscritti.')
            m['duration' if action == 'durata' else 'capacity'] = value
        elif action in {'mods', 'preparazione', 'briefing'}:
            m[{'preparazione': 'preparation'}.get(action, action)] = bounded(' '.join(args))
        else:
            raise ValueError('Sintassi non valida.')
    elif action == 'obiettivo':
        change_objectives(m, args)
    elif action in {'apri', 'blocca', 'sblocca', 'avvia', 'annulla'}:
        allowed, destination = {
            'apri': ({'preparazione'}, 'iscrizioni aperte'),
            'blocca': ({'iscrizioni aperte'}, 'bloccata'),
            'sblocca': ({'bloccata'}, 'iscrizioni aperte'),
            'avvia': ({'bloccata'}, 'in corso'),
            'annulla': ({'preparazione', 'iscrizioni aperte', 'bloccata', 'in corso'}, 'annullata'),
        }[action]
        if m['status'] not in allowed or (args and action != 'annulla'):
            raise ValueError('Transizione non consentita.')
        if action in {'apri', 'avvia'} and (not m.get('instructor') or not m.get('date')):
            raise ValueError('Imposta prima istruttore e data.')
        if action == 'annulla':
            m['outcome'] = bounded(' '.join(args), 200)
        m['status'] = destination
    else:
        raise ValueError('Sintassi non valida: .training aiuto')
    if len(render_training(m)) > 3800:
        raise ValueError('Scheda troppo lunga: modifica non salvata.')
    return m


class TrainingService:
    def __init__(self, community, db):
        self.c, self.db = community, db
        self.enabled = bool((community.cfg.get('training') or {}).get('enabled', False))
        self.stop_event, self.thread = threading.Event(), None
        if self.enabled:
            if not self.c.war.channel:
                raise ValueError('Addestramento richiede WAR_ROOM_CHANNEL_ID.')
            with db.connection() as conn:
                conn.execute(SCHEMA)

    @property
    def catalog(self):
        return self.c.war.qualifications

    def lock(self, conn):
        conn.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ('drv-war:' + self.c.guild,))

    def course(self, conn, cid):
        row = conn.execute('SELECT * FROM drv_training_courses WHERE guild=%s AND id=%s',
                           (self.c.guild, number(cid))).fetchone()
        if not row:
            raise ValueError('Corso inesistente nella community.')
        return row

    def session(self, conn, sid):
        row = conn.execute("SELECT * FROM drv_war_missions WHERE guild=%s AND id=%s AND data->>'kind'='training'",
                           (self.c.guild, number(sid))).fetchone()
        if not row:
            raise ValueError('Sessione inesistente nella community.')
        return row

    def human(self, uid):
        data = self.c.member(uid)
        if (data.get('user') or {}).get('bot'):
            raise ValueError('Seleziona un membro umano della community.')
        return data

    def context(self, message):
        author = message.get('author') or {}
        actor, channel = str(author.get('id') or ''), str(message.get('channel_id') or '')
        if author.get('bot') or not actor.isdecimal() or not channel.isdecimal():
            raise ValueError('Comando riservato ai membri umani.')
        private = not message.get('guild_id')
        if private:
            # Never trust absence of guild_id alone: reject group DMs and guild channels.
            remote = self.c.api('GET', f'/channels/{channel}')
            recipients = {str(u.get('id')) for u in remote.get('recipients', [])}
            if remote.get('type') != 1 or remote.get('guild_id') or actor not in recipients or not recipients <= {actor, self.c.client.bot_user_id}:
                raise ValueError('Usa un messaggio diretto individuale a questo bot.')
            self.human(actor)
        else:
            self.c.context(message)
        return actor, channel, private

    def audit(self, conn, mid, actor, kind, subject, payload):
        conn.execute('INSERT INTO drv_training_audit(guild,message_id,actor,kind,subject,payload) VALUES (%s,%s,%s,%s,%s,%s::jsonb)',
                     (self.c.guild, mid, actor, kind, str(subject), json.dumps(payload)))

    def enqueue(self, conn, mid, actor, uid, name, desired, reason, source_session=None):
        role_id = self.catalog[name]
        # Supersede older pending requests for this same role. All queue operations
        # and processing use the same guild lock, so a delayed grant cannot beat a revoke.
        conn.execute("UPDATE drv_training_role_changes SET status='superseded',completed_at=now() WHERE guild=%s AND user_id=%s AND role_id=%s AND status='pending'",
                     (self.c.guild, uid, role_id))
        return conn.execute('INSERT INTO drv_training_role_changes(guild,actor,user_id,qualification,role_id,desired,reason,request_key,source_session) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id',
                            (self.c.guild, actor, uid, name, role_id, desired, reason, self.c.guild + ':' + mid, source_session)).fetchone()['id']

    def current_qualifications(self, member):
        roles = {str(r) for r in member.get('roles', [])}
        labels = (self.c.cfg.get('war_room') or {}).get('qualification_labels') or {}
        return [str(labels.get(name) or name) for name, rid in self.catalog.items() if rid in roles]

    def handle(self, message, command, unused_args):
        if not self.enabled:
            return 'Addestramento disabilitato: configura community.training.enabled.'
        actor, channel, private = self.context(message)
        raw = str(message.get('content') or '').split(maxsplit=1)
        args = shlex.split(raw[1]) if len(raw) == 2 else []
        if args and args[0].casefold() == 'aiuto':
            return HELP.replace('`.', '`' + self.c.commands.prefix)
        # DM exception is narrow: no general bot command or mutation is opened up.
        dm_allowed = ((command == 'training' and ((args and args[0] == 'percorso') or
                      (len(args) >= 2 and args[0].isdecimal() and args[1] in {'nota', 'valutazione'}))) or
                      (command == 'qualifiche' and args and args[0] in {'registro', 'operazioni'}))
        if private and not dm_allowed:
            raise ValueError('In DM sono disponibili solo nota, valutazione, percorso e registri qualifiche.')
        if not private and channel != self.c.war.channel:
            raise ValueError('Usa il canale War Room; per note e valutazioni usa il DM del bot.')
        staff = self.c.is_staff(actor)
        mid = str(message.get('id') or '')
        if not mid.isdecimal():
            raise ValueError('ID messaggio mancante.')
        mutated = False
        with self.db.connection() as conn:
            self.lock(conn)
            if conn.execute('SELECT 1 FROM drv_training_audit WHERE guild=%s AND message_id=%s', (self.c.guild, mid)).fetchone():
                return 'Comando già registrato.'
            if command == 'corso':
                response, mutated = self.handle_course(conn, args, actor, staff)
            elif command == 'training':
                response, mutated = self.handle_training(conn, args, actor, staff, private, mid)
            else:
                response, mutated = self.handle_qualifications(conn, args, actor, staff, private, mid)
            if mutated:
                self.audit(conn, mid, actor, command, args[0] if args else '', {'args': args})
        if mutated:
            # Sync failures do not roll back committed training records.
            try:
                self.c.war.sync()
            except Exception:
                log.exception('Training salvato, scheda non aggiornata')
                response += '\n⚠️ Scheda non aggiornata; riproverò automaticamente.'
            try:
                self.process_roles()
            except Exception:
                log.exception('Coda qualifiche non elaborata; richiesta conservata')
            if 'qualifica' in response.casefold():
                response += '\nVerifica il ruolo con .qualifiche @utente; lo staff può controllare le operazioni in DM.'
        return response

    def handle_course(self, conn, args, actor, staff):
        if not args or args[0] == 'lista':
            if len(args) > 2:
                raise ValueError('Uso: .corso lista [pagina]')
            page = number(args[1], 1000000) if len(args) == 2 else 1
            rows = conn.execute('SELECT * FROM drv_training_courses WHERE guild=%s ORDER BY id DESC LIMIT 15 OFFSET %s', (self.c.guild, (page-1)*15)).fetchall()
            return (f'**Corsi DRV — pagina {page}**\n' + '\n'.join(f"#{r['id']} · {clean(r['data']['title'])[:90]}" + (' · archiviato' if r['data'].get('archived') else '') for r in rows)), False
        if args[0] == 'mostra' and len(args) == 2:
            row = self.course(conn, args[1]); c = row['data']
            return (f"**Corso #{row['id']} — {clean(c['title'])}**\n{c['game']} · {c['duration']} minuti · {c['capacity']} posti\n"
                    f"Qualifica: {clean(c.get('qualification') or 'nessuna')}\nRequisito: {clean(c.get('prerequisite') or 'nessuno')}\n"
                    f"Programma: {clean(c.get('program', ''))}\nMod: {clean(c.get('mods', ''))}\nPreparazione: {clean(c.get('preparation', ''))}\n"
                    + '\n'.join(f'{i}. {clean(o)}' for i, o in enumerate(c['objectives'], 1))
                    + '\nIstruttori autorizzati: ' + (', '.join(f'<@{u}>' for u in c['instructors']) or 'nessuno')
                    + ('\nArchiviato' if c.get('archived') else ''))[:3900], False
        if not staff:
            raise ValueError('Creazione e modifica corsi riservate allo staff.')
        if args[0] == 'crea' and len(args) == 4:
            if args[2] not in {'arma3', 'reforger'}:
                raise ValueError('Gioco: arma3 oppure reforger.')
            data = dict(title=bounded(args[1], 120), game=args[2], qualification=qualify(args[3], self.catalog),
                        duration=90, capacity=6, instructors=[], objectives=[], archived=False)
            row = conn.execute('INSERT INTO drv_training_courses(guild,data) VALUES (%s,%s::jsonb) RETURNING id',
                               (self.c.guild, json.dumps(data))).fetchone()
            return f"✅ Corso #{row['id']} creato. Configura programma e istruttori.", True
        if len(args) < 2:
            raise ValueError('Usa .corso aiuto.')
        row = self.course(conn, args[0]); data = copy.deepcopy(row['data'])
        action, a = args[1], args[2:]
        if data.get('archived') and action != 'istruttore':
            raise ValueError('Corso archiviato; programma non modificabile.')
        if action in {'programma', 'mods', 'preparazione'} and a:
            data[{'programma': 'program', 'preparazione': 'preparation'}.get(action, action)] = bounded(' '.join(a))
        elif action in {'durata', 'posti'} and len(a) == 1:
            data['duration' if action == 'durata' else 'capacity'] = number(a[0], 1440 if action == 'durata' else 32)
        elif action == 'requisito' and len(a) == 1:
            data['prerequisite'] = qualify(a[0], self.catalog)
        elif action == 'obiettivo':
            change_objectives(data, a)
        elif action == 'istruttore' and len(a) == 2 and a[1] in {'abilita', 'revoca'}:
            uid = target(a[0])
            if a[1] == 'abilita':
                self.human(uid)
                if uid not in data['instructors']:
                    data['instructors'].append(uid)
            elif uid in data['instructors']:
                data['instructors'].remove(uid)
        elif action == 'archivia' and not a:
            data['archived'] = True
        else:
            raise ValueError('Usa .corso aiuto.')
        conn.execute('UPDATE drv_training_courses SET data=%s::jsonb WHERE id=%s', (json.dumps(data), row['id']))
        return f"✅ Corso #{row['id']} aggiornato. Le sessioni esistenti conservano il programma copiato alla creazione.", True

    def handle_training(self, conn, args, actor, staff, private, mid):
        if not args or args[0] in {'lista', 'storico'}:
            if len(args) > 2:
                raise ValueError('Uso: .training lista|storico [pagina]')
            page = number(args[1], 1000000) if len(args) == 2 else 1
            active = ' AND NOT closed' if not args or args[0] == 'lista' else ''
            rows = conn.execute("SELECT id,data FROM drv_war_missions WHERE guild=%s AND data->>'kind'='training'" + active + ' ORDER BY id DESC LIMIT 15 OFFSET %s', (self.c.guild, (page - 1) * 15)).fetchall()
            return f'**Addestramenti — pagina {page}**\n' + ('\n'.join(f"#{r['id']} · {clean(r['data']['title'])[:100]} · {r['data']['status']} · {clean(r['data'].get('date','Da definire'))}" for r in rows) or 'Nessuna sessione.'), False
        if args[0] == 'percorso':
            return self.path(conn, args[1:], actor, staff, private), False
        if args[0] == 'crea' and len(args) == 3:
            if not staff:
                raise ValueError('Creazione sessioni riservata allo staff.')
            course = self.course(conn, args[1])
            if course['data'].get('archived'):
                raise ValueError('Corso archiviato.')
            data = new_session(course['id'], course['data'], args[2])
            if len(render_training(data)) > 3800:
                raise ValueError('Programma troppo lungo per la scheda: riduci il corso.')
            row = conn.execute('INSERT INTO drv_war_missions(guild,channel,data) VALUES (%s,%s,%s::jsonb) RETURNING id', (self.c.guild, self.c.war.channel, json.dumps(data))).fetchone()
            return f"✅ Addestramento #{row['id']} creato. Imposta istruttore e data.", True
        row = self.session(conn, args[0]); m = row['data']
        action = args[1] if len(args) > 1 else 'mostra'; a = args[2:]
        course = self.course(conn, str(m['course_id']))['data']
        manager = staff or can_teach(actor, course, m)
        if action == 'mostra' and not a:
            return render_training(m) + f"\nOperazione #{row['id']}", False
        if action in {'nota', 'valutazione'}:
            return self.assessment(conn, row, course, action, a, actor, staff, private)
        if action == 'collega':
            if not staff or len(a) != 1 or not a[0].isdecimal():
                raise ValueError('Uso staff: .training ID collega ID_MESSAGGIO')
            remote = self.c.api('GET', f"/channels/{row['channel']}/messages/{a[0]}")
            if str((remote.get('author') or {}).get('id')) != self.c.client.bot_user_id or f"Operazione #{row['id']}" not in remote.get('content', '').splitlines():
                raise ValueError('Messaggio non appartenente alla sessione e al bot.')
            conn.execute('UPDATE drv_war_missions SET message_id=%s,publishing=FALSE,dirty=TRUE WHERE id=%s', (a[0], row['id']))
            return '✅ Pubblicazione collegata.', True
        if action == 'esito':
            if not manager or (m['status'] == 'conclusa' and not staff) or m['status'] not in {'in corso', 'conclusa'}:
                raise ValueError('Valuta durante la sessione in corso; dopo la chiusura corregge soltanto lo staff.')
            if len(a) < 2:
                raise ValueError('Uso: .training ID esito @utente "Esito"')
            uid, outcome = target(a[0]), ' '.join(a[1:]).casefold()
            if uid not in m['students'] or outcome not in OUTCOMES:
                raise ValueError('Allievo non iscritto oppure esito non valido.')
            self.human(uid)
            conn.execute('INSERT INTO drv_training_evaluations(session_id,user_id,outcome,actor) VALUES (%s,%s,%s,%s) ON CONFLICT(session_id,user_id) DO UPDATE SET outcome=EXCLUDED.outcome,actor=EXCLUDED.actor,updated_at=now()', (row['id'], uid, outcome, actor))
            response = '✅ Valutazione registrata. Dettagli consultabili in DM.'
            if outcome == 'idoneo' and m.get('qualification'):
                name = qualify(m['qualification'], self.catalog, False)
                rid = self.enqueue(conn, mid, actor, uid, name, True, f"Idoneità corso #{m['course_id']}, sessione #{row['id']}", row['id'])
                response += f' Richiesta qualifica #{rid} registrata.'
            else:
                conn.execute("UPDATE drv_training_role_changes SET status='cancelled',error='Esito corretto',completed_at=now() WHERE guild=%s AND source_session=%s AND user_id=%s AND desired AND status='pending'", (self.c.guild, row['id'], uid))
                response += ' Eventuali qualifiche già ottenute si revocano separatamente, con motivazione.'
            return response, True
        if action in {'istruttore', 'assistente'}:
            if not staff or len(a) != 1 or m['status'] in CLOSED:
                raise ValueError('Nomina riservata allo staff su sessioni attive.')
            uid = None if action == 'assistente' and a[0] == 'nessuno' else target(a[0])
            if uid:
                self.human(uid)
                if uid not in course['instructors']:
                    raise ValueError('Prima abilita l’utente come istruttore di questo corso.')
                if uid in m['students'] or uid in m['reserves'] or uid == m.get('assistant' if action == 'istruttore' else 'instructor'):
                    raise ValueError('Utente già allievo, riserva o assegnato all’altro incarico.')
            m = copy.deepcopy(m); m['instructor' if action == 'istruttore' else 'assistant'] = uid
        elif action == 'termina':
            if not manager or a or m['status'] != 'in corso':
                raise ValueError('Solo il gestore può terminare una sessione in corso.')
            outcomes = conn.execute('SELECT user_id,outcome FROM drv_training_evaluations WHERE session_id=%s', (row['id'],)).fetchall()
            evaluated = {r['user_id'] for r in outcomes if r['outcome'] in OUTCOMES}
            if set(m['students']) - evaluated:
                raise ValueError('Registra un esito per ogni allievo, inclusi gli assenti, prima di terminare.')
            m = copy.deepcopy(m); m['status'] = 'conclusa'
        else:
            if action in {'apri', 'avvia'} and m.get('instructor') not in course['instructors']:
                raise ValueError('L’istruttore non è più autorizzato per il corso.')
            m = apply_session(m, action, a, actor, manager, self.catalog, self.human)
        if len(render_training(m)) > 3800:
            raise ValueError('Scheda troppo lunga: modifica non salvata.')
        conn.execute('UPDATE drv_war_missions SET data=%s::jsonb,closed=%s,dirty=TRUE WHERE id=%s', (json.dumps(m), m['status'] in CLOSED, row['id']))
        return f"✅ Addestramento #{row['id']} aggiornato.", True

    def assessment(self, conn, row, course, action, args, actor, staff, private):
        if not private:
            raise ValueError('Per proteggere le valutazioni, usa questo comando soltanto in DM al bot. Non scrivere note nei canali.')
        if action == 'nota' and len(args) < 2:
            raise ValueError('Uso in DM: .training ID nota @utente "Dettagli e parti da completare"')
        if action == 'valutazione' and len(args) > 1:
            raise ValueError('Uso in DM: .training ID valutazione [@utente]')
        uid = target(args[0]) if args else actor
        m = row['data']
        if uid not in m['students']:
            raise ValueError('L’utente non è un allievo della sessione.')
        permitted = staff or can_teach(actor, course, m)
        if action == 'nota':
            if not (staff or can_teach(actor, course, m)):
                raise ValueError('Solo staff o istruttore autorizzato possono scrivere le note.')
            note = bounded(' '.join(args[1:]), 1800)
            conn.execute('INSERT INTO drv_training_evaluations(session_id,user_id,note,actor) VALUES (%s,%s,%s,%s) ON CONFLICT(session_id,user_id) DO UPDATE SET note=EXCLUDED.note,actor=EXCLUDED.actor,updated_at=now()', (row['id'], uid, note, actor))
            return '✅ Nota privata aggiornata; la versione precedente rimane nel registro amministrativo.', True
        if actor != uid and not permitted:
            raise ValueError('Puoi consultare soltanto il tuo percorso o le sessioni che sei autorizzato a seguire.')
        evaluation = conn.execute('SELECT * FROM drv_training_evaluations WHERE session_id=%s AND user_id=%s', (row['id'], uid)).fetchone()
        if not evaluation:
            return 'Nessuna valutazione registrata.', False
        return (f"**Valutazione riservata · sessione #{row['id']} · utente {uid}**\n"
                f"Esito: {evaluation['outcome'] or 'Da valutare'}\n"
                f"Note: {clean(evaluation['note']) or 'Nessuna'}\n"
                f"Ultima modifica: {evaluation['updated_at']} · autore {evaluation['actor']}"), False

    def path(self, conn, args, actor, staff, private):
        if not private:
            raise ValueError('Il percorso personale è disponibile soltanto in DM al bot.')
        if len(args) > 2:
            raise ValueError('Uso: .training percorso [@utente] [pagina]')
        uid = target(args[0]) if args else actor
        page = number(args[1], 1000000) if len(args) == 2 else 1
        # Permission filter in SQL, before pagination: no leakage from unrelated courses.
        rows = conn.execute("""SELECT w.id,w.data,e.outcome,e.note FROM drv_war_missions w
            JOIN drv_training_courses c ON c.id=(w.data->>'course_id')::bigint AND c.guild=w.guild
            LEFT JOIN drv_training_evaluations e ON e.session_id=w.id AND e.user_id=%s
            WHERE w.guild=%s AND w.data->>'kind'='training' AND (w.data->'students') ? %s
            AND (%s OR %s OR ((c.data->'instructors') ? %s AND
                 w.data->>'instructor'=%s))
            ORDER BY w.id DESC LIMIT 5 OFFSET %s""", (uid, self.c.guild, uid, staff, actor == uid, actor, actor, (page-1)*5)).fetchall()
        lines = [f'**Percorso riservato · utente {uid} · pagina {page}**']
        for r in rows:
            lines.append(f"#{r['id']} · {clean(r['data']['title'])} · {r['outcome'] or 'Da valutare'}\n{clean(r['note'] or '')[:450]}")
        lines.append('Per le note complete: .training ID valutazione @utente')
        return '\n'.join(lines)

    def handle_qualifications(self, conn, args, actor, staff, private, mid):
        import drv_qual
        result = drv_qual.route(self, conn, args, actor, staff, private, mid)
        if result is not None:
            return result
        if not args or (len(args) == 1 and (args[0].isdecimal() or args[0].startswith('<@'))):
            uid = target(args[0]) if args else actor
            names = self.current_qualifications(self.human(uid))
            return f'**Qualifiche · <@{uid}>**\n' + ('\n'.join('• ' + clean(n) for n in names) or 'Nessuna qualifica configurata assegnata.'), False
        if not staff:
            raise ValueError('Gestione qualifiche riservata allo staff.')
        action = args[0]
        if action in {'registro', 'operazioni'}:
            if not private:
                raise ValueError('Registro e operazioni sono disponibili allo staff soltanto in DM.')
            if len(args) > 2:
                raise ValueError('Uso: .qualifiche registro|operazioni [pagina]')
            page = number(args[1], 1000000) if len(args) == 2 else 1
            if action == 'operazioni':
                rows = conn.execute('SELECT * FROM drv_training_role_changes WHERE guild=%s ORDER BY id DESC LIMIT 8 OFFSET %s', (self.c.guild, (page-1)*8)).fetchall()
                lines = [f"#{r['id']} · utente {r['user_id']} · {clean(r['qualification'])} · {'assegna' if r['desired'] else 'revoca'} · {r['status']}\nAutore {r['actor']} · {r['created_at']}\nMotivo: {clean(r['reason'])[:180]}\n{clean(r['error'])[:120]}" for r in rows]
            else:
                rows = conn.execute('SELECT * FROM drv_training_audit WHERE guild=%s ORDER BY id DESC LIMIT 5 OFFSET %s', (self.c.guild, (page-1)*5)).fetchall()
                lines = [f"#{r['id']} · {r['created_at']} · autore {r['actor']} · {r['kind']}\n{clean(json.dumps(r['payload'], ensure_ascii=False))[:500]}" for r in rows]
            return f'**Registro riservato · pagina {page}**\n' + ('\n\n'.join(lines) or 'Nessuna voce.'), False
        if action in {'assegna', 'revoca'} and len(args) >= 4:
            uid, name = target(args[1]), qualify(args[2], self.catalog, False)
            self.human(uid)
            rid = self.enqueue(conn, mid, actor, uid, name, action == 'assegna', bounded(' '.join(args[3:]), 300))
            return f'✅ Richiesta qualifica #{rid} registrata con autore e motivazione.', True
        if action in {'riprova', 'annulla'} and len(args) >= 2:
            rid = number(args[1])
            row = conn.execute('SELECT * FROM drv_training_role_changes WHERE guild=%s AND id=%s', (self.c.guild, rid)).fetchone()
            if not row or row['status'] != 'pending':
                raise ValueError('Richiesta pendente non trovata.')
            if action == 'riprova' and len(args) == 2:
                conn.execute('UPDATE drv_training_role_changes SET next_attempt=now() WHERE id=%s', (rid,))
            elif action == 'annulla' and len(args) >= 3:
                reason = bounded(' '.join(args[2:]), 300)
                conn.execute("UPDATE drv_training_role_changes SET status='cancelled',error=%s,completed_at=now() WHERE id=%s", (reason, rid))
            else:
                raise ValueError('Uso: riprova ID / annulla ID "Motivo"')
            return f'✅ Richiesta qualifica #{rid} aggiornata.', True
        raise ValueError('Usa .qualifiche aiuto.')

    def process_roles(self):
        if not self.enabled:
            return
        changed = set()
        with self.db.connection() as conn:
            self.lock(conn)
            rows = conn.execute("SELECT * FROM drv_training_role_changes WHERE guild=%s AND status='pending' AND next_attempt<=now() ORDER BY id LIMIT 10", (self.c.guild,)).fetchall()
            for row in rows:
                try:
                    import drv_qual
                    drv_owner = drv_qual.owner(conn, self.c.guild, row)
                    if self.catalog.get(row['qualification']) != row['role_id']:
                        raise ValueError('Mappatura qualifica cambiata: annullare la richiesta e ricrearla.')
                    roles, bot = self.c.bot_permission(MANAGE_ROLES)
                    role = next((r for r in roles if str(r['id']) == row['role_id']), None)
                    if not role or row['role_id'] == self.c.guild or role.get('managed') or int(role.get('permissions') or 0) != 0 or int(role.get('position') or 0) >= self.c.highest(roles, bot):
                        raise ValueError('Ruolo qualifica assente, gestito, con permessi o sopra il bot.')
                    member = self.human(row['user_id'])
                    if not isinstance(member.get('roles'), list):
                        raise ValueError('Impossibile leggere i ruoli attuali.')
                    present = row['role_id'] in {str(r) for r in member['roles']}
                    if present != row['desired']:
                        self.c.api('PUT' if row['desired'] else 'DELETE',
                                   f"/guilds/{self.c.guild}/members/{row['user_id']}/roles/{row['role_id']}")
                        verified = self.human(row['user_id'])
                        if not isinstance(verified.get('roles'), list) or (row['role_id'] in {str(r) for r in verified['roles']}) != row['desired']:
                            raise ValueError('Modifica inviata ma non ancora verificata su Fluxer.')
                    drv_qual.verified(conn, self.c.guild, row, drv_owner)
                    conn.execute("UPDATE drv_training_role_changes SET status='done',attempts=attempts+1,error='',completed_at=now() WHERE id=%s", (row['id'],))
                    changed.add(row['user_id'])
                except Exception as exc:
                    # The next attempt GETs membership first: an ambiguous PUT/DELETE
                    # is never blindly replayed. No private assessment text in logs.
                    delay = min(3600, 60 * (2 ** min(row['attempts'], 6)))
                    error = str(exc) if isinstance(exc, ValueError) else type(exc).__name__ + ': controllare permessi e connessione'
                    conn.execute("UPDATE drv_training_role_changes SET attempts=attempts+1,error=%s,next_attempt=now()+(%s * interval '1 second') WHERE id=%s", (error[:300], delay, row['id']))
                    log.warning('Richiesta qualifica #%s pendente: %s', row['id'], error)
        for uid in changed:
            if (self.c.cfg.get('roster') or {}).get('enabled'):
                try:
                    self.c.roster.sync(uid)
                except Exception:
                    log.warning('Qualifica applicata; roster %s da aggiornare al prossimo ciclo', uid)

    def start(self):
        if not self.enabled or self.thread:
            return
        def worker():
            while not self.stop_event.is_set():
                try:
                    self.process_roles()
                except Exception:
                    log.exception('Elaborazione qualifiche fallita')
                self.stop_event.wait(30)
        self.thread = threading.Thread(target=worker, daemon=True, name='drv-training')
        self.thread.start()

    def stop(self):
        self.stop_event.set()
