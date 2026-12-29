"""Qualifiche 0.2. Usare con il lock e la transazione di TrainingService."""
import re
import sys


def resolve(c, n):
    r=c.execute("""SELECT drv_id FROM drv_members WHERE drv_id=%s AND merged_into IS NULL
                   FOR SHARE""",(n,)).fetchone()
    if not r:
        raise ValueError('Profilo DRV inesistente o accorpato.')
    ids=list(c.execute("""SELECT account_id FROM drv_identities WHERE drv_id=%s
                        AND provider='fluxer' FOR SHARE""",(n,)))
    if len(ids)>1:
        raise ValueError('Account Fluxer ambiguo.')
    return str(ids[0]['account_id']) if ids else None


def event(c,g,n,q,act,actor,reason,key,uid):
    c.execute("""INSERT INTO drv_qualification_audit
        (guild,drv_id,qualification,action,actor,reason,request_key,source_account)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",(g,n,q,act,actor,reason,key,uid))


def apply(c,g,n,q,desired,actor,reason,key,uid):
    if desired:
        c.execute("""INSERT INTO drv_qualifications(guild,drv_id,qualification,origin)
            VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING""",(g,n,q,'fluxer' if uid else 'staff_drv'))
    else:
        c.execute("DELETE FROM drv_qualifications WHERE guild=%s AND drv_id=%s AND qualification=%s",(g,n,q))
    event(c,g,n,q,'grant' if desired else 'revoke',actor,reason,key,uid)


def owner(c,g,row):
    uid=str(row['user_id'])
    pending=c.execute("""SELECT drv_id FROM drv_qualification_audit WHERE guild=%s AND request_key=%s""",
                      (g,'pending:'+str(row['id']))).fetchone()
    current=c.execute("""SELECT i.drv_id FROM drv_identities i JOIN drv_members m USING(drv_id)
        WHERE provider='fluxer' AND account_id=%s AND m.merged_into IS NULL FOR SHARE""",(uid,)).fetchone()
    n=current['drv_id'] if current else None
    if pending and n!=pending['drv_id']:
        raise ValueError('Associazione DRV cambiata. Annullare la richiesta e verificare il profilo.')
    return n


def verified(c,g,row,n):
    if n is not None:
        apply(c,g,n,row['qualification'],row['desired'],str(row['actor']),row['reason'],
              'verified:'+str(row['id']),str(row['user_id']))


def route(service,c,args,actor,staff,private,mid):
    if not args or private:
        return None
    action=args[0].casefold()
    if action=='lista' and len(args)==1:
        return 'Qualifiche DRV\n'+'\n'.join('• '+q for q in service.catalog),False
    if action not in ('profilo','assegna','revoca'):
        return None
    if len(args)<2 or not args[1].lower().startswith('drv-'):
        if action=='profilo':
            raise ValueError('Uso: .qualifiche profilo DRV-000001')
        return None
    if action!='profilo' and not staff:
        raise ValueError('Gestione qualifiche riservata allo staff.')
    if not re.fullmatch(r'drv-[0-9]{1,18}',args[1],re.I):
        raise ValueError('ID DRV non valido.')
    n=int(args[1][4:])
    g=service.c.guild
    uid=resolve(c,n)
    tag=f'DRV-{n:06d}'
    if action=='profilo':
        if len(args)!=2:
            raise ValueError('Uso: .qualifiche profilo DRV-000001')
        rows=c.execute("""SELECT qualification FROM drv_qualifications
            WHERE guild=%s AND drv_id=%s ORDER BY qualification""",(g,n))
        return f'**Qualifiche · {tag}**\n'+('\n'.join('• '+r['qualification'] for r in rows) or 'Nessuna.'),False
    if len(args)<4:
        raise ValueError('Indica ID, qualifica tra virgolette e motivo.')
    q=next((x for x in service.catalog if x.casefold()==args[2].casefold()),None)
    reason=' '.join(args[3:]).strip()
    if not q or not 1<=len(reason)<=300:
        raise ValueError('Verifica qualifica e motivo (1–300 caratteri).')
    desired=action=='assegna'
    if uid:
        service.human(uid)
        rid=service.enqueue(c,mid,actor,uid,q,desired,reason)
        event(c,g,n,q,'request_'+action,actor,reason,'pending:'+str(rid),uid)
        return f'{tag} · {q} · richiesta #{rid} registrata. Verifica con .qualifiche profilo {tag}',True
    apply(c,g,n,q,desired,actor,reason,'direct:'+mid,None)
    return f'{tag} · {q} · registro DRV aggiornato. Ruoli Discord non sincronizzati.',True


def rehearse():
    from database.db import Database
    from types import SimpleNamespace
    with Database().connection() as c:
        c.execute("SET LOCAL statement_timeout='5s'")
        c.execute("SET LOCAL search_path=pg_temp,pg_catalog")
        for table in ('drv_members','drv_identities','drv_qualifications','drv_qualification_audit'):
            c.execute(f'CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING INDEXES INCLUDING IDENTITY INCLUDING DEFAULTS) ON COMMIT DROP')
        c.execute("INSERT INTO drv_members(drv_id,display_name) OVERRIDING SYSTEM VALUE VALUES (1,'Test'),(2,'Solo Discord')")
        c.execute("INSERT INTO drv_identities(provider,account_id,drv_id,origin) VALUES ('fluxer','11111111',1,'staff'),('discord','22222222',2,'staff')")
        service=SimpleNamespace(c=SimpleNamespace(guild='test'),catalog={'Medico':'77'},human=lambda u:None,enqueue=lambda *a:42)
        def run(action,n,mid,staff=True):
            return route(service,c,[action,f'DRV-{n}','Medico','test'],'123456',staff,False,mid)
        def has(n):
            return bool(c.execute("SELECT 1 FROM drv_qualifications WHERE drv_id=%s",(n,)).fetchone())
        try:
            run('assegna',2,'0',False)
        except ValueError:
            pass
        else:
            raise RuntimeError('Controllo staff fallito')
        run('assegna',2,'1')
        if not has(2): raise RuntimeError('Assegnazione fallita')
        run('revoca',2,'2')
        if has(2): raise RuntimeError('Revoca fallita')
        run('assegna',1,'3')
        if has(1): raise RuntimeError('Assegnazione anticipata')
        row=dict(user_id='11111111',id=42,qualification='Medico',desired=True,actor='123456',reason='test')
        verified(c,'test',row,owner(c,'test',row))
        if not has(1): raise RuntimeError('Verifica fallita')
        c.execute("DELETE FROM drv_identities WHERE provider='fluxer'")
        try:
            owner(c,'test',row)
        except ValueError:
            pass
        else:
            raise RuntimeError('Controllo cambio account fallito')
        c.rollback()
        print('Staff, solo Discord, revoca, conferma Fluxer simulata e cambio account OK. Rollback OK.')


def build(src):
    edits=[
        ("    def handle_qualifications(self, conn, args, actor, staff, private, mid):\n",
         "        import drv_qual\n        result = drv_qual.route(self, conn, args, actor, staff, private, mid)\n        if result is not None:\n            return result\n",True),
        ("                    if self.catalog.get(row['qualification']) != row['role_id']:",
         "                    import drv_qual\n                    drv_owner = drv_qual.owner(conn, self.c.guild, row)\n",False),
        ('''                    conn.execute("UPDATE drv_training_role_changes SET status='done',''',
         "                    drv_qual.verified(conn, self.c.guild, row, drv_owner)\n",False)]
    if 'drv_qual.' in src:
        raise ValueError('Modulo già integrato')
    for key,add,after in edits:
        if src.count(key)!=1:
            raise ValueError('Verificare sorgente: '+key)
        src=src.replace(key,key+add if after else add+key)
    compile(src,'training.py','exec')
    return src


if __name__=='__main__':
    if sys.argv[1:]==['rehearse']:
        rehearse()
    elif sys.argv[1:]==['prepare']:
        from pathlib import Path
        src=Path('fluxer/training.py').read_text()
        result=build(src)
        dest=Path('DRV-Qual-02')
        dest.mkdir(exist_ok=False)
        (dest/'training.original.py').write_text(src)
        (dest/'training.py').write_text(result)
        print('Copie compilate. Sorgente attivo invariato.')
    else:
        sys.exit('Uso: drv_qual.py rehearse|prepare')
