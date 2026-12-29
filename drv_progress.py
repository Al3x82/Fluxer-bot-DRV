"""Lettura della progressione per DRV ID. Nessuna scrittura."""
import logging
import os
from pathlib import Path
from collections import defaultdict
import yaml
from fluxer.players import safe_text
from xp.levels import level_name_for_xp, LEVEL_THRESHOLDS

COMMANDS={'xp','rank','leaderboard','top'}

def settings():
    cfg=(yaml.safe_load(Path(os.getenv('DRV_CONFIG','config/config.yml')).read_text(encoding='utf8')) or {}).get('xp') or {}
    return (int(cfg.get('daily_cap',250)),str(cfg.get('daily_cap_timezone','Europe/Rome')),
            max(60,int(cfg.get('game_interval_minutes',30))*60),int(cfg.get('game_interval_xp',10)))

def snapshot(c,timezone):
    c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    c.execute("SET LOCAL statement_timeout='5s'")
    rows=c.execute("""SELECT m.drv_id,m.display_name,coalesce(x.remainder,0) AS rest
        FROM public.drv_members m LEFT JOIN public.drv_xp_clock x USING(drv_id)
        WHERE m.merged_into IS NULL""").fetchall()
    people={r['drv_id']:dict(r,games=defaultdict(int),today=0,xp=0) for r in rows}
    keys={}
    for r in c.execute("""SELECT l.drv_id,l.external_id,p.xp FROM public.drv_legacy_links l
                           LEFT JOIN public.players p USING(external_id)"""):
        if r['drv_id'] not in people or r['xp'] is None:
            raise ValueError('Link DRV non risolto')
        m=people[r['drv_id']]
        keys[r['external_id']]=m
        m['games'][r['external_id'].split(':',1)[0]]+=int(r['xp'])
        m['xp']+=int(r['xp'])
    for r in c.execute("""SELECT external_id,sum(amount) AS positive FROM public.xp_transactions
        WHERE amount>0 AND (created_at AT TIME ZONE %s)::date=(now() AT TIME ZONE %s)::date
        GROUP BY external_id""",(timezone,timezone)):
        if r['external_id'] in keys:
            keys[r['external_id']]['today']+=int(r['positive'])
    for r in c.execute("""SELECT drv_id,sum(amount) AS bonus,
              coalesce(sum(amount) FILTER (WHERE amount>0 AND
              (created_at AT TIME ZONE %s)::date=(now() AT TIME ZONE %s)::date),0) AS daily
              FROM public.drv_admin_xp GROUP BY drv_id""",(timezone,timezone)):
        if r['drv_id'] in people:
            m=people[r['drv_id']]
            m['bonus']=int(r['bonus'])
            m['xp']+=m['bonus']
            m['today']+=int(r['daily'])
    return people

def ranking(people,game=None):
    rows=[(m['xp'] if not game else m['games'][game],n) for n,m in people.items() if not game or game in m['games']]
    last=None
    for i,(score,n) in enumerate(sorted(rows,key=lambda x:(-x[0],x[1])),1):
        if score!=last:
            rank=i
        yield rank,n,score
        last=score

def name(m):
    return safe_text(m['display_name'] or 'Nome da assegnare')[:56]

def board(people,args):
    args=[x.lower() for x in args]
    game=args.pop(0) if args and args[0] in ('arma3','reforger') else None
    if len(args)>1 or (args and args[0] not in {str(n) for n in range(1,26)}):
        return "Uso: .top [arma3|reforger] [1-25]"
    limit=int(args[0]) if args else 10
    lines=['🏆 **Classifica DRV · '+({'arma3':'Arma 3','reforger':'Reforger'}.get(game,'Tutti i giochi'))+'**']
    for rank,n,score in list(ranking(people,game))[:limit]:
        line=f"#{rank} · {name(people[n])} · `{score} XP`"
        if len('\n'.join(lines+[line]).encode('utf-16-le'))>3900:
            lines.append('… limite del messaggio')
            break
        lines.append(line)
    return '\n'.join(lines) if len(lines)>1 else 'Nessun profilo disponibile.'

def profile(people,n,command,config):
    if n not in people:
        return 'Account senza profilo DRV. Contatta lo staff o collega il profilo esistente.'
    cap,_,interval,gain=config
    m=people[n]
    pos=next(i for i,k,_ in ranking(people) if k==n)
    lines=[f"🪪 **DRV-{n:06d} · {name(m)}**",
           f"🏅 {level_name_for_xp(m['xp'])} · {m['xp']} XP · #{pos} su {len(people)}"]
    if command=='rank':
        return '\n'.join(lines)
    for game,title in [('arma3','Arma 3'),('reforger','Reforger')]:
        if game in m['games']:
            lines.append(f"• {title} · {m['games'][game]} XP")
    if m.get('bonus'):
        lines.append(f"• XP amministrativi: {m['bonus']:+d}")
    lines.append(f"📅 Oggi +{m['today']} XP · "+(f"disponibili da gioco {max(0,cap-m['today'])}/{cap}" if cap>0 else "senza limite"))
    rest=int(m['rest'])
    if m['games']:
        lines.append(f"⏱️ Presenza accumulata: {rest//60}:{rest%60:02d} / {interval//60} min · {gain} XP per intervallo")
    for _,title,threshold in LEVEL_THRESHOLDS:
        if threshold>m['xp']:
            lines.append(f"Prossimo grado: {title} · mancano {threshold-m['xp']} XP")
            break
    return '\n'.join(lines)

def reply(db,provider,uid,command,args):
    try:
        config=settings()
        with db.connection() as c:
            people=snapshot(c,config[1])
            if command in ('leaderboard','top'):
                return board(people,args)
            row=c.execute("SELECT drv_id FROM public.drv_identities WHERE provider=%s AND account_id=%s",(provider,str(uid))).fetchone()
            return profile(people,row['drv_id'] if row else None,command,config)
    except Exception as exc:
        logging.warning("Progressione DRV: %s",type(exc).__name__)
        return 'Progressione DRV non disponibile. Verificare audit e configurazione.'

if __name__=='__main__':
    from database.db import Database
    conf=settings()
    with Database().connection() as c:
        people=snapshot(c,conf[1])
        print('Configurazione',conf)
        print(board(people,['25']))
        print('XP profili',sum(m['xp'] for m in people.values()))
        row=c.execute("""SELECT (SELECT sum(xp) FROM public.players) AS saldo,
          (SELECT sum(amount) FROM public.xp_transactions) AS registro,
          (SELECT count(*) FROM public.drv_xp_clock) AS orologi""").fetchone()
        print(dict(row))
        if row['saldo']!=row['registro']:
            raise SystemExit('Saldi discordanti')
        for n in people:
            print(profile(people,n,'xp',conf))
        print('Controllo in sola lettura OK')
