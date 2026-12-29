"""DRV Identity 0.1. Solo simulazione. Nessuna istruzione DDL viene eseguita."""
from collections import Counter, defaultdict
import argparse

# Proposta PostgreSQL. Non eseguire prima della revisione dei risultati.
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
 external_id text PRIMARY KEY REFERENCES players(external_id),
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

def plan(players, links, roster, ledger, guild=None):
    owners = defaultdict(set)
    accounts = defaultdict(list)
    active = defaultdict(set)
    statuses = Counter()
    issues = Counter()
    for uid, server, key in links:
        owners[key].add(uid)
        accounts[uid].append((server,key))
    for group,uid,status,mid in roster:
        if guild and group != guild:
            continue
        statuses[status] += 1
        if status == 'active' and mid:
            active[uid].add(group)
    def valid(uid):
        return isinstance(uid,str) and uid.isascii() and uid.isdecimal() and int(uid)>0
    accepted = {}
    for uid,items in accounts.items():
        bad = not valid(uid)
        if bad:
            issues['ID Fluxer non valido'] += 1
        if len(set(s for s,k in items)) != len(items):
            issues['piattaforma duplicata'] += 1
            bad = True
        for server,key in items:
            if key not in players or len(owners[key])!=1 or server not in ('ARMA3','REFORGER') or not key.startswith(server.lower()+':') or not key.partition(':')[2].strip():
                issues['link incoerente'] += 1
                bad = True
        if not bad:
            accepted[uid]=items
    extra=set(active)-set(accounts)
    candidates={u for u in extra if valid(u) and len(active[u])==1}
    orphan=set(players)-set(owners)
    covered={key for items in accepted.values() for _,key in items}
    pending=set(players)-covered-orphan
    def totals(keys):
        return len(keys),sum(players[k] for k in keys)
    mismatch=sum(players.get(k,0)!=ledger.get(k,0) for k in set(players)|set(ledger))
    return dict(profili_da_link=len(accepted),con_due_giochi=sum(len(v)==2 for v in accepted.values()),
                roster_stati_righe=dict(statuses),roster_attivi_distinti=len(active),
                roster_anche_collegati=len(set(active)&set(accounts)),
                solo_roster_da_confermare=len(candidates),solo_roster_ambigui=len(extra-candidates),
                profili_link_in_revisione=len(accounts)-len(accepted),anomalie=dict(issues),
                collegati=totals(covered),senza_link=totals(orphan),sospesi=totals(pending),
                totale=totals(players),saldo_transazioni=sum(ledger.values()),
                saldi_individuali_diversi=mismatch,chiavi_transazioni_senza_player=len(set(ledger)-set(players)))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run',action='store_true',required=True)
    parser.add_argument('--guild',help='Limita solo il roster alla community Fluxer indicata')
    args=parser.parse_args()
    from database.db import Database
    with Database().connection() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        conn.execute("SET LOCAL statement_timeout = '15s'")
        def rows(sql):
            return [tuple(r.values()) for r in conn.execute(sql)]
        players=dict(rows("SELECT external_id,xp FROM public.players"))
        links=rows("SELECT fluxer_user_id,server,external_id FROM public.fluxer_player_links")
        roster=rows("SELECT guild_id,user_id,status,message_id FROM public.drv_roster_messages")
        ledger=dict(rows("SELECT external_id,sum(amount) FROM public.xp_transactions GROUP BY external_id"))
        existing=rows("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename IN ('drv_members','drv_identities','drv_legacy_links','drv_identity_audit')")
        conn.rollback()
    print("DRV | SIMULAZIONE IN SOLA LETTURA | coppie = (identità, XP)")
    if existing:
        print("ATTENZIONE: tabelle già presenti",existing,". Stima lorda, non incrementale.")
    print("Community nel roster:", len({r[0] for r in roster}))
    for k,v in plan(players,links,roster,ledger,args.guild).items():
        print(k, v)
    print("Nessuna scrittura. Discord non censito. Nessuna fusione per nickname.")

if __name__=="__main__":
    main()
