"""DRV 0.4. La CLI non assegna ruoli ai membri."""
from drv_site import SITE
import json
import logging
import os
from pathlib import Path
import sys
import time

GUILD = SITE['discord_guild']
SOURCE = SITE['fluxer_guild']
ROOT=Path("DRV-Qual-04")
MAP=Path(__file__).resolve().parent/"config"/"discord_qualification_roles.json"
log=logging.getLogger("drv.qual")
CATALOG = SITE['fluxer_qualifications']

def config():
    import yaml
    if os.environ.get("DISCORD_GUILD_ID","").strip()!=GUILD or os.environ.get("DRV_ROSTER_SOURCE_GUILD","").strip()!=SOURCE:
        raise ValueError("Verificare server Discord e sorgente roster")
    cfg=yaml.safe_load(Path(os.getenv("DRV_CONFIG","config/config.yml")).read_text())
    actual=cfg["community"]["war_room"]["qualification_role_ids"]
    if {str(k):str(v) for k,v in actual.items()}!=CATALOG:
        raise ValueError("Catalogo Fluxer cambiato")

def inspect(roles,bot,xp):
    byid={str(r["id"]):r for r in roles}
    own=[byid[str(i)] for i in [GUILD,*bot["roles"]]]
    perms=0
    for r in own:
        perms|=int(r["permissions"])
    if not perms & (8|(1<<28)):
        raise ValueError("Manca Gestisci ruoli")
    def order(r):
        return str(r["id"])!=GUILD,int(r["position"]),-int(r["id"])
    top=max(map(order,own))
    mapping={}
    for name in CATALOG:
        hits=[r for r in roles if r["name"].strip().casefold()==name.casefold()]
        if not hits:
            continue
        r=hits[0]
        rid=str(r["id"])
        if (len(hits)!=1 or r["name"]!=name or rid in xp or rid==GUILD or r["managed"]
                or int(r["permissions"]) or order(r)>=top or not rid.isdigit()):
            raise ValueError("Ruolo ambiguo o non gestibile: "+name)
        mapping[name]=rid
    if len(set(mapping.values()))!=len(mapping):
        raise ValueError("ID duplicati")
    return mapping

def read_state(db):
    with db.connection() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        c.execute("SET LOCAL statement_timeout='5s'")
        data={}
        for r in c.execute("""SELECT i.account_id,m.drv_id FROM public.drv_members m
            JOIN public.drv_identities i USING(drv_id) WHERE m.merged_into IS NULL
            AND i.provider='discord' ORDER BY m.drv_id"""):
            uid=str(r["account_id"])
            if not uid.isascii() or not uid.isdigit() or uid in data:
                raise ValueError("Identità discord ambigua")
            data[uid]=(r["drv_id"],set(),set())
        index={n:(active,revoked) for n,active,revoked in data.values()}
        for r in c.execute("SELECT drv_id,qualification FROM public.drv_qualifications WHERE guild=%s",(SOURCE,)):
            if r["drv_id"] in index:
                index[r["drv_id"]][0].add(r["qualification"])
        for r in c.execute("""SELECT DISTINCT ON (drv_id,qualification) drv_id,qualification,action
           FROM public.drv_qualification_audit WHERE guild=%s AND action IN ('import','grant','revoke')
           ORDER BY drv_id,qualification,id DESC""",(SOURCE,)):
            if r["drv_id"] in index and r["action"]=="revoke":
                index[r["drv_id"]][1].add(r["qualification"])
        for active,revoked in index.values():
            if active & revoked or (active|revoked)-CATALOG.keys():
                raise ValueError("Registro qualifiche incoerente")
        return data

def plan(mapping,held,state):
    n,active,revoked=state
    changes=[]
    for name,rid in mapping.items():
        if name in active and rid not in held:
            changes.append(("PUT",name,rid))
        elif rid in held and name in revoked:
            changes.append(("DELETE",name,rid))
        elif rid in held and name not in active:
            log.warning("DRV-%06d %s presente senza revoca esplicita, conservato",n,name)
    return changes

def context(roles,bot,xp):
    from database.db import Database
    config()
    mapping=inspect(roles,bot,xp)
    if set(mapping)!=set(CATALOG) or json.loads(MAP.read_text())!={"guild":GUILD,"roles":mapping}:
        raise ValueError("Mappa qualifiche incompleta o ID cambiati")
    return mapping,read_state(Database())

def member(ctx,api,path,row,held,write):
    mapping,data=ctx
    uid=row["user_id"]
    state=data.get(uid)
    if not state or state[0]!=row["drv_id"]:
        raise ValueError("Associazione cambiata")
    changes=plan(mapping,set(held),state)
    if changes or not write:
        log.info("%s DRV-%06d %s","SYNC" if write else "PROVA",state[0],changes or "allineato")
    if changes and write:
        from database.db import Database
        if read_state(Database()).get(uid)!=state:
            raise ValueError("Stato cambiato, attendo nuovo ciclo")
        for method,_,rid in changes:
            api(method,path+"/roles/"+rid)
        check=api("GET",path)
        if not check or plan(mapping,set(check["roles"]),state):
            raise ValueError("Aggiornamento da verificare al prossimo ciclo")
        log.info("DRV-%06d modifiche verificate %d",state[0],len(changes))

def prepare():
    src=Path("drv_roles.py").read_text()
    before='    validate(api("GET", base+"/roles"), api("GET", prefix+me), levels)'
    after='''    roles, bot = api("GET", base+"/roles"), api("GET", prefix+me)
    validate(roles, bot, levels)
    qual = None
    try:
        import drv_qual_04
        qual = drv_qual_04.context(roles, bot, IDS)
    except Exception as exc:
        log.error("Qualifiche sospese: %s", exc if isinstance(exc, ValueError) else type(exc).__name__)'''
    marker='    log.info("Discord account %d, modifiche eseguite %d, esclusi %d", len(members), changed, skipped)'
    if src.count(before)!=1 or src.count(marker)!=1 or "drv_qual_04" in src:
        raise ValueError("Versione drv_roles.py inattesa")
    new=src.replace(before,after).replace(marker,'''        if qual is not None:
            try:
                drv_qual_04.member(qual, api, path, row, member["roles"], write)
            except Exception as exc:
                log.error("Qualifiche %s: %s", label, exc if isinstance(exc, ValueError) else type(exc).__name__)
'''+marker.replace("Discord account","Discord XP account"))
    compile(new,"drv_roles.py","exec")
    ROOT.mkdir(exist_ok=True)
    with (ROOT/"drv_roles.original.py").open("x") as f:
        f.write(src)
    (ROOT/"drv_roles.py").write_text(new)
    print("Copia pronta. Produzione invariata.")

def main():
    args=sys.argv[1:]
    if args==["prepare"]:
        return prepare()
    if args not in (["preview"],["create",GUILD],["check"]):
        sys.exit("preview | create ID_SERVER | check | prepare")
    import requests
    import fcntl
    from drv_roles import IDS
    from database.db import Database
    config()
    base="/guilds/"+GUILD
    with open(__file__,"rb") as lock, requests.Session() as session:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        session.headers["Authorization"]="Bot "+os.environ["DISCORD_BOT_TOKEN"].strip()
        def api(method,path,body=None):
            for attempt in range(3):
                res=session.request(method,"https://discord.com/api/v10"+path,json=body,timeout=12,allow_redirects=False)
                if res.status_code==429 and attempt<2:
                    delay=float(res.json()["retry_after"])
                    if 0<=delay<=60:
                        time.sleep(delay+0.25)
                        continue
                if res.status_code not in (200,201):
                    raise RuntimeError(f"{method} HTTP {res.status_code}")
                return res.json()
        me=api("GET","/users/@me")["id"]
        def load():
            roles=api("GET",base+"/roles")
            bot=api("GET",base+"/members/"+me)
            return inspect(roles,bot,IDS)
        mapping=load()
        if MAP.exists() and json.loads(MAP.read_text())!={"guild":GUILD,"roles":mapping}:
            raise ValueError("Mappa salvata diversa, operazione sospesa")
        data=read_state(Database())
        for name in CATALOG:
            print(name,mapping.get(name,"da creare"))
        if args[0]=="create":
            for name in reversed(CATALOG):
                if name not in mapping:
                    r=api("POST",base+"/roles",dict(name=name,permissions="0",hoist=False,mentionable=False))
                    mapping[name]=str(r["id"])
                    print("Creato",name,r["id"],flush=True)
                    time.sleep(1)
            if mapping!=load():
                raise ValueError("Verificare nuovamente i ruoli")
            ROOT.mkdir(exist_ok=True)
            if not MAP.exists():
                with MAP.open("x") as f:
                    json.dump({"guild":GUILD,"roles":mapping},f,indent=2)
            print("Mappa salvata",MAP)
        if args==["check"] and not MAP.exists():
            raise ValueError("Mappa assente")
        for uid,state in data.items():
            path=base+"/members/"+uid
            m=api("GET",path)
            if m["user"]["id"]!=uid or m["user"].get("bot"):
                raise ValueError("Account inatteso")
            print("DRV-%06d"%state[0],"attive",sorted(state[1]),"azioni su ruoli esistenti",plan(mapping,set(m["roles"]),state))
        print("Account esaminati",len(data),"· nessuna modifica ai membri")

if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    main()
