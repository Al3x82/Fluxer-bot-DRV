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

    def profile_for_user(self, fluxer_user_id):
            """
            Profilo DRV aggregato di un utente Fluxer.

            Mantiene separate le identità ARMA3/REFORGER nel database,
            ma aggrega XP, rating e tempo di gioco a livello Fluxer.
            """

            fluxer_user_id = str(fluxer_user_id)

            with self.db.connection() as conn:
                links = conn.execute(
                    """
                    SELECT
                        l.fluxer_user_id,
                        l.server,
                        l.external_id,
                        l.display_name,
                        COALESCE(p.xp, 0) AS xp,
                        COALESCE(p.rating, 1000) AS rating
                    FROM fluxer_player_links l
                    LEFT JOIN players p
                    ON p.external_id = l.external_id
                    WHERE l.fluxer_user_id=%s
                    ORDER BY l.server ASC
                    """,
                    (fluxer_user_id,),
                ).fetchall()

                if not links:
                    return None

                identities = []

                total_xp = 0
                total_seconds = 0

                for link in links:
                    external_id = link["external_id"]

                    session_row = conn.execute(
                        """
                        SELECT
                            COALESCE(
                                SUM(active_seconds),
                                0
                            ) AS active_seconds
                        FROM game_sessions
                        WHERE external_id=%s
                        """,
                        (external_id,),
                    ).fetchone()

                    active_seconds = int(
                        session_row["active_seconds"] or 0
                    )

                    xp = int(link["xp"] or 0)

                    total_xp += xp
                    total_seconds += active_seconds

                    identities.append(
                        {
                            "server": link["server"],
                            "external_id": external_id,
                            "display_name": link["display_name"],
                            "xp": xp,
                            "rating": int(
                                link["rating"] or 1000
                            ),
                            "active_seconds": active_seconds,
                        }
                    )

                return {
                    "fluxer_user_id": fluxer_user_id,
                    "xp": total_xp,
                    "active_seconds": total_seconds,
                    "identities": identities,
                }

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

    def unified_rank_for_user(self, fluxer_user_id):
        fluxer_user_id = str(fluxer_user_id)

        with self.db.connection() as conn:
            current = conn.execute(
                """
                SELECT
                    l.fluxer_user_id,
                    SUM(COALESCE(p.xp, 0)) AS xp
                FROM fluxer_player_links l
                LEFT JOIN players p
                  ON p.external_id = l.external_id
                WHERE l.fluxer_user_id=%s
                GROUP BY l.fluxer_user_id
                """,
                (fluxer_user_id,),
            ).fetchone()

            if not current:
                return None

            xp = int(current["xp"] or 0)

            rank = conn.execute(
                """
                WITH totals AS (
                    SELECT
                        l.fluxer_user_id,
                        SUM(COALESCE(p.xp, 0)) AS xp
                    FROM fluxer_player_links l
                    LEFT JOIN players p
                      ON p.external_id = l.external_id
                    GROUP BY l.fluxer_user_id
                )
                SELECT
                    1 + COUNT(*) AS rank
                FROM totals
                WHERE xp > %s
                """,
                (xp,),
            ).fetchone()["rank"]

            return {
                "fluxer_user_id": fluxer_user_id,
                "xp": xp,
                "rank": int(rank),
            }

    def unified_leaderboard(self, limit=10):
        limit = max(
            1,
            min(int(limit), 25),
        )

        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    l.fluxer_user_id,
                    SUM(COALESCE(p.xp, 0)) AS xp,
                    COUNT(*) AS identities
                FROM fluxer_player_links l
                LEFT JOIN players p
                  ON p.external_id = l.external_id
                GROUP BY l.fluxer_user_id
                ORDER BY
                    xp DESC,
                    l.fluxer_user_id ASC
                LIMIT %s
                """,
                (limit,),
            ).fetchall()

            result = []

            for row in rows:
                names = conn.execute(
                    """
                    SELECT
                        server,
                        display_name
                    FROM fluxer_player_links
                    WHERE fluxer_user_id=%s
                    ORDER BY server ASC
                    """,
                    (row["fluxer_user_id"],),
                ).fetchall()

                display_name = (
                    names[0]["display_name"]
                    if names
                    else row["fluxer_user_id"]
                )

                result.append(
                    {
                        "fluxer_user_id":
                            row["fluxer_user_id"],
                        "display_name":
                            display_name,
                        "xp":
                            int(row["xp"] or 0),
                        "identities":
                            int(row["identities"] or 0),
                        "servers": [
                            item["server"]
                            for item in names
                        ],
                    }
                )

            return result
