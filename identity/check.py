from identity.commands import execute

def check(c):
    c.execute("SET LOCAL search_path=pg_temp,pg_catalog")
    for t in ('drv_members','drv_identities','drv_identity_audit','drv_identity_requests','drv_legacy_links','players'):
        c.execute(f"CREATE TEMP TABLE {t} (LIKE public.{t} INCLUDING IDENTITY INCLUDING INDEXES) ON COMMIT DROP")
    c.execute("ALTER TABLE pg_temp.drv_members ALTER COLUMN created_at SET DEFAULT now()")
    c.execute("ALTER TABLE pg_temp.drv_identity_audit ALTER COLUMN created_at SET DEFAULT now()")
    c.execute("INSERT INTO drv_members DEFAULT VALUES")
    c.execute("INSERT INTO drv_identities VALUES ('fluxer','111111',1,NULL,'test',NULL)")
    def test(p,u,s,expected):
        result=execute(c,p,u,s.split(),False)
        if expected not in result:
            raise RuntimeError('Test identità fallito: '+s)
    def ask():
        test('fluxer','111111','collega discord 222222','conferma')
    ask()
    test('discord','333333','conferma DRV-000001','assente')
    test('fluxer','111111','annulla','Nessuna')
    test('discord','222222','conferma 1','assente')
    ask()
    c.execute("UPDATE drv_identity_requests SET expires_at=now()-interval '1 minute'")
    test('discord','222222','conferma 1','assente')
    ask()
    test('discord','222222','conferma DRV-000001','collegato')
    test('discord','222222','conferma 1','già associato')
    test('discord','222222','id','DRV-000001')
    test('discord','222222','nome 1 Alex','Comandi')
    test('discord','222222','','XP storici')
    c.execute("INSERT INTO drv_members DEFAULT VALUES")
    c.execute("INSERT INTO drv_identities VALUES ('fluxer','444444',2,NULL,'test',NULL)")
    def assoc(text,expected,admin=True,platform='fluxer'):
        result=execute(c,platform,'999999',('associa '+text).split(),admin)
        if expected not in result:
            raise RuntimeError("Test associa fallito: "+text)
    assoc('2 discord 555555 conferma','Riservato',False)
    assoc('2 discord 555555 conferma','Riservato',True,'discord')
    assoc('2 discord 222222 conferma','già associato')
    assoc('2 discord 555555','Anteprima')
    test('fluxer','444444','collega discord 555555','conferma')
    assoc('2 discord 555555 conferma','pendente')
    test('fluxer','444444','annulla','Nessuna')
    assoc('2 discord 555555 conferma','collegato')
    assoc('2 discord 555555 conferma','già associato')
    assoc('2 discord 666666 conferma','Nessuna sostituzione')
    test('discord','555555','id','DRV-000002')
    if not c.execute("SELECT 1 FROM drv_identity_audit WHERE action='admin_link_chat' AND actor='fluxer:999999' AND drv_id=2").fetchone():
        raise RuntimeError("Audit amministrativo assente")
    print("Test account simulati e associazioni amministrative OK")
    c.execute("CREATE TEMP TABLE fluxer_player_links (LIKE public.fluxer_player_links) ON COMMIT DROP")
    c.execute("ALTER TABLE pg_temp.drv_legacy_links ALTER COLUMN linked_at SET DEFAULT now()")
    c.execute("""INSERT INTO players(id,external_id,display_name,xp,rating,created_at,updated_at)
      VALUES (11,'arma3:alpha','Alpha',300,1000,now(),now()),
             (12,'arma3:alpha old','Alpha Old',40,1000,now(),now()),
             (13,'reforger:alpha','Alpha',170,1000,now(),now())""")
    assoc('1 arma3 Alpha Old','Anteprima')
    assoc('1 arma3 #12 conferma','Riservato',False)
    assoc('1 arma3 #11 conferma','300')
    assoc('1 arma3 #12 conferma','340')
    assoc('2 arma3 #12 conferma','già associata')
    assoc('1 arma3 #12 conferma','già associata')
    assoc('1 reforger #13 conferma','510')
    test('fluxer','111111','','XP storici: 510')
    if c.execute("SELECT count(*) AS n FROM drv_identity_audit WHERE action='link_alias'").fetchone()['n']!=3:
        raise RuntimeError("Audit alias errato")
    print("Test nickname multipli OK")
