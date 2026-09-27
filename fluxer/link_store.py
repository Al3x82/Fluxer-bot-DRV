import psycopg
from psycopg.errors import UniqueViolation


LINK_SCHEMA = """
CREATE TABLE IF NOT EXISTS fluxer_player_links (
    fluxer_user_id TEXT NOT NULL,
    server TEXT NOT NULL,
    external_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    linked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (fluxer_user_id, server),
    UNIQUE (external_id)
);

CREATE INDEX IF NOT EXISTS idx_fluxer_player_links_external_id
ON fluxer_player_links(external_id);
"""


VALID_SERVERS = {
    "arma3": "ARMA3",
    "reforger": "REFORGER",
}


class LinkStore:
    def __init__(self, database):
        self.db = database

    def initialize(self):
        with self.db.connection() as conn:
            conn.execute(LINK_SCHEMA)
            conn.commit()

    @staticmethod
    def normalize_server(server):
        key = str(server or "").strip().casefold()
        return VALID_SERVERS.get(key)

    @staticmethod
    def server_prefix(server):
        server = str(server).strip().upper()
        if server == "ARMA3":
            return "arma3:"
        if server == "REFORGER":
            return "reforger:"
        raise ValueError(f"Server non valido: {server}")

    def find_player(self, server, player_name):
        server = self.normalize_server(server)
        if not server:
            return None

        player_name = str(player_name or "").strip()
        if not player_name:
            return None

        prefix = self.server_prefix(server)

        with self.db.connection() as conn:
            cur = conn.execute(
                """
                SELECT *
                FROM players
                WHERE external_id LIKE %s
                  AND (
                      external_id = %s
                      OR lower(display_name) = lower(%s)
                  )
                ORDER BY
                    CASE WHEN external_id = %s THEN 0 ELSE 1 END,
                    id ASC
                LIMIT 1
                """,
                (
                    prefix + "%",
                    prefix + player_name.casefold(),
                    player_name,
                    prefix + player_name.casefold(),
                ),
            )
            return cur.fetchone()

    def find_player_any(self, query):
        query = str(query or "").strip()
        if not query:
            return []

        query_lower = query.casefold()

        if query_lower.startswith("arma3:"):
            server = "ARMA3"
            name = query.split(":", 1)[1]
            player = self.find_player(server, name)
            return [player] if player else []

        if query_lower.startswith("reforger:"):
            server = "REFORGER"
            name = query.split(":", 1)[1]
            player = self.find_player(server, name)
            return [player] if player else []

        with self.db.connection() as conn:
            cur = conn.execute(
                """
                SELECT *
                FROM players
                WHERE lower(display_name) = lower(%s)
                ORDER BY external_id ASC
                LIMIT 10
                """,
                (query,),
            )
            return cur.fetchall()

    def link(self, fluxer_user_id, server, player):
        server = self.normalize_server(server)
        if not server:
            return False, "Server non valido."

        try:
            with self.db.connection() as conn:
                conn.execute(
                    """
                    INSERT INTO fluxer_player_links(
                        fluxer_user_id,
                        server,
                        external_id,
                        display_name
                    )
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT(fluxer_user_id, server)
                    DO UPDATE SET
                        external_id = EXCLUDED.external_id,
                        display_name = EXCLUDED.display_name,
                        updated_at = now()
                    """,
                    (
                        str(fluxer_user_id),
                        server,
                        player["external_id"],
                        player["display_name"],
                    ),
                )
                conn.commit()

            return True, None

        except UniqueViolation:
            return False, (
                "Questa identità di gioco è già collegata "
                "a un altro utente Fluxer."
            )

    def unlink(self, fluxer_user_id, server):
        server = self.normalize_server(server)
        if not server:
            return False

        with self.db.connection() as conn:
            cur = conn.execute(
                """
                DELETE FROM fluxer_player_links
                WHERE fluxer_user_id=%s
                  AND server=%s
                RETURNING external_id
                """,
                (
                    str(fluxer_user_id),
                    server,
                ),
            )
            row = cur.fetchone()
            conn.commit()
            return row is not None

    def links_for_user(self, fluxer_user_id):
        with self.db.connection() as conn:
            cur = conn.execute(
                """
                SELECT
                    l.fluxer_user_id,
                    l.server,
                    l.external_id,
                    l.display_name,
                    l.linked_at,
                    p.xp,
                    p.rating,
                    p.updated_at
                FROM fluxer_player_links l
                LEFT JOIN players p
                  ON p.external_id = l.external_id
                WHERE l.fluxer_user_id=%s
                ORDER BY l.server ASC
                """,
                (str(fluxer_user_id),),
            )
            return cur.fetchall()

    def rank_for_player(self, external_id):
        with self.db.connection() as conn:
            player = conn.execute(
                """
                SELECT external_id, display_name, xp, rating
                FROM players
                WHERE external_id=%s
                """,
                (str(external_id),),
            ).fetchone()

            if not player:
                return None

            rank = conn.execute(
                """
                SELECT 1 + COUNT(*) AS rank
                FROM players
                WHERE xp > %s
                """,
                (player["xp"],),
            ).fetchone()["rank"]

            return {
                **player,
                "rank": int(rank),
            }

    def leaderboard(self, server=None, limit=10):
        limit = max(1, min(int(limit), 25))

        params = []
        where = ""

        if server:
            server = self.normalize_server(server)
            if not server:
                return []
            where = "WHERE external_id LIKE %s"
            params.append(self.server_prefix(server) + "%")

        params.append(limit)

        with self.db.connection() as conn:
            cur = conn.execute(
                f"""
                SELECT
                    external_id,
                    display_name,
                    xp,
                    rating
                FROM players
                {where}
                ORDER BY
                    xp DESC,
                    updated_at ASC,
                    display_name ASC
                LIMIT %s
                """,
                tuple(params),
            )
            return cur.fetchall()
