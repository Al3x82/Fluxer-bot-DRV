"""Member playtime. Called within the monitor's existing session transaction."""

DDL="""CREATE TABLE IF NOT EXISTS public.drv_xp_clock(
 drv_id bigint PRIMARY KEY REFERENCES public.drv_members(drv_id),
 last_tick timestamptz NOT NULL, remainder integer NOT NULL CHECK(remainder>=0),
 serial_no bigint NOT NULL CHECK(serial_no>=0))"""

def advance(last, remainder, now, credit, interval):
    available=credit if last is None else min(credit,max(0,int((now-last).total_seconds())))
    count,rest=divmod(remainder+available,interval)
    return count,rest,max(now,last) if last else now

def apply_tick(c,active,previous,engine):
    if not active:
        return
    interval=max(60,engine.game_interval_minutes*60)
    owners={r['external_id']:r['drv_id'] for r in c.execute("""
        SELECT l.external_id,l.drv_id FROM drv_legacy_links l JOIN drv_members m USING(drv_id)
        WHERE m.merged_into IS NULL AND l.external_id=ANY(%s)""",([r['external_id'] for r in active],))}
    best={}
    for s in active:
        key=s['external_id']
        n=owners.get(key)
        if n is None:
            continue
        s['_drv_handled']=True
        old=previous.get(key)
        if not old or old['id']!=s['id']:
            continue
        credit=s['active_seconds']-old['active_seconds']
        if credit<=0:
            continue
        # Avoid replay through the old session engine on rollback.
        due=s['active_seconds']//interval
        if due>s['awarded_intervals']:
            c.execute("UPDATE game_sessions SET awarded_intervals=%s WHERE id=%s",(due,s['id']))
        if n not in best or credit>best[n][0]:
            best[n]=(credit,s)
    for n,(credit,s) in best.items():
        row=c.execute("SELECT * FROM drv_xp_clock WHERE drv_id=%s FOR UPDATE",(n,)).fetchone() or {}
        count,rest,stamp=advance(row.get('last_tick'),row.get('remainder',0),s['last_seen_at'],credit,interval)
        seq=row.get('serial_no',0)
        if count:
            pay(c,engine,n,s,seq+1,count)
        c.execute("""INSERT INTO drv_xp_clock(drv_id,last_tick,remainder,serial_no) VALUES(%s,%s,%s,%s)
           ON CONFLICT(drv_id) DO UPDATE SET last_tick=excluded.last_tick,
           remainder=excluded.remainder,serial_no=excluded.serial_no""",(n,stamp,rest,seq+count))

def pay(c,e,n,s,serial,count):
    tz=e.daily_cap_timezone
    today=int(c.execute("""SELECT coalesce(sum(t.amount),0) AS earned FROM xp_transactions t
       JOIN drv_legacy_links l USING(external_id) WHERE l.drv_id=%s AND t.amount>0 AND
       (t.created_at AT TIME ZONE %s)::date=(now() AT TIME ZONE %s)::date""",(n,tz,tz)).fetchone()['earned'])
    today+=int(c.execute("""SELECT coalesce(sum(amount),0) AS bonus FROM public.drv_admin_xp
        WHERE drv_id=%s AND amount>0 AND (created_at AT TIME ZONE %s)::date=(now() AT TIME ZONE %s)::date""",
        (n,tz,tz)).fetchone()['bonus'])
    amount=count*e.game_interval_xp
    if e.daily_cap>0:
        amount=min(amount,e.daily_cap-today)
    if amount<=0:
        return
    key=s['external_id']
    c.execute("""INSERT INTO xp_transactions(external_id,amount,reason,source,event_key)
       VALUES(%s,%s,%s,%s,%s)""",(key,amount,f'PLAYTIME_{e.game_interval_minutes}M',s['server'].lower(),f'drv-playtime:{n}:{serial}'))
    if c.execute("UPDATE players SET xp=xp+%s,updated_at=now() WHERE external_id=%s",(amount,key)).rowcount!=1:
        raise RuntimeError("Profilo XP mancante")
