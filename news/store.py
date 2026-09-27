NEWS_SCHEMA = """
CREATE TABLE IF NOT EXISTS news_source_state (
    source_key TEXT PRIMARY KEY,
    initialized BOOLEAN NOT NULL DEFAULT FALSE,
    last_poll_at TIMESTAMPTZ,
    last_success_at TIMESTAMPTZ,
    last_error TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE news_items ADD COLUMN IF NOT EXISTS guid TEXT;
ALTER TABLE news_items ADD COLUMN IF NOT EXISTS source_key TEXT;
ALTER TABLE news_items ADD COLUMN IF NOT EXISTS should_post BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE news_items ADD COLUMN IF NOT EXISTS posted_at TIMESTAMPTZ;
ALTER TABLE news_items ADD COLUMN IF NOT EXISTS post_error TEXT;
ALTER TABLE news_items ADD COLUMN IF NOT EXISTS channel_id TEXT;

CREATE INDEX IF NOT EXISTS idx_news_items_pending
ON news_items(should_post, posted_at, published_at);

CREATE INDEX IF NOT EXISTS idx_news_items_source_key
ON news_items(source_key);
"""


class NewsStore:
    def __init__(self, database):
        self.db = database

    def initialize(self):
        with self.db.connection() as conn:
            conn.execute(NEWS_SCHEMA)
            conn.commit()

    def source_initialized(self, source_key):
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT initialized FROM news_source_state WHERE source_key=%s",
                (str(source_key),),
            ).fetchone()
            return bool(row and row["initialized"])

    def mark_source_success(self, source_key):
        with self.db.connection() as conn:
            conn.execute(
                """
                INSERT INTO news_source_state(
                    source_key, initialized, last_poll_at, last_success_at, last_error
                ) VALUES (%s, TRUE, now(), now(), NULL)
                ON CONFLICT(source_key) DO UPDATE SET
                    initialized=TRUE,
                    last_poll_at=now(),
                    last_success_at=now(),
                    last_error=NULL,
                    updated_at=now()
                """,
                (str(source_key),),
            )
            conn.commit()

    def mark_source_error(self, source_key, error):
        with self.db.connection() as conn:
            conn.execute(
                """
                INSERT INTO news_source_state(source_key, initialized, last_poll_at, last_error)
                VALUES (%s, FALSE, now(), %s)
                ON CONFLICT(source_key) DO UPDATE SET
                    last_poll_at=now(),
                    last_error=EXCLUDED.last_error,
                    updated_at=now()
                """,
                (str(source_key), str(error)[:2000]),
            )
            conn.commit()

    def insert_item(self, item, should_post):
        with self.db.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO news_items(
                    item_key, guid, source_key, title, url, summary,
                    source, published_at, should_post
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT(item_key) DO NOTHING
                RETURNING id
                """,
                (
                    item["item_key"], item.get("guid"), item.get("source_key"),
                    item["title"], item.get("url"), item.get("summary"),
                    item.get("source"), item.get("published_at"), bool(should_post),
                ),
            ).fetchone()
            conn.commit()
            return row["id"] if row else None

    def discard_stale_pending(self, max_age_hours):
        if int(max_age_hours) <= 0:
            return 0
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                UPDATE news_items
                SET should_post=FALSE, post_error='discarded: stale'
                WHERE should_post=TRUE
                  AND posted_at IS NULL
                  AND published_at IS NOT NULL
                  AND published_at < now() - (%s * interval '1 hour')
                RETURNING id
                """,
                (int(max_age_hours),),
            ).fetchall()
            conn.commit()
            return len(rows)

    def pending_items(self, limit=10):
        with self.db.connection() as conn:
            return conn.execute(
                """
                SELECT id,item_key,source_key,source,title,url,summary,published_at,created_at,post_error
                FROM news_items
                WHERE should_post=TRUE AND posted_at IS NULL
                ORDER BY COALESCE(published_at, created_at) ASC, id ASC
                LIMIT %s
                """,
                (max(1, int(limit)),),
            ).fetchall()

    def mark_posted(self, news_id, channel_id):
        with self.db.connection() as conn:
            conn.execute(
                """
                UPDATE news_items
                SET posted_at=now(), channel_id=%s, post_error=NULL
                WHERE id=%s
                """,
                (str(channel_id), int(news_id)),
            )
            conn.commit()

    def mark_post_error(self, news_id, error):
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE news_items SET post_error=%s WHERE id=%s",
                (str(error)[:2000], int(news_id)),
            )
            conn.commit()

    def status(self):
        with self.db.connection() as conn:
            sources = conn.execute(
                "SELECT * FROM news_source_state ORDER BY source_key"
            ).fetchall()
            counts = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    COUNT(*) FILTER (WHERE posted_at IS NOT NULL) AS posted,
                    COUNT(*) FILTER (WHERE should_post=TRUE AND posted_at IS NULL) AS pending,
                    COUNT(*) FILTER (WHERE should_post=FALSE) AS skipped
                FROM news_items
                """
            ).fetchone()
            return {"sources": sources, "counts": counts}
