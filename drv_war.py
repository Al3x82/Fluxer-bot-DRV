"""Schede pubbliche unidirezionali Fluxer -> Discord, nessuna iscrizione."""
from drv_site import SITE
import hashlib
import json
import logging
import os
import re
import sys
from fluxer.war_room import render, clean

log=logging.getLogger('drv.war')
GUILD = SITE['discord_guild']
CHANNEL = SITE['discord_war']
SOURCE = SITE['fluxer_guild']
DDL="""CREATE TABLE IF NOT EXISTS public.drv_war_discord (
 channel text NOT NULL, mission_id bigint NOT NULL REFERENCES public.drv_war_missions(id),
 message_id text, digest text, PRIMARY KEY(channel,mission_id), UNIQUE(channel,message_id))"""


def config(pub):
    source=os.getenv('DISCORD_WAR_SOURCE_CHANNEL_ID','').strip()
    if (pub.guild!=GUILD or os.getenv('DRV_ROSTER_SOURCE_GUILD','').strip()!=SOURCE
        or os.getenv('DISCORD_WAR_ROOM_CHANNEL_ID','').strip()!=CHANNEL
        or CHANNEL in (pub.panel,os.getenv('DISCORD_ROSTER_CHANNEL_ID','').strip())
        or source != SITE['fluxer_war'] or not re.fullmatch('[1-9][0-9]{5,19}',source)):
        raise ValueError('Configurazione canali War Room inattesa')
    return source


def channel(pub):
    info=pub.api('GET','/channels/'+CHANNEL)
    if info.get('guild_id')!=GUILD or info.get('id')!=CHANNEL or info.get('type')!=0:
        raise ValueError('Canale War Room errato')
    return info['name']


def units(s):
    return len(s.encode('utf-16-le'))//2


def payload(row,names):
    m=row['data']
    training=m.get('kind')=='training'
    if m.get('kind','mission') not in ('mission','training'):
        raise ValueError('Tipo operazione sconosciuto')
    title=('Addestramento' if training else 'Operazione')+f" #{row['id']}"
    from war_shared import board
    text=render(m) if training else board(m,names,row['id'])
    text=re.sub(r'<@!?(\d+)>',lambda x:names.get(x[1],'Membro non collegato'),text)
    text=re.sub(r'(?<!\d)\d{16,20}(?!\d)',lambda x:names.get(x[0],'ID riservato'),text)
    text=text.replace('@','＠')
    color=0x808690 if row['closed'] else (0x4DA3DB if training else 0xD4A64C)
    parts=[]
    while units(text)>4000:
        i=0
        length=0
        for char in text:
            length+=units(char)
            if length>4000:
                break
            i+=1
        cut=text.rfind('\n',0,i)
        if cut<i//2:
            cut=i
        parts.append(text[:cut])
        text=text[cut:].lstrip('\n')
    parts.append(text)
    if sum(map(units,parts))>5900 or len(parts)>10:
        raise ValueError('Scheda oltre il limite Discord')
    return {'content':f'**DRV · {title}**','allowed_mentions':{'parse':[]},
            'embeds':[{'description':s,'color':color} for s in parts]}


def load(c,source):
    from war_shared import directory
    names=directory(c,SOURCE)[1]
    rows=c.execute("""SELECT w.id,w.data,w.closed,d.mission_id,d.message_id,d.digest
        FROM public.drv_war_missions w LEFT JOIN public.drv_war_discord d
        ON d.mission_id=w.id AND d.channel=%s
        WHERE w.guild=%s AND w.channel=%s AND w.message_id IS NOT NULL AND NOT w.publishing
        AND NOT w.dirty AND (NOT w.closed OR d.mission_id IS NOT NULL) ORDER BY w.id""",
        (CHANNEL,SOURCE,source)).fetchall()
    return rows,names


def deliver(c,pub,row,body,digest):
    n=row['id']
    mid=row['message_id']
    if not mid:
        reserved=c.execute("""INSERT INTO public.drv_war_discord(channel,mission_id)
            VALUES(%s,%s) ON CONFLICT DO NOTHING RETURNING mission_id""",(CHANNEL,n)).fetchone()
        c.commit()
        if not reserved:
            return
    base='/channels/'+CHANNEL+'/messages'
    try:
        sent=pub.api('PATCH' if mid else 'POST',base+('/'+mid if mid else ''),body)
    except Exception as exc:
        # Un rifiuto HTTP esplicito non ha creato un messaggio.
        if not mid and getattr(exc,'status',0) in (400,401,403,404,429):
            c.execute("DELETE FROM public.drv_war_discord WHERE channel=%s AND mission_id=%s AND message_id IS NULL",(CHANNEL,n))
            c.commit()
        raise
    if (not str(sent.get('id','')).isdigit() or sent.get('channel_id')!=CHANNEL
        or (mid and sent['id']!=mid)):
        raise ValueError('Risposta messaggio inattesa')
    c.execute("""UPDATE public.drv_war_discord SET message_id=%s,digest=%s
        WHERE channel=%s AND mission_id=%s""",(sent['id'],digest,CHANNEL,n))
    c.commit()
    log.info('Operazione #%s %s ID %s',n,'aggiornata' if mid else 'creata',sent['id'])


def process(c,pub,source,write):
    rows,names=load(c,source)
    active=0
    if write:
        c.commit()
    for r in rows:
        try:
            if r['mission_id'] is not None and not r['message_id']:
                log.warning('Operazione #%s invio incerto. Verifica manuale necessaria',r['id'])
                continue
            body=payload(r,names)
            digest=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
            if not write:
                print(body['content'], 'allineata' if digest==r['digest'] else 'aggiorna' if r['message_id'] else 'crea')
                for e in body['embeds']:
                    print(e['description'])
            elif digest!=r['digest']:
                if not active:
                    channel(pub)
                active+=1
                deliver(c,pub,r,body,digest)
                if active>=3:
                    break
        except Exception as exc:
            if not write:
                raise
            c.rollback()
            log.error('Operazione #%s: %s HTTP %s',r['id'],type(exc).__name__,getattr(exc,'status','-'))
    if not write:
        print('Schede disponibili:',len(rows))


def sync(db,pub):
    source=config(pub)
    with db.connection() as c:
        if c.execute("SELECT pg_try_advisory_lock(42601189) AS ok").fetchone()['ok']:
            try:
                process(c,pub,source,True)
            finally:
                c.rollback()
                c.execute('SELECT pg_advisory_unlock(42601189)')


def main(mode):
    from database.db import Database
    from discord_adapter.publisher import Publisher
    pub=Publisher(dict(os.environ,DISCORD_COMMAND_CHANNEL_ID=CHANNEL))
    source=config(pub)
    print('Canale Discord:',channel(pub),'| sorgente Fluxer:',source)
    with Database().connection() as c:
        if mode=='audit':
            c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        c.execute("SET LOCAL lock_timeout='2s'")
        c.execute("SET LOCAL statement_timeout='10s'")
        if mode!='audit':
            c.execute(DDL)
        print('Operazioni Fluxer per canale:')
        for r in c.execute("""SELECT channel,count(*) AS totale,count(*) FILTER(WHERE NOT closed) AS aperte
                FROM public.drv_war_missions WHERE guild=%s GROUP BY channel""",(SOURCE,)):
            print(dict(r))
        process(c,pub,source,False)
        if mode=='init':
            c.commit()
            print('Registro pronto. Nessun messaggio inviato.')
        else:
            c.rollback()
            print('Rollback OK' if mode=='rehearse' else 'Audit in sola lettura OK')


if __name__=='__main__':
    if len(sys.argv)!=2 or sys.argv[1] not in ('rehearse','init','audit'):
        sys.exit('Uso: drv_war.py rehearse|init|audit')
    main(sys.argv[1])
