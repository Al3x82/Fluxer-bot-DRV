"""RoleSync DRV. La CLI esegue esclusivamente anteprime."""
from drv_site import SITE
import logging
import os
import sys
import threading
import time

log = logging.getLogger("drv.roles")
GUILD = SITE['discord_guild']
IDS = tuple(SITE['discord_xp'])


def accounts(db, provider):
    from drv_progress import snapshot, settings
    from xp.levels import level_for_xp
    with db.connection() as conn:
        people = snapshot(conn, settings()[1])
        rows = conn.execute("""SELECT drv_id, account_id FROM public.drv_identities
            WHERE provider=%s ORDER BY drv_id""", (provider,)).fetchall()
    result = []
    seen = set()
    for row in rows:
        n, uid = row["drv_id"], str(row["account_id"])
        if not uid.isascii() or not uid.isdigit() or uid in seen or n not in people:
            raise ValueError("Anagrafica incoerente")
        seen.add(uid)
        xp = people[n]["xp"]
        result.append(dict(user_id=uid, drv_id=n, xp=xp, level=level_for_xp(xp)))
    return result


def fluxer_users(db, guild):
    if str(guild) != SITE["fluxer_guild"]:
        raise ValueError("Guild Fluxer inattesa")
    return accounts(db, "fluxer")


class StopSync(Exception):
    pass


def validate(roles, bot, levels):
    by_id = {str(r["id"]): r for r in roles}
    owned = [by_id[str(i)] for i in [GUILD, *bot["roles"]]]
    def order(role):
        return (str(role["id"]) != GUILD, int(role["position"]), -int(role["id"]))
    highest = max(owned, key=order)
    top = highest["position"]
    log.info("Ruolo bot ID %s posizione %s", highest["id"], top)
    permissions = 0
    for role in owned:
        permissions |= int(role["permissions"])
    if not permissions & ((1 << 28) | 8):
        raise StopSync("Manca Gestisci ruoli")
    if [n for n, _, _ in levels] != list(range(1, 11)):
        raise StopSync("Livelli inattesi")
    for n, title, _ in levels:
        r = by_id.get(IDS[n-1])
        if not r or r["name"] != title:
            raise StopSync(f"{title} assente o nome diverso per ID {IDS[n-1]}")
        if r["managed"] or int(r["permissions"]):
            raise StopSync(f"{title} gestito o con permessi aggiuntivi")
        if order(r) >= order(highest):
            raise StopSync(f"{title} posizione {r['position']}, bot {top}. Spostare il bot sopra i gradi")


def sync(api, members, levels, write=False):
    base = "/guilds/" + GUILD
    prefix = base + "/members/"
    me = api("GET", "/users/@me")["id"]
    roles, bot = api("GET", base+"/roles"), api("GET", prefix+me)
    validate(roles, bot, levels)
    qual = None
    try:
        import drv_qual_04
        qual = drv_qual_04.context(roles, bot, IDS)
    except Exception as exc:
        log.error("Qualifiche sospese: %s", exc if isinstance(exc, ValueError) else type(exc).__name__)
    changed = skipped = 0
    for row in members:
        path = prefix + row["user_id"]
        member = api("GET", path)
        label = f"DRV-{row['drv_id']:06d}"
        if member is None or member["user"].get("bot"):
            log.warning("%s assente o bot", label)
            skipped += 1
            continue
        if str(member["user"]["id"]) != row["user_id"]:
            raise StopSync("Account inatteso")
        level = row["level"]
        if not 1 <= level <= 10:
            raise StopSync("Grado fuori intervallo")
        desired = IDS[level-1]
        held = set(member["roles"]).intersection(IDS)
        changes = [] if desired in held else [("PUT", desired)]
        changes.extend(("DELETE", old) for old in sorted(held-{desired}))
        if changes or not write:
            log.info("%s %s XP %s | %s | %s", "SYNC" if write else "PROVA",
                     label, row["xp"], levels[level-1][1], changes or "allineato")
        if write:
            for method, rid in changes:
                api(method, path+"/roles/"+rid)
                changed += 1
        if qual is not None:
            try:
                drv_qual_04.member(qual, api, path, row, member["roles"], write)
            except Exception as exc:
                log.error("Qualifiche %s: %s", label, exc if isinstance(exc, ValueError) else type(exc).__name__)
    log.info("Discord XP account %d, modifiche eseguite %d, esclusi %d", len(members), changed, skipped)


def discord(write=False):
    import requests
    from database.db import Database
    from xp.levels import LEVEL_THRESHOLDS
    if os.environ["DISCORD_GUILD_ID"].strip() != GUILD:
        raise StopSync("Server Discord inatteso")
    if tuple(os.getenv("DISCORD_XP_ROLE_IDS", ",".join(IDS)).split(",")) != IDS:
        raise StopSync("DISCORD_XP_ROLE_IDS diverso dagli ID verificati")
    members = accounts(Database(), "discord")
    with requests.Session() as session:
        session.headers["Authorization"] = "Bot " + os.environ["DISCORD_BOT_TOKEN"].strip()

        def api(method, path):
            if not write and method != "GET":
                raise StopSync("Sola lettura")
            for attempt in range(2):
                response = session.request(method, "https://discord.com/api/v10"+path,
                                           timeout=12, allow_redirects=False)
                if response.status_code == 429 and not attempt:
                    delay = float(response.json()["retry_after"])
                    if 0 <= delay <= 60:
                        time.sleep(delay+0.25)
                        continue
                if method == "GET" and response.status_code == 200:
                    return response.json()
                if method == "GET" and response.status_code == 404 and response.json().get("code") == 10007:
                    return None
                if method != "GET" and response.status_code == 204:
                    return None
                raise StopSync(f"{method} HTTP {response.status_code}")
        sync(api, members, LEVEL_THRESHOLDS, write)


def start_discord(ready):
    def worker():
        while ready.wait():
            try:
                discord(write=True)
            except Exception as exc:
                log.error("RoleSync sospeso per questo ciclo: %s",
                          str(exc) if isinstance(exc, StopSync) else type(exc).__name__)
            time.sleep(300)
    threading.Thread(target=worker, daemon=True, name="drv-discord-roles").start()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if sys.argv[1:] == ["discord"]:
        discord()
    elif sys.argv[1:] == ["fluxer"]:
        from database.db import Database
        from xp.levels import level_name_for_xp
        for row in fluxer_users(Database(), os.environ.get("FLUXER_BOT_GUILD_ID") or os.environ["FLUXER_GUILD_ID"]):
            print(f"DRV-{row['drv_id']:06d}", row["xp"], level_name_for_xp(row["xp"]))
    else:
        sys.exit("Uso: drv_roles.py discord|fluxer")
