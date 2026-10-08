"""Persistent community operations; no runtime data is stored in Git."""
import json

SCHEMA = """
CREATE TABLE IF NOT EXISTS drv_tickets (
 id BIGSERIAL PRIMARY KEY, guild_id TEXT NOT NULL, owner_id TEXT NOT NULL,
 channel_id TEXT UNIQUE, subject TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'creating',
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), closed_at TIMESTAMPTZ,
 closed_by TEXT, error TEXT, request_message_id TEXT UNIQUE
);
ALTER TABLE drv_tickets ADD COLUMN IF NOT EXISTS request_message_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS drv_ticket_request ON drv_tickets(request_message_id);
CREATE UNIQUE INDEX IF NOT EXISTS drv_ticket_active_owner
 ON drv_tickets(guild_id, owner_id) WHERE status IN ('creating', 'open', 'error');
CREATE TABLE IF NOT EXISTS drv_mod_actions (
 id BIGSERIAL PRIMARY KEY, guild_id TEXT NOT NULL, actor_id TEXT NOT NULL,
 target_id TEXT, channel_id TEXT, kind TEXT NOT NULL, reason TEXT NOT NULL,
 payload JSONB NOT NULL DEFAULT '{}'::jsonb, message_id TEXT UNIQUE,
 token TEXT UNIQUE, status TEXT NOT NULL DEFAULT 'pending', result TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 expires_at TIMESTAMPTZ NOT NULL DEFAULT now() + interval '2 minutes'
);
CREATE TABLE IF NOT EXISTS drv_role_members (
 guild_id TEXT NOT NULL, user_id TEXT NOT NULL, PRIMARY KEY(guild_id,user_id)
);
"""


class CommunityStore:
    def __init__(self, database):
        self.db = database

    def initialize(self):
        with self.db.connection() as conn:
            conn.execute(SCHEMA)
            conn.commit()

    def reserve_ticket(self, guild, owner, subject, message_id):
        with self.db.connection() as conn:
            row = conn.execute("""INSERT INTO drv_tickets(guild_id,owner_id,subject,request_message_id)
                VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING *""", (guild, owner, subject, message_id)).fetchone()
            if row:
                conn.commit()
                return row, True
            row = conn.execute("SELECT * FROM drv_tickets WHERE guild_id=%s AND owner_id=%s AND (status IN ('creating','open','error') OR request_message_id=%s) ORDER BY id DESC LIMIT 1", (guild, owner, message_id)).fetchone()
            return row, False

    def set_ticket_channel(self, ticket_id, channel):
        with self.db.connection() as conn:
            conn.execute("UPDATE drv_tickets SET channel_id=%s,status='open',error=NULL WHERE id=%s", (channel, ticket_id))
            conn.commit()

    def ticket_error(self, ticket_id, error):
        with self.db.connection() as conn:
            conn.execute("UPDATE drv_tickets SET status='error',error=%s WHERE id=%s", (str(error)[:1000], ticket_id))
            conn.commit()

    def ticket(self, guild, channel):
        with self.db.connection() as conn:
            return conn.execute("SELECT * FROM drv_tickets WHERE guild_id=%s AND channel_id=%s", (guild, channel)).fetchone()

    def close_ticket(self, ticket_id, actor):
        with self.db.connection() as conn:
            conn.execute("UPDATE drv_tickets SET status='closed',closed_at=now(),closed_by=%s WHERE id=%s", (actor, ticket_id))
            conn.commit()

    def tickets(self, guild, owner=None):
        with self.db.connection() as conn:
            return conn.execute("SELECT * FROM drv_tickets WHERE guild_id=%s AND (%s::text IS NULL OR owner_id=%s) ORDER BY id DESC LIMIT 20", (guild, owner, owner)).fetchall()

    def action(self, guild, actor, kind, reason, target, channel, message_id, payload, token):
        with self.db.connection() as conn:
            row = conn.execute("""INSERT INTO drv_mod_actions
                (guild_id,actor_id,kind,reason,target_id,channel_id,message_id,payload,token)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT(message_id) DO NOTHING RETURNING *""",
                (guild, actor, kind, reason, target, channel, message_id, json.dumps(payload), token)).fetchone()
            conn.commit()
            return row

    def claim_action(self, guild, actor, channel, token):
        with self.db.connection() as conn:
            row = conn.execute("""UPDATE drv_mod_actions SET status='executing'
                WHERE token=%s AND guild_id=%s AND actor_id=%s AND channel_id=%s
                AND status='pending' AND expires_at>now() RETURNING *""", (token, guild, actor, channel)).fetchone()
            conn.commit()
            return row

    def finish_action(self, action_id, status, result):
        with self.db.connection() as conn:
            conn.execute("UPDATE drv_mod_actions SET status=%s,result=%s WHERE id=%s", (status, str(result)[:2000], action_id))
            conn.commit()

    def warnings(self, guild, target):
        with self.db.connection() as conn:
            return conn.execute("SELECT id,actor_id,reason,created_at FROM drv_mod_actions WHERE guild_id=%s AND target_id=%s AND kind='warn' AND status='done' ORDER BY id DESC LIMIT 20", (guild, target)).fetchall()

    def role_users(self, guild):
        with self.db.connection() as conn:
            return conn.execute("""SELECT ids.user_id,COALESCE(SUM(p.xp),0) AS xp,
                COUNT(l.external_id) AS identities FROM (
                  SELECT fluxer_user_id AS user_id FROM fluxer_player_links
                  UNION SELECT user_id FROM drv_role_members WHERE guild_id=%s
                ) ids LEFT JOIN fluxer_player_links l ON l.fluxer_user_id=ids.user_id
                LEFT JOIN players p ON p.external_id=l.external_id GROUP BY ids.user_id""", (guild,)).fetchall()

    def remember_role_member(self, guild, user):
        with self.db.connection() as conn:
            conn.execute("INSERT INTO drv_role_members(guild_id,user_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (guild, user))
            conn.commit()
