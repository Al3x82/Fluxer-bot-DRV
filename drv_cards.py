"""Schede DRV condivise. Nessuna cancellazione automatica."""
from drv_site import SITE
from collections import defaultdict
import hashlib
import json
from fluxer.players import safe_text
from xp.levels import level_name_for_xp

DDL="""
CREATE TABLE IF NOT EXISTS public.drv_card_feed (
 guild text NOT NULL, drv_id bigint NOT NULL REFERENCES public.drv_members(drv_id),
 payload jsonb NOT NULL, digest text NOT NULL, PRIMARY KEY(guild,drv_id));
CREATE TABLE IF NOT EXISTS public.drv_card_delivery (
 platform text NOT NULL, guild text NOT NULL, channel text NOT NULL,
 drv_id bigint NOT NULL REFERENCES public.drv_members(drv_id),
 message_id text, digest text,
 PRIMARY KEY(platform,guild,channel,drv_id), UNIQUE(platform,channel,message_id));
"""

def members(c,guild):
    people={r['drv_id']:dict(r,games=[],awards=[]) for r in c.execute("""
        SELECT m.drv_id,m.display_name,i.account_id AS fx FROM drv_members m
        LEFT JOIN drv_identities i ON i.drv_id=m.drv_id AND i.provider='fluxer'
        WHERE m.merged_into IS NULL ORDER BY m.drv_id""")}
    for r in c.execute("""SELECT l.drv_id,l.external_id,p.display_name,p.xp,coalesce(t.sec,0) AS sec
        FROM drv_legacy_links l LEFT JOIN players p USING(external_id)
        LEFT JOIN (SELECT external_id,sum(active_seconds) sec FROM game_sessions GROUP BY external_id) t USING(external_id)
        ORDER BY l.external_id"""):
        if r['drv_id'] in people:
            if r['xp'] is None:
                raise ValueError('Scheda di gioco mancante')
            people[r['drv_id']]['games'].append(r)
    for r in c.execute("""SELECT drv_id,qualification FROM public.drv_qualifications
            WHERE guild=%s ORDER BY drv_id,qualification""",(guild,)):
        if r["drv_id"] in people:
            people[r["drv_id"]].setdefault("qualifications",[]).append(r["qualification"])
    by_fx={m['fx']:m for m in people.values() if m['fx']}
    for r in c.execute("""SELECT e.*,a.user_id FROM drv_roster_awards a
        JOIN drv_roster_events e USING(guild_id,code) WHERE a.guild_id=%s ORDER BY a.awarded_at,e.code""",(guild,)):
        if r['user_id'] in by_fx:
            by_fx[r['user_id']]['awards'].append(r)
    for r in c.execute("SELECT drv_id,sum(amount) AS bonus FROM public.drv_admin_xp GROUP BY drv_id"):
        if r['drv_id'] in people:
            people[r['drv_id']]['bonus']=int(r['bonus'])
    for m in people.values():
        m['xp']=m.get('bonus',0)+sum(int(x['xp']) for x in m['games'])
    for m in people.values():
        m['rank']=1+sum(x['xp']>m['xp'] for x in people.values())
    return people


def qualification_reply(db, guild, uid, args):
    import os
    import re
    from pathlib import Path
    if not guild or guild != SITE["fluxer_guild"]:
        return "Verificare DRV_ROSTER_SOURCE_GUILD."
    tokens=[x.casefold() for x in args]
    usage="Uso: .qualifiche | .qualifiche lista | .qualifiche profilo DRV-000001"
    if tokens==["lista"]:
        import yaml
        cfg=yaml.safe_load(Path(os.getenv("DRV_CONFIG","config/config.yml")).read_text(encoding="utf-8"))
        names=cfg["community"]["war_room"]["qualification_role_ids"]
        return "**Qualifiche DRV**\n"+"\n".join("• "+safe_text(x) for x in names)
    if tokens in ([],["profilo"]):
        n=None
    elif len(tokens)==2 and tokens[0]=="profilo" and re.fullmatch(r"drv-[0-9]{1,18}",tokens[1]):
        n=int(tokens[1][4:])
    else:
        return usage
    with db.connection() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        c.execute("SET LOCAL statement_timeout='5s'")
        if n is None:
            row=c.execute("""SELECT m.drv_id FROM public.drv_members m JOIN public.drv_identities i USING(drv_id)
                WHERE m.merged_into IS NULL AND i.provider='discord' AND i.account_id=%s""",(str(uid),)).fetchone()
        else:
            row=c.execute("SELECT drv_id FROM public.drv_members WHERE merged_into IS NULL AND drv_id=%s",(n,)).fetchone()
        if not row:
            return "Account Discord non collegato." if n is None else "Profilo DRV assente o accorpato."
        n=row["drv_id"]
        rows=c.execute("""SELECT qualification FROM public.drv_qualifications
            WHERE guild=%s AND drv_id=%s ORDER BY qualification""",(guild,n))
        return f"**Qualifiche · DRV-{n:06d}**\n"+("\n".join("• "+safe_text(x["qualification"]) for x in rows) or "Nessuna.")

def render(m,qualifications=None):
    """Scheda compatta condivisa. Un riepilogo e un solo embed."""
    from urllib.parse import quote, urlsplit

    def units(s):
        return len(s.encode('utf-16-le'))//2

    def pack(items,limit,sep='  ·  '):
        items=list(items)
        for k in range(len(items),-1,-1):
            rest=[f'… +{len(items)-k}'] if k<len(items) else []
            text=sep.join(items[:k]+rest)
            if units(text)<=limit:
                return text
        return '—'

    def label(value):
        return safe_text(value).replace('[','\\[').replace(']','\\]')

    def url(a):
        s=a.get('sticker_url') or ''
        try:
            u=urlsplit(s)
            if u.scheme=='https' and u.hostname and not u.username and not u.password and len(s)<=1500:
                return quote(s,safe=":/?#%&=+,-._~")
        except ValueError:
            pass
        return ''

    if qualifications is None:
        qualifications=m.get('qualifications',[])
    xp=m['xp']
    minutes=sum(int(x['sec']) for x in m['games'])//60
    awards=m['awards']
    name=label(m['display_name'] or 'Nome da assegnare')
    grade=label(level_name_for_xp(xp))
    lines=[f"### 🍺 {name}  ·  `DRV-{m['drv_id']:06d}`  ·  🏆 #{m['rank']}",
           f"🏅 **{grade}**  ·  **{xp} XP**  ·  ⏱️ {minutes//60}h {minutes%60:02d}m"]
    if m.get('bonus'):
        lines[-1]+=f"  ·  Staff {m['bonus']:+d} XP"
    if qualifications:
        lines.append('🎖️ '+pack([label(q) for q in qualifications],1200))
    games=defaultdict(list)
    counts=defaultdict(int)
    titles={'arma3':'Arma 3','reforger':'Reforger','community':'Community'}
    for g in m['games']:
        key=g['external_id'].split(':',1)[0].lower()
        games[key].append(f"{label(g['display_name'])} · {g['xp']} XP")
    for a in awards:
        if a['kind']=='mission':
            counts[a['game'].lower()]+=1
    total=sum(counts.values())
    fields=[]
    for key in ('arma3','reforger'):
        if games[key]:
            fields.append(dict(name=titles[key],value=pack(games[key],650,'\n'),inline=True))
    other=[item for key,items in games.items() if key not in ('arma3','reforger') for item in items]
    if other:
        fields.append(dict(name='Altri giochi',value=pack(other,650,'\n'),inline=True))
    if not fields:
        fields.append(dict(name='Giochi',value='Nessuna identità collegata',inline=True))
    parts=[f"{titles.get(key,'Altro')} {v}" for key,v in counts.items() if v]
    if m.get('fx') or awards:
        lines[1]+=f'  ·  🎯 {total} missioni' if total!=1 else '  ·  🎯 1 missione'
        if parts:
            fields.append(dict(name='Missioni',value=pack(parts,400),inline=True))
    badges=[]
    latest=awards[-10:][::-1]
    thumb=next((url(a) for a in latest if url(a)),None)
    for a in latest:
        title=label(a['title']) or 'Distintivo'
        sticker=url(a)
        if sticker and units(title)+len(sticker)<240:
            title=f'[{title}]({sticker})'
        badges.append(('🎯 ' if a['kind']=='mission' else '🏵️ ')+title+' · '+label(a['game']))
    if badges:
        fields.append(dict(name=f"Distintivi · {len(awards)}",value=pack(badges,1000),inline=False))
    embed=dict(color=0xC2A533,fields=fields)
    if thumb:
        embed['thumbnail']={'url':thumb}
    lines.insert(0, "\u200b\n──────────────────────────────")
    return dict(content='\n'.join(lines),embeds=[embed],allowed_mentions={'parse':[]})

def save_feed(db,guild,n,payload):
    raw=json.dumps(payload,sort_keys=True)
    digest=hashlib.sha256(raw.encode()).hexdigest()
    with db.connection() as c:
        c.execute("""INSERT INTO drv_card_feed VALUES (%s,%s,%s::jsonb,%s)
          ON CONFLICT(guild,drv_id) DO UPDATE SET payload=excluded.payload,digest=excluded.digest
          WHERE drv_card_feed.digest<>excluded.digest""",(guild,n,raw,digest))
        c.commit()

def deliver(db,key,payload,send,existing=None,digest=None):
    where=" WHERE platform=%s AND guild=%s AND channel=%s AND drv_id=%s"
    with db.connection() as c:
        if existing:
            c.execute("""INSERT INTO drv_card_delivery(platform,guild,channel,drv_id,message_id)
              VALUES(%s,%s,%s,%s,%s) ON CONFLICT(platform,guild,channel,drv_id) DO NOTHING""",(*key,existing))
        row=c.execute("SELECT message_id,digest FROM drv_card_delivery"+where,key).fetchone()
        if row:
            mid=row['message_id']
            if not mid:
                return 'pending'
            if existing and existing!=mid:
                raise ValueError('ID messaggio in conflitto')
            if digest and digest==row['digest']:
                return 'same'
        else:
            mid=None
            if not c.execute("""INSERT INTO drv_card_delivery(platform,guild,channel,drv_id)
                VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING drv_id""",key).fetchone():
                return 'pending'
        c.commit()
    result=send(mid,payload)
    saved=mid or str(result['id'])
    if not saved.isdecimal():
        raise ValueError('ID messaggio mancante')
    with db.connection() as c:
        c.execute("UPDATE drv_card_delivery SET message_id=%s,digest=%s"+where,(saved,digest,*key))
        c.commit()
    return 'sent'

def discord_sync(db,pub,source,channel):
    base='/channels/'+channel
    with db.connection() as c:
        rows=c.execute("""SELECT f.* FROM drv_card_feed f JOIN drv_members m USING(drv_id)
          LEFT JOIN drv_card_delivery d ON d.drv_id=f.drv_id AND d.platform='discord'
          AND d.guild=%s AND d.channel=%s
          WHERE f.guild=%s AND m.merged_into IS NULL AND (d.drv_id IS NULL OR
          (d.message_id IS NOT NULL AND d.digest IS DISTINCT FROM f.digest))
          ORDER BY f.drv_id""",(pub.guild,channel,source)).fetchall()
    if not rows:
        return
    info=pub.api('GET',base)
    if info.get('guild_id')!=pub.guild or info.get('type')!=0:
        raise ValueError('Canale roster Discord non valido')
    def send(mid,payload):
        return pub.api('PATCH' if mid else 'POST',base+'/messages'+('/'+mid if mid else ''),payload)
    import logging
    log=logging.getLogger('drv.roster')
    for r in rows:
        try:
            result=deliver(db,('discord',pub.guild,channel,r['drv_id']),r['payload'],send,digest=r['digest'])
            if result!='same':
                log.info('Discord DRV-%06d %s',r['drv_id'],result)
        except Exception as exc:
            log.error('Discord DRV-%06d %s codice %s',r['drv_id'],type(exc).__name__,getattr(exc,'code','-'))
            if getattr(exc,'status',0) in (401,403):
                break
