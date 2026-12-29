import json
import logging
import os
import queue
import random
import sys
import threading
import time
import websocket
from database.db import Database
from identity.commands import handle
from drv_progress import COMMANDS, reply as progress_reply
from discord_adapter import publisher
publisher.HELP += "\n`.drv` · profilo DRV · `.drv id` · `.drv conferma DRV-ID` · `.drv collega fluxer ID` · `.drv annulla`"
publisher.HELP += "\n`.xp` · progressione · `.rank` · posizione · `.top [arma3|reforger] [N]` · `.leaderboard`"
publisher.HELP += "\n`.qualifiche` · profilo personale · `.qualifiche lista` · `.qualifiche profilo DRV-000001`"
from discord_adapter.publisher import Publisher, APIError, status, MISSING

log=logging.getLogger("drv")
BASE="wss://gateway.discord.gg"


def channel_rules(env):
    raw=env.get("DISCORD_COMMAND_CHANNEL_IDS",env.get("DISCORD_COMMAND_CHANNEL_ID",""))
    result={}
    supported={"help","players","status","drv","qualifiche"} | COMMANDS
    for index,item in enumerate(raw.split(","),1):
        cid,sep,commands=item.strip().partition(":")
        cid=cid.strip()
        if not (cid.isascii() and cid.isdecimal() and len(cid)<=20 and cid[0]!="0"):
            raise SystemExit(f"DISCORD_COMMAND_CHANNEL_IDS: ID non valido in posizione {index}")
        allowed={x.strip().lower().removeprefix(".") for x in commands.split("+")} if sep else supported
        if not allowed<=supported or cid in result:
            raise SystemExit(f"DISCORD_COMMAND_CHANNEL_IDS: comando non valido o canale ripetuto in posizione {index}")
        result[cid]=frozenset(allowed)
    return result


class Client:
    def __init__(self,env):
        self.token=env.get("DISCORD_BOT_TOKEN","").strip()
        if not self.token or "/" in self.token or " " in self.token:
            raise SystemExit("Verificare DISCORD_BOT_TOKEN")
        for field in ("GUILD","STATUS_CHANNEL"):
            key="DISCORD_"+field+"_ID"
            if not env.get(key,"").isdigit() or int(env[key])<=0:
                raise SystemExit("Verificare "+key)
        self.rules=channel_rules(env)
        self.pub=Publisher(dict(env,DISCORD_COMMAND_CHANNEL_ID=next(iter(self.rules))))
        for cid,allowed in self.rules.items():
            log.info("Canale comandi %s: %s",cid,", ".join(sorted(allowed)))
        self.interval=max(15,int(env.get("DISCORD_INTERVAL",30)))
        self.commands=queue.Queue(32)
        self.cool={}
        self.ready=threading.Event()
        self.reset()

    def reset(self):
        self.session=self.seq=None
        self.url=BASE

    def dispatch(self,event,data):
        if event=="READY":
            self.session=data["session_id"]
            self.url=data["resume_gateway_url"]
        if event in ("READY","RESUMED"):
            log.info("Discord %s",event)
            self.ready.set()
            return
        if data.get("guild_id")!=self.pub.guild:
            return
        if event=="MESSAGE_DELETE" and data.get("id")==self.pub.mid:
            self.pub.last=None
        if event!="MESSAGE_CREATE":
            return
        cid=data.get("channel_id")
        from war_shared import DC,DG
        war_channel=(os.getenv("DISCORD_WAR_JOIN","0")=="1" and cid==DC and self.pub.guild==DG and os.getenv("DISCORD_WAR_ROOM_CHANNEL_ID","").strip()==DC)
        if not war_channel and cid not in self.rules:
            return
        user=data.get("author",{})
        args=(data.get("content") or "").casefold().split()
        if user.get("bot") or data.get("webhook_id") or not args or not user.get("id"):
            return
        if war_channel:
            if args[0]!=".war" or not data.get("id"):
                return
        elif args[0] not in (".players",".status",".help",".drv",".xp",".rank",".leaderboard",".top",".qualifiche"):
            return
        cid=data["channel_id"]
        if not war_channel and args[0][1:] not in self.rules[cid]:
            return
        now=time.monotonic()
        self.cool={k:v for k,v in self.cool.items() if v>now}
        if user["id"] not in self.cool and not self.commands.full():
            self.cool[user["id"]]=now+3
            if war_channel:
                parts=data["content"].split(maxsplit=1)
                self.commands.put_nowait((cid,str(user["id"]),[".war",str(data["id"]),parts[1] if len(parts)>1 else ""]))
            else:
                self.commands.put_nowait((cid,str(user["id"]),data["content"].split()))

    def respond(self,job):
        cid,uid,args=job
        cmd=args[0].lower()
        if cmd==".war":
            from war_shared import reply
            reply(Database(),self.pub,cid,uid,args[1],args[2])
        elif cmd[1:] in COMMANDS:
            result=progress_reply(Database(),"discord",uid,cmd[1:],args[1:]) if os.getenv("DATABASE_URL") else "DATABASE_URL assente"
            self.pub.send(cid,result)
        elif cmd==".qualifiche":
            from drv_cards import qualification_reply
            try:
                result=qualification_reply(Database(),os.getenv("DRV_ROSTER_SOURCE_GUILD","").strip(),uid,args[1:])
            except Exception as exc:
                log.error("Qualifiche: %s",type(exc).__name__)
                result="Qualifiche temporaneamente non disponibili."
            self.pub.send(cid,result)
        elif cmd==".drv":
            if not os.getenv("DATABASE_URL"):
                result="Connessione Identity da configurare."
            else:
                result=handle(Database(),"discord",uid,args[1:])
            self.pub.send(cid,result)
        elif cmd==".help" and len(self.rules[cid])<9:
            self.pub.send(cid,"**Comandi in questo canale**\n"+" · ".join(f"`.{x}`" for x in sorted(self.rules[cid])))
        else:
            # Only the single publisher thread calls reply and update.
            previous=self.pub.channel
            try:
                self.pub.channel=cid
                self.pub.reply([x.casefold() for x in args])
            finally:
                self.pub.channel=previous

    def publish(self):
        due=roster_due=war_due=0
        channel=os.getenv("DISCORD_ROSTER_CHANNEL_ID","").strip()
        source=os.getenv("DRV_ROSTER_SOURCE_GUILD","").strip()
        while self.ready.wait():
            try:
                if time.monotonic()>=due:
                    due=time.monotonic()+self.interval
                    self.pub.update()
                elif os.getenv("DISCORD_WAR_ROOM_CHANNEL_ID") and time.monotonic()>=war_due:
                    war_due=time.monotonic()+30
                    try:
                        from drv_war import sync
                        sync(Database(), self.pub)
                    except Exception as exc:
                        log.error("War Room: %s HTTP %s",type(exc).__name__,getattr(exc,"status","-"))
                elif channel and time.monotonic()>=roster_due:
                    roster_due=time.monotonic()+60
                    if not source.isdecimal() or not channel.isdecimal() or channel==self.pub.panel:
                        log.error("Verificare DRV_ROSTER_SOURCE_GUILD e DISCORD_ROSTER_CHANNEL_ID")
                        continue
                    from drv_cards import discord_sync
                    discord_sync(Database(),self.pub,source,channel)
                else:
                    self.respond(self.commands.get(timeout=1))
            except queue.Empty:
                continue
            except APIError as exc:
                log.error("%s",exc)
                time.sleep(3)
            except Exception as exc:
                log.error("Pubblicazione: %s",type(exc).__name__)
                time.sleep(2)

    def connection(self,ws):
        def send(op,d):
            ws.send(json.dumps(dict(op=op,d=d)))
        def read():
            op,raw=ws.recv_data()
            if op==8:
                code=int.from_bytes(raw[:2],"big")
                log.warning("Chiusura %s",code)
                if code in (4004,4010,4011,4012,4013,4014):
                    raise SystemExit(78)
                if code in (4007,4009):
                    self.reset()
                raise ConnectionError
            return json.loads(raw)
        hello=read()
        if hello["op"]!=10:
            raise ConnectionError
        period=hello["d"]["heartbeat_interval"]/1000
        due=time.monotonic()+random.random()*period
        pending=False
        if self.session and self.seq is not None:
            send(6,dict(token=self.token,session_id=self.session,seq=self.seq))
        else:
            send(2,dict(token=self.token,intents=1|512|32768,
                 properties=dict(os="linux",browser="DRV",device="DRV")))
        ws.settimeout(1)
        while True:
            if time.monotonic()>=due:
                if pending:
                    raise TimeoutError
                send(1,self.seq)
                pending=True
                due=time.monotonic()+period
            try:
                msg=read()
            except websocket.WebSocketTimeoutException:
                continue
            op=msg["op"]
            if msg.get("s") is not None:
                self.seq=msg["s"]
            if op==11:
                pending=False
            elif op==1:
                send(1,self.seq)
            elif op==7:
                return
            elif op==9:
                if not msg["d"]:
                    self.reset()
                return
            elif op==0:
                self.dispatch(msg["t"],msg["d"])

    def run(self):
        from drv_roles import start_discord
        start_discord(self.ready)
        threading.Thread(target=self.publish,daemon=True).start()
        delay=6
        while True:
            ws=None
            try:
                ws=websocket.create_connection(self.url.rstrip("/")+"/?v=10&encoding=json",timeout=12)
                self.connection(ws)
            except Exception as e:
                log.warning("Gateway %s",type(e).__name__)
            finally:
                if self.ready.is_set():
                    delay=6
                self.ready.clear()
                if ws:
                    ws.shutdown()
            time.sleep(delay+random.random())
            delay=min(90,delay*2)


if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    if sys.argv[1:] == ["--check-identity"]:
        try:
            with Database().connection() as c:
                c.execute("SET TRANSACTION READ ONLY")
                for table in ("drv_members","drv_identities","drv_identity_requests","drv_legacy_links","players"):
                    c.execute("SELECT * FROM public."+table+" LIMIT 0")
                row=c.execute("""SELECT count(*) AS total,
                   count(*) FILTER (WHERE EXISTS (SELECT 1 FROM drv_identities i WHERE i.drv_id=m.drv_id AND i.provider='discord')
                   AND NOT EXISTS (SELECT 1 FROM drv_identities i WHERE i.drv_id=m.drv_id AND i.provider='fluxer')) AS solo
                   FROM drv_members m WHERE merged_into IS NULL""").fetchone()
                print("Identity OK | Profili:",row["total"],"| Solo Discord:",row["solo"])
        except Exception as exc:
            sys.exit("Verificare DATABASE_URL e schema Identity: "+type(exc).__name__)
    elif sys.argv[1:] == ["--check"]:
        app=Client(os.environ)
        if status(app.pub.path,app.pub.age)==MISSING:
            raise SystemExit("JSON non leggibile o non valido")
        print(status(app.pub.path,app.pub.age))
    elif sys.argv[1:]:
        sys.exit("Uso: discord_main.py [--check | --check-identity]")
    else:
        Client(os.environ).run()
