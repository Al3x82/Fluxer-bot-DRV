"""Importazione iniziale DRV. Nessuna scrittura sulle piattaforme."""
from drv_site import SITE
import os
import sys

GUILD = SITE['fluxer_guild']
ALEX = SITE['initial_medic']
CATALOG = SITE['fluxer_qualifications']
EXPECTED = {(1, ALEX, 'Medico')}
DDL = """
CREATE TABLE public.drv_qualifications(
 guild text NOT NULL, drv_id bigint NOT NULL REFERENCES public.drv_members(drv_id),
 qualification text NOT NULL, origin text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(guild,drv_id,qualification));
CREATE TABLE public.drv_qualification_audit(
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 guild text NOT NULL, drv_id bigint NOT NULL REFERENCES public.drv_members(drv_id),
 qualification text NOT NULL, action text NOT NULL, actor text NOT NULL,
 reason text NOT NULL, request_key text NOT NULL, source_account text,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(guild,request_key));
"""

def scan(get, people):
    prefix = '/guilds/' + GUILD
    roles = {str(r['id']): r for r in get(prefix+'/roles')}
    for name,rid in CATALOG.items():
        r=roles.get(rid)
        if not r or r.get('managed') or int(r['permissions']) or r['name']!=name:
            raise ValueError('Controllare ruolo '+name)
    found=set()
    for n,uid in people:
        if uid is None:
            continue
        if not uid.isascii() or not uid.isdigit():
            raise ValueError('Account non valido')
        m=get(prefix+'/members/'+uid)
        if (str(m['user']['id'])!=uid or m['user'].get('bot')
                or not isinstance(m.get('roles'),list)):
            raise ValueError(f'Membro non verificato DRV-{n:06d}')
        held=set(map(str,m['roles']))
        found.update((n,uid,name) for name,rid in CATALOG.items() if rid in held)
    return found

def snapshot(c):
    people=[(r['drv_id'],r['account_id']) for r in c.execute("""
        SELECT m.drv_id,i.account_id FROM public.drv_members m
        LEFT JOIN public.drv_identities i ON i.drv_id=m.drv_id AND i.provider='fluxer'
        WHERE m.merged_into IS NULL ORDER BY m.drv_id,i.account_id""")]
    history=list(c.execute("""SELECT t.id,t.user_id,t.status,i.drv_id FROM public.drv_training_role_changes t
        LEFT JOIN public.drv_identities i ON i.provider='fluxer' AND i.account_id=t.user_id
        WHERE t.guild=%s ORDER BY t.id""",(GUILD,)))
    if any(r['status']=='pending' for r in history):
        raise ValueError('Operazioni Training pendenti')
    return people,history

def main(mode):
    from database.db import Database
    from bot_main import load_config
    from fluxer.bot_client import FluxerBotClient
    from fluxer.war_room import qualification_catalog
    if (os.getenv('FLUXER_BOT_GUILD_ID') or os.getenv('FLUXER_GUILD_ID'))!=GUILD:
        raise ValueError('Guild inattesa')
    if qualification_catalog(load_config()['community'])!=CATALOG:
        raise ValueError('Catalogo cambiato')
    db=Database()
    with db.connection() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        people,history=snapshot(c)
    missing=[r for r in history if r['drv_id'] is None]
    print('Profili',len(people),'| operazioni senza DRV ID',len(missing),
          '| account storici distinti senza DRV ID',len({r['user_id'] for r in missing}))
    client=FluxerBotClient(None)
    found=scan(lambda path:client.api_request('GET',path),people)
    for n,uid,name in sorted(found):
        print(f'DRV-{n:06d} · {name} · ruolo Fluxer presente')
    if found!=EXPECTED or len(people)!=6 or len({u for _,u in people if u})!=6:
        raise ValueError('Censimento cambiato. Riesaminare prima di importare.')
    with db.connection() as c:
        if mode=='audit':
            c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        c.execute("SET LOCAL lock_timeout='2s'")
        c.execute("SET LOCAL statement_timeout='8s'")
        if mode!='audit':
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',('drv-war:'+GUILD,))
            c.execute('LOCK TABLE public.drv_members,public.drv_identities IN SHARE MODE')
        if snapshot(c)!=(people,history):
            raise ValueError('Dati modificati durante il censimento')
        if mode!='audit':
            # CREATE senza IF NOT EXISTS impedisce una seconda importazione.
            c.execute(DDL)
            for n,uid,name in sorted(found):
                c.execute("""INSERT INTO public.drv_qualifications(guild,drv_id,qualification,origin)
                    VALUES(%s,%s,%s,'fluxer_snapshot')""",(GUILD,n,name))
                c.execute("""INSERT INTO public.drv_qualification_audit
                    (guild,drv_id,qualification,action,actor,reason,request_key,source_account)
                    VALUES(%s,%s,%s,'import','drv_qual_init','Ruolo Fluxer osservato',%s,%s)""",
                    (GUILD,n,name,f'import:{n}:{name}',uid))
        current={(r['drv_id'],r['qualification']) for r in c.execute(
            'SELECT drv_id,qualification FROM public.drv_qualifications WHERE guild=%s',(GUILD,))}
        records=[(r['drv_id'],r['source_account'],r['qualification']) for r in c.execute(
            "SELECT drv_id,source_account,qualification FROM public.drv_qualification_audit WHERE guild=%s AND action='import'",(GUILD,))]
        if current!={(n,name) for n,_,name in found} or sorted(records)!=sorted(found):
            raise ValueError('Verifica del registro iniziale fallita')
        print('Qualifiche attive',len(current),'| importazioni verificate',len(records))
        if mode=='init':
            c.commit()
            print('Importazione iniziale confermata')
        else:
            c.rollback()
            print('Rollback OK' if mode=='rehearse' else 'Audit iniziale OK')

if __name__=='__main__':
    if len(sys.argv)!=2 or sys.argv[1] not in ('rehearse','init','audit'):
        sys.exit('Uso: drv_qual_init.py rehearse|init|audit')
    main(sys.argv[1])
