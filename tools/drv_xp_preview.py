"""DRV XP 0.4 - diagnosi senza scritture, bot o API esterne."""
from collections import Counter,defaultdict
from hashlib import sha256
from pathlib import Path
import os, math

def overlap(periods):
    events=Counter()
    for start,end in periods:
        if end>start:
            events[start]+=1
            events[end]-=1
    prev=None
    count=seconds=0
    for t in sorted(events):
        if count>1:
            seconds+=(t-prev).total_seconds()
        count+=events[t]
        prev=t
    return int(seconds)

def main():
    import yaml
    from database.db import Database
    from psycopg.rows import tuple_row
    from xp.levels import level_name_for_xp
    refs={'database/db.py':'518d055de646cffd77d40a69d37f5ecac621e43dabd779e3eb6820fc758997ea',
          'fluxer/community_store.py':'d9c10b57c12e2b360bb60533abb3c294cfc5f313f13d1926f828a2e0f60deb73'}
    for path,h in refs.items():
        print(path,'identico alla copia analizzata' if sha256(Path(path).read_bytes()).hexdigest()==h else 'versione differente')
    path=Path(os.getenv('DRV_CONFIG','config/config.yml'))
    cfg=(yaml.safe_load(path.read_text(encoding='utf8')) or {}).get('xp') or {}
    cap=int(cfg.get('daily_cap',250))
    tz=str(cfg.get('daily_cap_timezone','Europe/Rome'))
    mins=int(cfg.get('game_interval_minutes',30))
    gain=int(cfg.get('game_interval_xp',10))
    tick=max(1,int(os.getenv('CHECK_INTERVAL',30)))
    print('Config',path,'XP attivi',cfg.get('enabled',True),'cap',cap,'zona',tz)
    print('XP',gain,'ogni',mins,'min | ciclo',tick,'credito',cfg.get('session_max_credit_seconds',tick),'gap',cfg.get('session_max_gap_seconds',tick*3))
    if gain>0:
        print('Ore di gioco per raggiungere 400 XP da zero:',math.ceil(400/gain)*mins/60)
    with Database().connection() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        c.execute("SET LOCAL statement_timeout='15s'")
        def rows(q,*args):
            with c.cursor(row_factory=tuple_row) as cur:
                cur.execute(q, args)
                return cur.fetchall()
        members=rows("""SELECT m.drv_id,f.account_id,d.account_id FROM public.drv_members m
            LEFT JOIN public.drv_identities f ON f.drv_id=m.drv_id AND f.provider='fluxer'
            LEFT JOIN public.drv_identities d ON d.drv_id=m.drv_id AND d.provider='discord'
            WHERE m.merged_into IS NULL ORDER BY m.drv_id""")
        links=rows('SELECT drv_id,external_id FROM public.drv_legacy_links')
        old=rows('SELECT fluxer_user_id,external_id FROM public.fluxer_player_links')
        points=dict(rows('SELECT external_id,xp FROM public.players'))
        tx=rows('''SELECT external_id,(created_at AT TIME ZONE %s)::date,
           sum(amount) AS saldo,sum(greatest(amount,0)) AS positivi FROM public.xp_transactions GROUP BY 1,2''',tz)
        today=rows('SELECT (now() AT TIME ZONE %s)::date',tz)[0][0]
        sessions=rows("""SELECT l.drv_id,g.started_at,g.last_seen_at,g.ended_at IS NULL,
            g.active_seconds,g.awarded_intervals FROM public.game_sessions g
            JOIN public.drv_legacy_links l USING(external_id)""")
        c.rollback()
    ledger=Counter()
    days=defaultdict(Counter)
    owner={k:n for n,k in links}
    for k,date,total,positive in tx:
        ledger[k]+=int(total)
        if k in owner:
            days[owner[k]][date]+=int(positive)
    windows=defaultdict(list)
    opened=Counter()
    pending=Counter()
    for n,start,end,active,seconds,awarded in sessions:
        windows[n].append((start,end))
        if active:
            opened[n]+=1
            if mins>0:
                pending[n]+=max(0,seconds//(mins*60)-awarded)
    print('Saldo globale',sum(points.values()),'registro',sum(ledger.values()),'saldi discordanti',sum(points.get(k,0)!=ledger[k] for k in set(points)|set(ledger)))
    print('Giorno',today,'| stime retrospettive sui collegamenti attuali')
    for n,f,d in members:
        keys={k for k in owner if owner[k]==n}
        before={k for x,k in old if x==f}
        value=sum(points.get(k,0) for k in keys)
        prior=sum(points.get(k,0) for k in before)
        daily=days[n]
        chats='+'.join(name for name,v in [('F',f),('D',d)] if v) or '-'
        print(f"DRV-{n:06d} {chats} | vecchi XP {prior if f else '-'} → {value} ({level_name_for_xp(value)}) | oggi +{daily[today]} | max +{max(daily.values())} | giorni >400 {sum(x>400 for x in daily.values())} | sovrapposizione {overlap(windows[n])}s | aperte {opened[n]} | intervalli da verificare {pending[n]} | vecchi link mancanti {len(before-keys)}")
    print('Identità senza membro attivo:',sum(n not in {m[0] for m in members} for n,k in links),
          'Link senza giocatore:',len(set(owner)-set(points)))
    print('Sola lettura. Sovrapposizione delle finestre osservate, non prova di accrediti doppi.')

if __name__=='__main__':
    main()
