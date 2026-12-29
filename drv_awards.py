"""Registro separato per i bonus e le rettifiche DRV."""
from drv_site import SITE
import re
import sys

DDL = """CREATE TABLE IF NOT EXISTS public.drv_admin_xp (
 message_id TEXT PRIMARY KEY, guild_id TEXT NOT NULL, actor_id TEXT NOT NULL,
 drv_id BIGINT NOT NULL REFERENCES public.drv_members(drv_id),
 amount INTEGER NOT NULL CHECK(amount BETWEEN -10000 AND 10000 AND amount<>0),
 reason TEXT NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 200),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now())"""
GUILD = SITE['fluxer_guild']


def parse(args):
    if len(args)<4 or not re.fullmatch(r'(?:drv-)?[0-9]{1,18}',args[1],re.I):
        return None
    n=int(args[1].split('-')[-1])
    reason=' '.join(args[3:]).strip()
    if not re.fullmatch(r'[+-]?[0-9]{1,5}',args[2]):
        return None
    value=int(args[2])
    if n and 0<abs(value)<=10000 and 0<len(reason)<=200:
        return n,value,reason


def totals(c,n):
    r=c.execute("""SELECT
       (SELECT coalesce(sum(p.xp),0) FROM public.drv_legacy_links l
        JOIN public.players p USING(external_id) WHERE l.drv_id=%s) AS game,
       (SELECT coalesce(sum(amount),0) FROM public.drv_admin_xp WHERE drv_id=%s) AS admin""",(n,n)).fetchone()
    return int(r['game']),int(r['admin'])


def record(c,mid,uid,n,value,reason):
    c.execute("SELECT pg_advisory_xact_lock(42601177)")
    if c.execute("SELECT 1 FROM public.drv_admin_xp WHERE message_id=%s",(mid,)).fetchone():
        return "Messaggio già registrato. Nessuna modifica."
    member=c.execute("""SELECT drv_id FROM public.drv_members WHERE drv_id=%s
                        AND merged_into IS NULL FOR UPDATE""",(n,)).fetchone()
    if not member:
        return "Profilo assente o accorpato."
    game,admin=totals(c,n)
    new=game+admin+value
    if new<0 or admin+value<0:
        return "Rettifica rifiutata. Saldo amministrativo o totale insufficiente."
    c.execute("""INSERT INTO public.drv_admin_xp(message_id,guild_id,actor_id,drv_id,amount,reason)
                 VALUES(%s,%s,%s,%s,%s,%s)""",(mid,GUILD,uid,n,value,reason))
    return f"DRV-{n:06d} · {value:+d} XP · totale {new} XP"


def command(bot,message,args):
    from fluxer.players import safe_text
    uid=str(message['author']['id'])
    mid=str(message.get('id',''))
    if (str(message.get('guild_id'))!=GUILD or not bot.is_admin(uid)
            or not re.fullmatch('[1-9][0-9]{5,19}',mid)):
        return "Riservato agli amministratori XP autorizzati su Fluxer."
    with bot.db.connection() as c:
        c.execute("SET LOCAL lock_timeout='2s'")
        c.execute("SET LOCAL statement_timeout='5s'")
        if args[0].casefold()=='awardlog':
            from identity.commands import number
            n=number(args[1]) if len(args)==2 else None
            if not n:
                return 'Uso: .drv awardlog ID'
            rows=c.execute("""SELECT created_at,actor_id,amount,reason FROM public.drv_admin_xp
                   WHERE drv_id=%s ORDER BY created_at DESC,message_id DESC LIMIT 10""",(n,))
            return '\n'.join(f"{r['created_at']:%Y-%m-%d %H:%M %z} · {r['actor_id']} · {r['amount']:+d} XP · {safe_text(r['reason'])[:90]}" for r in rows) or 'Nessun movimento amministrativo.'
        data=parse(args)
        if not data:
            return 'Uso: .drv award ID XP motivo (da -10000 a +10000, escluso zero)'
        result=record(c,mid,uid,*data)
        c.commit()
        return result


def setup(mode):
    from database.db import Database
    with Database().connection() as c:
        c.execute("SET LOCAL lock_timeout='2s'")
        c.execute("SET LOCAL statement_timeout='10s'")
        if mode!='audit':
            c.execute(DDL)
            c.execute("CREATE INDEX IF NOT EXISTS drv_admin_xp_member ON public.drv_admin_xp(drv_id,created_at)")
        if mode=='rehearse':
            n=c.execute("SELECT min(drv_id) AS n FROM public.drv_members WHERE merged_into IS NULL").fetchone()['n']
            if not n:
                raise RuntimeError('Nessun membro attivo')
            c.execute("SELECT pg_advisory_xact_lock(42601177)")
            before=totals(c,n)
            for key,amount in [('test-a',50),('test-a',50),('test-b',-10)]:
                print(record(c,key,'test',n,amount,'Simulazione'))
            if totals(c,n)!=(before[0],before[1]+40):
                raise RuntimeError('Saldo inatteso')
            c.rollback()
            print('Rollback OK')
            return
        r=c.execute("""SELECT (SELECT sum(xp) FROM public.players) AS storico,
            (SELECT sum(amount) FROM public.xp_transactions) AS registro,
            count(*) AS movimenti,coalesce(sum(amount),0) AS amministrativi FROM public.drv_admin_xp""").fetchone()
        print(dict(r))
        if r['storico']!=r['registro']:
            raise RuntimeError('Saldi storici discordanti')
        if mode=='init':
            c.commit()
            print('Registro pronto')


if __name__=='__main__':
    if len(sys.argv)!=2 or sys.argv[1] not in ('rehearse','init','audit'):
        sys.exit('rehearse | init | audit')
    setup(sys.argv[1])
