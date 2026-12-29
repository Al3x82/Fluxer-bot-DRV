"""Transizioni condivise. Si usa il lock esistente drv-war:<guild>."""
from drv_site import SITE
import copy
import json
import re
from fluxer import war_room as war

SOURCE = SITE['fluxer_guild']
FX = SITE['fluxer_war']
DC = SITE['discord_war']
DG = SITE['discord_guild']
ACTIONS={'entra','partecipa','riserva','lascia'}
HELP=('**War Room** · `.war lista` · `.war mostra 7` · `.war qualifiche`\n'
      '`.war 7 entra 4` oppure `.war 7 partecipa Ribelli "Fuciliere - 2"`\n'
      '`.war 7 riserva` · `.war 7 lascia` · Un cambio di posto libera quello precedente.')


def directory(c,guild):
    ids,names,skills={},{},{}
    for r in c.execute("""SELECT m.drv_id,m.display_name,i.provider,i.account_id FROM drv_members m
        LEFT JOIN drv_identities i ON i.drv_id=m.drv_id AND i.provider IN ('fluxer','discord')
        WHERE m.merged_into IS NULL"""):
        token='drv:'+str(r['drv_id'])
        names[token]=war.clean(r['display_name'] or f"DRV-{r['drv_id']:06d}")[:50]
        if r['provider']:
            ids[r['provider'],str(r['account_id'])]=token
    for r in c.execute("SELECT drv_id,qualification FROM drv_qualifications WHERE guild=%s",(guild,)):
        skills.setdefault('drv:'+str(r['drv_id']),set()).add(r['qualification'])
    for (provider,uid),token in ids.items():
        if provider=='fluxer':
            names[uid]=names[token]
    return ids,names,skills


def number_slots(m):
    slots={}
    next_id=m.get('next_seat',1)
    for squad in war.ordered_names(m['squads'],m.get('squad_order')):
        data=m['squads'][squad]
        nums=data.setdefault('seat_numbers',{})
        for role in list(nums):
            if role not in data['slots']:
                del nums[role]
        for role in war.ordered_names(data['slots'],data.get('slot_order')):
            if role not in nums:
                nums[role]=next_id
                next_id+=1
            if nums[role] in slots:
                raise ValueError('Numerazione duplicata.')
            slots[nums[role]]=(squad,role)
    m['next_seat']=next_id
    return slots


def normalized(data,ids):
    m=copy.deepcopy(data)
    if m.get('kind')=='training':
        raise ValueError('Usa .training per le sessioni.')
    seen=set()
    def convert(uid):
        if not uid:
            return uid
        token=ids.get(('fluxer',str(uid)),str(uid))
        if token in seen:
            raise ValueError('Doppia iscrizione preesistente. Verifica staff necessaria.')
        seen.add(token)
        return token
    for squad in m['squads'].values():
        for role,uid in squad['slots'].items():
            val=convert(uid)
            squad['slots'][role]=val
            waiver=squad.get('waivers',{}).get(role)
            if waiver and waiver.get('uid')==uid:
                waiver['uid']=val
    m['reserves']=[convert(uid) for uid in m['reserves']]
    number_slots(m)
    return m


def board(data,names,n):
    if data.get('kind')=='training':
        return war.render(data)
    m=copy.deepcopy(data)
    slots=number_slots(m)
    count=sum(bool(m['squads'][s]['slots'][r]) for s,r in slots.values())
    def name(uid):
        return names.get(str(uid),'Membro non collegato')
    clean=war.clean
    title=clean(m['title'])
    opened=m['status']=='iscrizioni aperte'
    lines=[f"## {title}",('🟢 ' if opened else '')+f"**{clean(m['status'])}** · {clean(m.get('game','Da definire'))}",
           f"📅 {clean(m.get('date','Da definire'))} · Europe/Rome",
           f"👥 **{count}/{len(slots)}** · Posti liberi: {len(slots)-count}",
           f"**Briefing** · {clean(m.get('briefing','Da compilare'))}"]
    objs=m['objectives']
    if objs:
        lines.append(f"**Obiettivi · {sum(x['status']=='completato' for x in objs)}/{len(objs)}**")
    for i,x in enumerate(objs,1):
        icon={'completato':'✅','da fare':'⬜','fallito':'❌','in corso':'🟡'}.get(x['status'],'•')
        lines.append(f"{icon} {i}. {clean(x['text'])}")
    for squad in war.ordered_names(m['squads'],m.get('squad_order')):
        d=m['squads'][squad]
        lines.append(f"\n**{clean(squad)}** · {sum(bool(v) for v in d['slots'].values())}/{d['capacity']}")
        if not d['slots']:
            lines.append('Nessun ruolo configurato.')
        for role in war.ordered_names(d['slots'],d.get('slot_order')):
            uid=d['slots'][role]
            req=d.get('requirements',{}).get(role)
            mode=d.get('requirement_modes',{}).get(role,'obbligatoria')
            suffix=f' · {clean(req)} ({mode})' if req else ''
            if uid and d.get('waivers',{}).get(role,{}).get('uid')==uid:
                suffix+=' · deroga staff'
            label='**'+name(uid)+'**' if uid else 'libero'
            lines.append(f"{'🔵' if uid else '⚪'} `{d['seat_numbers'][role]:02d}` {clean(role)} — {label}{suffix}")
    lines.append('\n**Lista di attesa** · '+(', '.join(name(uid) for uid in m['reserves']) or 'nessuno'))
    if m.get('notice'):
        lines.append(re.sub(r'drv:[0-9]+|[0-9]{16,20}',lambda x:name(x[0]),clean(m['notice'])))
    if m.get('outcome'):
        lines.append('**Esito** · '+clean(m['outcome']))
    if opened:
        lines.append(f'\n`.war {n} entra N` · `.war {n} riserva` · `.war {n} lascia`')
    return '\n'.join(lines)


def transition(data,args,provider,actor,staff,lookup,catalog,mode='consigliata'):
    ids,names,skills=lookup
    m=normalized(data,ids) if data else None
    args=list(args)
    action=args[0]
    user=ids.get((provider,str(actor)))
    if action in ACTIONS:
        if not user:
            raise ValueError('Account non collegato a un profilo DRV attivo.')
        actor=user
    if action=='entra':
        if len(args)!=2 or not re.fullmatch('[0-9]{1,6}',args[1]):
            raise ValueError('Uso: .war ID entra N')
        slot=number_slots(m).get(int(args[1]))
        if not slot:
            raise ValueError('Posto inesistente. Consulta .war mostra ID.')
        args=['partecipa',*slot]
    def recipient(s):
        if re.fullmatch('drv-[0-9]{1,18}',s,re.I):
            token='drv:'+str(int(s[4:]))
            if token not in names and action!='rimuovi':
                raise ValueError('Profilo assente.')
            return token
        uid=war.target(s)
        token=ids.get(('fluxer',uid))
        if not token and action!='rimuovi':
            raise ValueError('Collega prima il destinatario al DRV ID.')
        return token or uid
    def member(uid):
        return {'roles':[catalog[q] for q in skills.get(uid,()) if q in catalog]}
    result=war.apply(m,args,actor,staff,catalog,member,mode,recipient=recipient)
    number_slots(result)
    if len(board(result,names,9223372036854775807))>3900:
        raise ValueError('Scheda troppo lunga. Riduci il testo o i posti.')
    return result


def execute(c,uid,mid,raw,catalog):
    if not re.fullmatch('[0-9]{6,20}',mid):
        raise ValueError('ID messaggio non valido.')
    try:
        n,args=war.parse_args(raw)
    except ValueError:
        raise ValueError('Sintassi non valida. Usa .war aiuto.') from None
    action=args[0]
    if action=='aiuto':
        return HELP
    if action=='qualifiche':
        return '**Qualifiche**\n'+'\n'.join('• '+war.clean(k) for k in catalog)
    if action not in ACTIONS | {'mostra','lista'}:
        raise ValueError('Gestione riservata a Fluxer. Usa .war aiuto.')
    c.execute("SET LOCAL lock_timeout='3s'")
    c.execute("SET LOCAL statement_timeout='6s'")
    c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",('drv-war:'+SOURCE,))
    query="""SELECT w.id,w.data,d.message_id FROM drv_war_missions w JOIN drv_war_discord d
      ON d.mission_id=w.id AND d.channel=%s WHERE w.guild=%s AND w.channel=%s
      AND NOT w.closed AND d.message_id IS NOT NULL AND COALESCE(w.data->>'kind','mission')='mission'"""
    params=(DC,SOURCE,FX)
    if action=='lista':
        if len(args)>2 or (len(args)==2 and not re.fullmatch('[1-9][0-9]{0,5}',args[1])):
            raise ValueError('Uso: .war lista [pagina]')
        page=int(args[1]) if len(args)==2 else 1
        rows=c.execute(query+' ORDER BY w.id DESC LIMIT 9 OFFSET %s',(*params,(page-1)*8)).fetchall()
        return '\n'.join(f"#{r['id']} · {war.clean(r['data']['title'])[:60]} · {r['data']['status']}" for r in rows[:8])+ (f'\n.war lista {page+1}' if len(rows)>8 else '') if rows else 'Nessuna missione disponibile.'
    if n is None:
        raise ValueError('Specifica il numero della missione. Usa .war lista.')
    key='discord:'+mid
    if c.execute('SELECT 1 FROM drv_war_audit WHERE message_id=%s',(key,)).fetchone():
        return 'Comando già registrato.'
    row=c.execute(query+' AND w.id=%s FOR UPDATE OF w',(*params,n)).fetchone()
    if not row:
        raise ValueError('Missione chiusa o non pubblicata su Discord.')
    if action=='mostra':
        return f"Operazione #{n} · https://discord.com/channels/{DG}/{DC}/{row['message_id']}"
    lookup=directory(c,SOURCE)
    data=transition(row['data'],args,'discord',uid,False,lookup,catalog)
    c.execute('UPDATE drv_war_missions SET data=%s::jsonb,dirty=TRUE WHERE id=%s',(json.dumps(data),n))
    c.execute('INSERT INTO drv_war_audit(message_id,mission_id,actor,command) VALUES (%s,%s,%s,%s)',
              (key,n,'discord:'+uid,json.dumps(args)))
    notice=data.get('notice','')
    return f'✅ Operazione #{n} · modifica registrata.'+('\n'+war.clean(notice) if notice.startswith('⚠️') else '')


def reply(db,pub,cid,uid,mid,raw):
    from drv_war import config
    if cid!=DC or config(pub)!=FX:
        return
    import yaml
    from pathlib import Path
    from os import getenv
    cfg=yaml.safe_load(Path(getenv('DRV_CONFIG','config/config.yml')).read_text())
    catalog=war.qualification_catalog(cfg['community'])
    try:
        with db.connection() as c:
            response=execute(c,uid,mid,raw,catalog)
    except ValueError as exc:
        response=str(exc)
    except Exception:
        war.log.exception('Comando Discord non confermato')
        response='Esito non confermato. Controlla la scheda prima di riprovare.'
    pub.send(cid,response)
