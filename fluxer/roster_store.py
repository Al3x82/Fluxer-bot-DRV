"""Persistent roster, staff registrations and message identities (PostgreSQL)."""
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS drv_roster_messages (
 guild_id TEXT NOT NULL, channel_id TEXT NOT NULL, user_id TEXT NOT NULL,
 message_id TEXT, status TEXT NOT NULL DEFAULT 'creating',
 PRIMARY KEY(guild_id,channel_id,user_id), UNIQUE(channel_id,message_id)
);
CREATE TABLE IF NOT EXISTS drv_roster_events (
 guild_id TEXT NOT NULL, code TEXT NOT NULL, kind TEXT NOT NULL
 CHECK(kind IN ('mission','event')), game TEXT NOT NULL
 CHECK(game IN ('arma3','reforger','community')), title TEXT NOT NULL,
 sticker_url TEXT, created_by TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(guild_id,code)
);
CREATE TABLE IF NOT EXISTS drv_roster_awards (
 guild_id TEXT NOT NULL, code TEXT NOT NULL, user_id TEXT NOT NULL,
 actor_id TEXT NOT NULL, awarded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(guild_id,code,user_id),
 FOREIGN KEY(guild_id,code) REFERENCES drv_roster_events(guild_id,code)
);
CREATE TABLE IF NOT EXISTS drv_roster_audit (
 id BIGSERIAL PRIMARY KEY, guild_id TEXT NOT NULL, actor_id TEXT NOT NULL,
 action TEXT NOT NULL, detail TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


class RosterStore:
    def __init__(self, db):
        self.db = db
        with db.connection() as conn:
            conn.execute(SCHEMA)
            conn.commit()

    @contextmanager
    def lock(self, guild):
        # Cross-process lock: a second bot instance must not duplicate a card.
        with self.db.connection() as conn:
            acquired = conn.execute("SELECT pg_try_advisory_lock(hashtext(%s)) AS ok",
                                    ('drv-roster:' + guild,)).fetchone()['ok']
            try:
                yield acquired
            finally:
                if acquired:
                    conn.execute("SELECT pg_advisory_unlock(hashtext(%s))", ('drv-roster:' + guild,))

    def users(self):
        with self.db.connection() as conn:
            return [str(r["account_id"]) for r in conn.execute("""
                SELECT DISTINCT i.account_id
                FROM public.drv_identities i
                JOIN public.drv_members m ON m.drv_id = i.drv_id
                WHERE i.provider = 'fluxer' AND m.merged_into IS NULL
                ORDER BY i.account_id
            """).fetchall()]

    def cards(self, guild, channel):
        with self.db.connection() as conn:
            return conn.execute("SELECT * FROM drv_roster_messages WHERE guild_id=%s AND channel_id=%s",
                                (guild, channel)).fetchall()

    def reserve(self, guild, channel, user):
        with self.db.connection() as conn:
            conn.execute("""INSERT INTO drv_roster_messages(guild_id,channel_id,user_id)
                VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""", (guild, channel, user))
            conn.commit()

    def save_message(self, guild, channel, user, message):
        with self.db.connection() as conn:
            conn.execute("""UPDATE drv_roster_messages SET message_id=%s,status='active'
                WHERE guild_id=%s AND channel_id=%s AND user_id=%s""", (message, guild, channel, user))
            conn.commit()

    def forget(self, guild, channel, user):
        with self.db.connection() as conn:
            conn.execute("DELETE FROM drv_roster_messages WHERE guild_id=%s AND channel_id=%s AND user_id=%s",
                         (guild, channel, user))
            conn.commit()

    def events(self, guild):
        with self.db.connection() as conn:
            return conn.execute("SELECT * FROM drv_roster_events WHERE guild_id=%s ORDER BY created_at,code",
                                (guild,)).fetchall()

    def awards(self, guild, user):
        with self.db.connection() as conn:
            return conn.execute("""SELECT e.*,a.awarded_at FROM drv_roster_awards a
                JOIN drv_roster_events e USING(guild_id,code)
                WHERE a.guild_id=%s AND a.user_id=%s ORDER BY a.awarded_at,e.code""", (guild,user)).fetchall()

    def record(self, guild, actor, action, args):
        with self.db.connection() as conn:
            if action == 'create':
                code, kind, game, title = args
                row = conn.execute("""INSERT INTO drv_roster_events(guild_id,code,kind,game,title,created_by)
                    VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING code""",
                    (guild,code,kind,game,title,actor)).fetchone()
                if not row:
                    raise ValueError('Codice già presente: usa un codice diverso per una nuova missione/evento.')
            else:
                code = args[0]
                if not conn.execute("SELECT code FROM drv_roster_events WHERE guild_id=%s AND code=%s FOR UPDATE",
                                    (guild,code)).fetchone():
                    raise ValueError('Missione/evento non trovato.')
                if action == 'sticker':
                    conn.execute("UPDATE drv_roster_events SET sticker_url=%s WHERE guild_id=%s AND code=%s",
                                 (args[1],guild,code))
                elif action == 'title':
                    conn.execute("UPDATE drv_roster_events SET title=%s WHERE guild_id=%s AND code=%s",
                                 (args[1],guild,code))
                elif action in ('complete', 'revoke'):
                    for user in args[1:]:
                        if action == 'complete':
                            conn.execute("""INSERT INTO drv_roster_awards(guild_id,code,user_id,actor_id)
                                VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""", (guild,code,user,actor))
                        else:
                            conn.execute("DELETE FROM drv_roster_awards WHERE guild_id=%s AND code=%s AND user_id=%s",
                                         (guild,code,user))
                else:
                    raise ValueError('Operazione sconosciuta.')
            conn.execute("INSERT INTO drv_roster_audit(guild_id,actor_id,action,detail) VALUES (%s,%s,%s,%s)",
                         (guild,actor,action,' '.join(str(a) for a in args)))
            conn.commit()
