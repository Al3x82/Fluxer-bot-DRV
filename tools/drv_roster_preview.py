"""Anteprima locale DRV. Nessuna chiamata alle API di chat."""
import os
from collections import defaultdict, Counter
from pathlib import Path
import yaml
from xp.levels import level_name_for_xp

def preview(data):
    members,accounts,links,players,old,cards,awards,sessions=data
    chats=defaultdict(dict)
    for n,p,u in accounts:
        chats[n][p]=u
    active={n for n,_ in members}
    lookup={u:n for n,p,u in accounts if p=='fluxer' and n in active}
    games=defaultdict(set)
    legacy=defaultdict(set)
    for n,k in links:
        games[n].add(k)
    for u,k in old:
        legacy[u].add(k)
    points=dict(players)
    seconds=dict(sessions)
    messages={u:(mid,status) for u,mid,status in cards}
    badges=Counter(u for u, in awards)
    totals=Counter()
    def xp(keys):
        return sum(points.get(k,0) for k in keys)
    for n,name in members:
        f=chats[n].get('fluxer')
        d=chats[n].get('discord')
        mid,state=messages.get(f,(None,None))
        action='RIUSA' if state=='active' and mid else 'VERIFICA' if state else 'NUOVA'
        totals[action]+=1
        totals['solo Discord']+=int(bool(d and not f))
        value=xp(games[n])
        former=xp(legacy[f])
        elapsed=sum(seconds.get(k,0) for k in games[n])
        account=' + '.join(x for x,y in [('Fluxer',f),('Discord',d)] if y) or 'senza chat'
        print(f"DRV-{n:06d} · {' '.join((name or '—').split())} · {account} · Fluxer {action}")
        print(f"  XP da vecchi link {former if f else '—'} → DRV {value} · {level_name_for_xp(value)} · {len(games[n])} identità · {elapsed//3600}h {elapsed%3600//60:02d}m · {badges[f]} riconoscimenti")
        totals['variazioni grado teorico']+=int(bool(f and level_name_for_xp(former)!=level_name_for_xp(value)))
        totals['link precedenti non allineati']+=len(legacy[f]-games[n])
    totals['schede senza corrispondenza']=len(set(messages)-set(lookup))
    totals['riconoscimenti senza corrispondenza']=sum(badges[u] for u in set(badges)-set(lookup))
    totals['link senza membro attivo']=sum(n not in active for n,k in links)+sum(u not in lookup for u,k in old)
    totals['identità senza giocatore']=sum(k not in points for n,k in links)
    print("Membri attivi",len(members),"· schede Fluxer rilevate",len(cards))
    for k,v in totals.items():
        print(k,v)
    print("Qualifiche e ruoli effettivi non interrogati. Nessun messaggio inviato o modificato.")
    return totals

def main():
    from database.db import Database
    cfg=yaml.safe_load(Path(os.getenv('DRV_CONFIG','config/config.yml')).read_text(encoding='utf8'))
    channel=str(cfg['community']['roster']['channel_id'])
    guild=os.getenv('FLUXER_BOT_GUILD_ID') or os.getenv('FLUXER_GUILD_ID')
    if not guild or not guild.isdecimal() or not channel.isdecimal():
        raise SystemExit('Verificare configurazione community e canale roster')
    with Database().connection() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        c.execute("SET LOCAL statement_timeout='10s'")
        def rows(q,*args):
            return [tuple(r.values()) for r in c.execute(q,args)]
        data=[
            rows('SELECT drv_id,display_name FROM public.drv_members WHERE merged_into IS NULL ORDER BY drv_id'),
            rows("SELECT drv_id,provider,account_id FROM public.drv_identities WHERE provider IN ('discord','fluxer')"),
            rows('SELECT drv_id,external_id FROM public.drv_legacy_links'),
            rows('SELECT external_id,xp FROM public.players'),
            rows('SELECT fluxer_user_id,external_id FROM public.fluxer_player_links'),
            rows('SELECT user_id,message_id,status FROM public.drv_roster_messages WHERE guild_id=%s AND channel_id=%s',guild,channel),
            rows('SELECT user_id FROM public.drv_roster_awards WHERE guild_id=%s',guild),
            rows('SELECT external_id,sum(active_seconds)::bigint FROM public.game_sessions GROUP BY external_id')]
        c.rollback()
    preview(data)
if __name__=='__main__':
    main()
