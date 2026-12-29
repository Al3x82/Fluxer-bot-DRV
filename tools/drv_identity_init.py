SCHEMA = """
CREATE TABLE drv_members (
 drv_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 display_name text,
 created_at timestamptz NOT NULL DEFAULT now(),
 merged_into bigint REFERENCES drv_members(drv_id),
 CHECK (merged_into IS NULL OR merged_into <> drv_id)
);
CREATE TABLE drv_identities (
 provider text NOT NULL CHECK (provider IN ('discord','fluxer','steam','reforger','teamspeak')),
 account_id text NOT NULL CHECK (btrim(account_id)<>''),
 drv_id bigint NOT NULL REFERENCES drv_members(drv_id),
 nickname text,
 origin text NOT NULL,
 verified_at timestamptz,
 PRIMARY KEY (provider,account_id)
);
CREATE UNIQUE INDEX drv_one_chat_per_provider ON drv_identities(drv_id,provider)
 WHERE provider IN ('discord','fluxer');
CREATE TABLE drv_legacy_links (
 external_id text PRIMARY KEY,
 drv_id bigint NOT NULL REFERENCES drv_members(drv_id),
 linked_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX drv_legacy_owner ON drv_legacy_links(drv_id);
CREATE TABLE drv_identity_audit (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 drv_id bigint REFERENCES drv_members(drv_id),
 actor text NOT NULL, action text NOT NULL,
 detail jsonb NOT NULL DEFAULT '{}',
 created_at timestamptz NOT NULL DEFAULT now()
);
"""

import argparse
import sys
import psycopg
from database.db import Database

TABLES = ['drv_members','drv_identities','drv_legacy_links','drv_identity_audit']

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def run(c, mode):
    if mode=='verify':
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
    c.execute("SET LOCAL search_path = pg_catalog, public")
    c.execute("SET LOCAL lock_timeout = '2s'")
    c.execute("SET LOCAL statement_timeout = '15s'")
    def rows(sql):
        return [tuple(x.values()) for x in c.execute(sql)]
    def val(sql):
        return rows(sql)[0][0]
    if mode!='verify':
        require(val('SELECT pg_try_advisory_xact_lock(42601177)'), 'Altra migrazione in corso')
        c.execute('LOCK TABLE public.fluxer_player_links, public.drv_roster_messages IN SHARE MODE')
    existing=[t for t in TABLES if val(f"SELECT to_regclass('public.{t}') IS NOT NULL")]
    require(not existing or existing==TABLES,'Schema parziale: controllare le tabelle DRV')
    require(mode!='verify' or existing,'Anagrafica assente')
    links=rows('SELECT fluxer_user_id,server,external_id FROM public.fluxer_player_links')
    roster=rows("SELECT guild_id,user_id FROM public.drv_roster_messages WHERE status='active' AND message_id IS NOT NULL")
    users={u for u,s,k in links}
    require(len(users)==6 and len(links)==7 and len(roster)==6 and
            {u for g,u in roster}==users and len({g for g,u in roster})==1,
            'Roster o collegamenti cambiati: ripetere il censimento')
    require(all(u and u.isascii() and u.isdecimal() and int(u)>0 for u in users)
            and len({(u,s) for u,s,k in links})==7 and len({k for u,s,k in links})==7
            and sorted(s for u,s,k in links)==['ARMA3']*6+['REFORGER']
            and all(k.startswith(s.lower()+':') and k.partition(':')[2].strip() for u,s,k in links),
            'Identità incoerenti')
    require(val("""SELECT count(*) FROM public.players JOIN public.fluxer_player_links USING(external_id)""")==7,
            'Identità di gioco mancante')
    if not existing:
        # Qualifica esplicitamente le relazioni create in public.
        c.execute("SET LOCAL search_path = public, pg_catalog")
        c.execute(SCHEMA)
        for uid in sorted(users,key=int):
            mid=val("INSERT INTO public.drv_members DEFAULT VALUES RETURNING drv_id")
            c.execute("""INSERT INTO public.drv_identities(provider,account_id,drv_id,origin)
                      VALUES ('fluxer',%s,%s,'fluxer_player_links')""",(uid,mid))
            c.execute("""INSERT INTO public.drv_legacy_links(external_id,drv_id)
                      SELECT external_id,%s FROM public.fluxer_player_links WHERE fluxer_user_id=%s""",(mid,uid))
            c.execute("""INSERT INTO public.drv_identity_audit(drv_id,actor,action,detail)
                      VALUES (%s,'drv_identity_init','import_fluxer',
                      jsonb_build_object('fluxer_id',%s::text,'links',
                      (SELECT jsonb_agg(external_id ORDER BY external_id) FROM public.drv_legacy_links WHERE drv_id=%s)))""",(mid,uid,mid))
    else:
        print("Anagrafica esistente: controllo senza nuovi inserimenti")
    actual=rows("""SELECT i.account_id,l.external_id FROM public.drv_identities i
        JOIN public.drv_legacy_links l USING(drv_id) WHERE i.provider='fluxer'""")
    require(sorted(actual)==sorted((u,k) for u,s,k in links),'Abbinamenti diversi dalla sorgente')
    require(val('SELECT count(*) FROM public.drv_members')==6 and
            val("SELECT count(DISTINCT drv_id) FROM public.drv_identities WHERE provider='fluxer'")==6 and
            val('SELECT count(*) FROM public.drv_legacy_links')==7 and
            val("SELECT count(DISTINCT drv_id) FROM public.drv_identity_audit WHERE action='import_fluxer'")==6,
            'Conteggi diversi dal piano iniziale')
    for mid,n,xp in rows("""SELECT drv_id,count(*),sum(xp) FROM public.drv_legacy_links
              JOIN public.players USING(external_id) GROUP BY drv_id ORDER BY drv_id"""):
        print(f"DRV-{mid:06d} | collegamenti {n} | XP storici {xp}")
    print('Verifica iniziale OK: 6 membri, 6 account Fluxer, 7 collegamenti storici')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['rehearse','apply','verify'])
    mode=parser.parse_args().mode
    with Database().connection() as c:
        run(c,mode)
        if mode=='apply':
            c.commit()
            print('COMMIT OK')
        else:
            c.rollback()
            print('Nessuna modifica permanente')
if __name__=='__main__':
    try:
        main()
    except ValueError as exc:
        sys.exit(str(exc))
    except psycopg.Error as exc:
        sys.exit(f"PostgreSQL {type(exc).__name__} SQLSTATE {exc.sqlstate}. Verificare con verify prima di riprovare.")
