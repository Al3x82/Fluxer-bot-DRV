import os
import json
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row


SCHEMA = """
CREATE TABLE IF NOT EXISTS players (
    id BIGSERIAL PRIMARY KEY,
    external_id TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    xp BIGINT NOT NULL DEFAULT 0,
    rating INTEGER NOT NULL DEFAULT 1000,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS xp_transactions (
    id BIGSERIAL PRIMARY KEY,
    external_id TEXT NOT NULL,
    amount INTEGER NOT NULL,
    reason TEXT NOT NULL,
    source TEXT NOT NULL,
    event_key TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(event_key)
);

CREATE TABLE IF NOT EXISTS events (
    id BIGSERIAL PRIMARY KEY,
    event_type TEXT NOT NULL,
    event_key TEXT,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(event_key)
);

CREATE TABLE IF NOT EXISTS news_items (
    id BIGSERIAL PRIMARY KEY,
    item_key TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    url TEXT,
    summary TEXT,
    source TEXT,
    published_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS game_sessions (
    id BIGSERIAL PRIMARY KEY,
    server TEXT NOT NULL,
    external_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    ended_at TIMESTAMPTZ,
    active_seconds BIGINT NOT NULL DEFAULT 0,
    awarded_intervals INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_xp_external_id
ON xp_transactions(external_id);

CREATE INDEX IF NOT EXISTS idx_xp_created
ON xp_transactions(created_at);

CREATE INDEX IF NOT EXISTS idx_events_type_created
ON events(event_type, created_at);

CREATE UNIQUE INDEX IF NOT EXISTS uq_game_sessions_active
ON game_sessions(server, external_id)
WHERE ended_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_game_sessions_server_active
ON game_sessions(server, ended_at);

CREATE INDEX IF NOT EXISTS idx_game_sessions_external_id
ON game_sessions(external_id);
"""


class Database:

    def __init__(self, dsn=None):
        self.dsn = dsn or os.environ["DATABASE_URL"]

    @contextmanager
    def connection(self):
        with psycopg.connect(
            self.dsn,
            row_factory=dict_row,
        ) as conn:
            yield conn

    def initialize(self):
        with self.connection() as conn:
            conn.execute(SCHEMA)
            conn.commit()

    def record_event(self, event_type, event_key, payload):
        with self.connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO events(
                    event_type,
                    event_key,
                    payload
                )
                VALUES (%s, %s, %s)
                ON CONFLICT(event_key)
                DO NOTHING
                RETURNING id
                """,
                (
                    event_type,
                    event_key,
                    json.dumps(payload),
                ),
            )
            row = cur.fetchone()
            conn.commit()
            return row["id"] if row else None

    def ensure_player(self, external_id, display_name, initial_rating=1000):
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO players(
                    external_id,
                    display_name,
                    rating
                )
                VALUES (%s, %s, %s)
                ON CONFLICT(external_id)
                DO UPDATE SET
                    display_name = EXCLUDED.display_name,
                    updated_at = now()
                """,
                (
                    str(external_id),
                    display_name,
                    initial_rating,
                ),
            )
            conn.commit()

    def get_player(self, external_id):
        with self.connection() as conn:
            cur = conn.execute(
                """
                SELECT *
                FROM players
                WHERE external_id=%s
                """,
                (str(external_id),),
            )
            return cur.fetchone()

    def add_xp(
        self,
        external_id,
        display_name,
        amount,
        reason,
        source,
        event_key,
    ):
        if amount == 0:
            return False

        with self.connection() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(42601177)")
            conn.execute(
                """
                INSERT INTO players(
                    external_id,
                    display_name
                )
                VALUES (%s, %s)
                ON CONFLICT(external_id)
                DO UPDATE SET
                    display_name = EXCLUDED.display_name,
                    updated_at = now()
                """,
                (
                    str(external_id),
                    display_name,
                ),
            )

            cur = conn.execute(
                """
                INSERT INTO xp_transactions(
                    external_id,
                    amount,
                    reason,
                    source,
                    event_key
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT(event_key)
                DO NOTHING
                RETURNING id
                """,
                (
                    str(external_id),
                    int(amount),
                    reason,
                    source,
                    event_key,
                ),
            )

            row = cur.fetchone()

            if not row:
                conn.rollback()
                return False

            conn.execute(
                """
                UPDATE players
                SET xp = GREATEST(
                        0,
                        xp + %s
                    ),
                    updated_at = now()
                WHERE external_id=%s
                """,
                (
                    int(amount),
                    str(external_id),
                ),
            )

            conn.commit()
            return True

    def add_xp_capped(
        self,
        external_id,
        display_name,
        amount,
        reason,
        source,
        event_key,
        daily_cap,
        timezone_name="Europe/Rome",
    ):
        external_id = str(external_id)
        amount = int(amount)
        daily_cap = int(daily_cap)

        if amount <= 0:
            return {
                "ok": False,
                "awarded": 0,
                "requested": amount,
                "duplicate": False,
                "capped": False,
                "remaining": 0,
            }

        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO players(
                    external_id,
                    display_name
                )
                VALUES (%s, %s)
                ON CONFLICT(external_id)
                DO UPDATE SET
                    display_name = EXCLUDED.display_name,
                    updated_at = now()
                """,
                (
                    external_id,
                    display_name,
                ),
            )

            conn.execute(
                """
                SELECT id
                FROM players
                WHERE external_id=%s
                FOR UPDATE
                """,
                (external_id,),
            ).fetchone()

            duplicate = conn.execute(
                """
                SELECT id
                FROM xp_transactions
                WHERE event_key=%s
                """,
                (event_key,),
            ).fetchone()

            if duplicate:
                conn.commit()
                return {
                    "ok": False,
                    "awarded": 0,
                    "requested": amount,
                    "duplicate": True,
                    "capped": False,
                    "remaining": None,
                }

            cur = conn.execute(
                """
                SELECT COALESCE(
                    SUM(amount),
                    0
                ) AS total
                FROM xp_transactions
                WHERE external_id=%s
                  AND amount > 0
                  AND (
                      created_at
                      AT TIME ZONE %s
                  )::date
                  =
                  (
                      now()
                      AT TIME ZONE %s
                  )::date
                """,
                (
                    external_id,
                    timezone_name,
                    timezone_name,
                ),
            )

            earned_today = int(cur.fetchone()["total"] or 0)

            if daily_cap > 0:
                remaining_before = max(0, daily_cap - earned_today)
                awarded = min(amount, remaining_before)
            else:
                awarded = amount

            if awarded <= 0:
                conn.commit()
                return {
                    "ok": False,
                    "awarded": 0,
                    "requested": amount,
                    "duplicate": False,
                    "capped": True,
                    "daily_earned": earned_today,
                    "daily_cap": daily_cap,
                    "remaining": 0,
                }

            cur = conn.execute(
                """
                INSERT INTO xp_transactions(
                    external_id,
                    amount,
                    reason,
                    source,
                    event_key
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT(event_key)
                DO NOTHING
                RETURNING id
                """,
                (
                    external_id,
                    awarded,
                    reason,
                    source,
                    event_key,
                ),
            )

            transaction = cur.fetchone()

            if not transaction:
                conn.rollback()
                return {
                    "ok": False,
                    "awarded": 0,
                    "requested": amount,
                    "duplicate": True,
                    "capped": False,
                    "remaining": None,
                }

            cur = conn.execute(
                """
                UPDATE players
                SET xp = GREATEST(
                        0,
                        xp + %s
                    ),
                    updated_at = now()
                WHERE external_id=%s
                RETURNING xp
                """,
                (
                    awarded,
                    external_id,
                ),
            )

            total_xp = int(cur.fetchone()["xp"])
            conn.commit()

            daily_earned = earned_today + awarded

            remaining = (
                max(0, daily_cap - daily_earned)
                if daily_cap > 0
                else None
            )

            return {
                "ok": True,
                "awarded": awarded,
                "requested": amount,
                "duplicate": False,
                "capped": awarded < amount,
                "daily_earned": daily_earned,
                "daily_cap": daily_cap,
                "remaining": remaining,
                "total_xp": total_xp,
            }

    def get_xp_today(
        self,
        external_id,
        timezone_name="Europe/Rome",
    ):
        with self.connection() as conn:
            cur = conn.execute(
                """
                SELECT COALESCE(
                    SUM(amount),
                    0
                ) AS total
                FROM xp_transactions
                WHERE external_id=%s
                  AND amount > 0
                  AND (
                      created_at
                      AT TIME ZONE %s
                  )::date
                  =
                  (
                      now()
                      AT TIME ZONE %s
                  )::date
                """,
                (
                    str(external_id),
                    timezone_name,
                    timezone_name,
                ),
            )
            return int(cur.fetchone()["total"] or 0)

    def get_xp_history(self, external_id, limit=20):
        with self.connection() as conn:
            cur = conn.execute(
                """
                SELECT
                    id,
                    amount,
                    reason,
                    source,
                    event_key,
                    created_at
                FROM xp_transactions
                WHERE external_id=%s
                ORDER BY id DESC
                LIMIT %s
                """,
                (
                    str(external_id),
                    int(limit),
                ),
            )
            return cur.fetchall()

    def leaderboard(self, limit=10):
        with self.connection() as conn:
            cur = conn.execute(
                """
                SELECT
                    external_id,
                    display_name,
                    xp,
                    rating,
                    created_at,
                    updated_at
                FROM players
                ORDER BY
                    xp DESC,
                    updated_at ASC,
                    display_name ASC
                LIMIT %s
                """,
                (int(limit),),
            )
            return cur.fetchall()

    def sync_game_sessions(
        self,
        server,
        players,
        observed_at,
        max_credit_seconds,
        max_gap_seconds,
        drv_engine=None,
    ):
        server = str(server)

        present = {
            str(item["external_id"]): str(item["display_name"])
            for item in players
        }

        active_rows = []

        with self.connection() as conn:
            if drv_engine is not None and present:
                conn.execute("SELECT pg_advisory_xact_lock(42601177)")
            # Ogni giocatore rilevato da A2S deve esistere
            # immediatamente nella tabella players.
            #
            # Non aggiorniamo updated_at a ogni poll:
            # viene aggiornato solo se cambia il display_name.
            for external_id, display_name in present.items():
                conn.execute(
                    """
                    INSERT INTO players(
                        external_id,
                        display_name
                    )
                    VALUES (%s, %s)
                    ON CONFLICT(external_id)
                    DO UPDATE SET
                        display_name = EXCLUDED.display_name,
                        updated_at = now()
                    WHERE players.display_name
                        IS DISTINCT FROM EXCLUDED.display_name
                    """,
                    (
                        external_id,
                        display_name,
                    ),
                )
            cur = conn.execute(
                """
                SELECT *
                FROM game_sessions
                WHERE server=%s
                  AND ended_at IS NULL
                FOR UPDATE
                """,
                (server,),
            )

            existing = {
                row["external_id"]: row
                for row in cur.fetchall()
            }

            for external_id, row in existing.items():
                if external_id in present:
                    continue

                conn.execute(
                    """
                    UPDATE game_sessions
                    SET ended_at = last_seen_at
                    WHERE id=%s
                      AND ended_at IS NULL
                    """,
                    (row["id"],),
                )

            for external_id, display_name in present.items():
                row = existing.get(external_id)

                if row is None:
                    cur = conn.execute(
                        """
                        INSERT INTO game_sessions(
                            server,
                            external_id,
                            display_name,
                            started_at,
                            last_seen_at,
                            active_seconds,
                            awarded_intervals
                        )
                        VALUES(
                            %s,
                            %s,
                            %s,
                            %s,
                            %s,
                            0,
                            0
                        )
                        RETURNING *
                        """,
                        (
                            server,
                            external_id,
                            display_name,
                            observed_at,
                            observed_at,
                        ),
                    )
                    active_rows.append(cur.fetchone())
                    continue

                if drv_engine is not None and observed_at <= row["last_seen_at"]:
                    continue
                gap = int(
                    max(
                        0,
                        (
                            observed_at
                            - row["last_seen_at"]
                        ).total_seconds(),
                    )
                )

                if gap > max_gap_seconds:
                    conn.execute(
                        """
                        UPDATE game_sessions
                        SET ended_at = last_seen_at
                        WHERE id=%s
                        """,
                        (row["id"],),
                    )

                    cur = conn.execute(
                        """
                        INSERT INTO game_sessions(
                            server,
                            external_id,
                            display_name,
                            started_at,
                            last_seen_at,
                            active_seconds,
                            awarded_intervals
                        )
                        VALUES(
                            %s,
                            %s,
                            %s,
                            %s,
                            %s,
                            0,
                            0
                        )
                        RETURNING *
                        """,
                        (
                            server,
                            external_id,
                            display_name,
                            observed_at,
                            observed_at,
                        ),
                    )

                    active_rows.append(cur.fetchone())
                    continue

                credit = min(
                    gap,
                    max(
                        0,
                        int(max_credit_seconds),
                    ),
                )

                cur = conn.execute(
                    """
                    UPDATE game_sessions
                    SET display_name=%s,
                        last_seen_at=%s,
                        active_seconds =
                            active_seconds + %s
                    WHERE id=%s
                    RETURNING *
                    """,
                    (
                        display_name,
                        observed_at,
                        credit,
                        row["id"],
                    ),
                )

                active_rows.append(cur.fetchone())

            if drv_engine is not None:
                from xp.drv_clock import apply_tick
                apply_tick(conn,active_rows,existing,drv_engine)
            conn.commit()

        return active_rows

    def close_all_game_sessions(self, server):
        with self.connection() as conn:
            cur = conn.execute(
                """
                UPDATE game_sessions
                SET ended_at = last_seen_at
                WHERE server=%s
                  AND ended_at IS NULL
                RETURNING id
                """,
                (str(server),),
            )

            closed = len(cur.fetchall())
            conn.commit()
            return closed

    def set_game_session_awarded_intervals(
        self,
        session_id,
        count,
    ):
        with self.connection() as conn:
            conn.execute(
                """
                UPDATE game_sessions
                SET awarded_intervals =
                    GREATEST(
                        awarded_intervals,
                        %s
                    )
                WHERE id=%s
                """,
                (
                    int(count),
                    int(session_id),
                ),
            )
            conn.commit()

    def set_rating(
        self,
        external_id,
        display_name,
        rating,
    ):
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO players(
                    external_id,
                    display_name,
                    rating
                )
                VALUES (%s, %s, %s)
                ON CONFLICT(external_id)
                DO UPDATE SET
                    display_name = EXCLUDED.display_name,
                    rating = EXCLUDED.rating,
                    updated_at = now()
                """,
                (
                    str(external_id),
                    display_name,
                    rating,
                ),
            )
            conn.commit()

    def news_exists(self, item_key):
        with self.connection() as conn:
            cur = conn.execute(
                """
                SELECT 1
                FROM news_items
                WHERE item_key=%s
                """,
                (item_key,),
            )
            return cur.fetchone() is not None

    def insert_news(self, item):
        with self.connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO news_items(
                    item_key,
                    title,
                    url,
                    summary,
                    source,
                    published_at
                )
                VALUES(
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s
                )
                ON CONFLICT(item_key)
                DO NOTHING
                RETURNING id
                """,
                (
                    item["item_key"],
                    item["title"],
                    item.get("url"),
                    item.get("summary"),
                    item.get("source"),
                    item.get("published_at"),
                ),
            )

            row = cur.fetchone()
            conn.commit()
            return row is not None
