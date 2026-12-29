import sys
from database.db import Database
DDL="""
CREATE TABLE IF NOT EXISTS public.drv_identity_requests (
 drv_id bigint PRIMARY KEY REFERENCES public.drv_members(drv_id),
 source_provider text NOT NULL CHECK(source_provider IN ('fluxer','discord')),
 source_id text NOT NULL,
 target_id text NOT NULL,
 expires_at timestamptz NOT NULL
)
"""
def setup(db,apply):
    with db.connection() as c:
        c.execute("SET LOCAL lock_timeout='2s'")
        c.execute(DDL)
        c.execute("SELECT drv_id,source_provider,source_id,target_id,expires_at FROM public.drv_identity_requests LIMIT 0")
        for table in ('drv_members','drv_identities','drv_legacy_links','drv_identity_audit'):
            c.execute('SELECT drv_id FROM public.'+table+' LIMIT 0')
        if not apply:
            from identity.check import check
            check(c)
        if apply:
            c.commit()
            print("Tabella richieste DRV pronta")
        else:
            c.rollback()
            print("Prova OK, rollback eseguito")
if __name__=="__main__":
    if sys.argv[1:] not in (['apply'],['rehearse']):
        sys.exit("Uso: identity_setup.py rehearse oppure apply")
    setup(Database(),sys.argv[1]=='apply')
