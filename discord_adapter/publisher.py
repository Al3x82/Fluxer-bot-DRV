import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from fluxer.players import players_text, safe_text

HELP = """**Drunken Reapers Veterans · Comandi**
`.status` — stato dei tre server
`.players` — giocatori e utenti TeamSpeak
`.players arma3` · `.players reforger` · `.players ts` — filtra per server
`.help` — mostra questa guida"""
MISSING = "⚠️ Monitor DRV non disponibile. Verificare il file di stato e i permessi."
TITLE = "🖥️ **DRV SERVER STATUS**\n"
log = logging.getLogger("discord.drv")


def status(path, age):
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        stamp = datetime.fromisoformat(state["generated_at"])
        delta = (datetime.now(timezone.utc)-stamp).total_seconds()
        if delta < -60 or not isinstance(state["servers"], dict):
            raise ValueError
        if delta > age:
            return f"⚠️ Monitor fermo o in ritardo · ultimi dati <t:{int(stamp.timestamp())}:R>"
        sections = []
        indent = "　"
        for key,title in (("ARMA3","Arma 3"),("REFORGER","Reforger"),("TEAMSPEAK","TeamSpeak")):
            d = state["servers"].get(key)
            rows, names = [], []
            sections.append((rows,names))
            if not isinstance(d,dict) or not isinstance(d.get("online"),bool):
                rows.append(f"⚪ **{title}** — dati assenti")
                continue
            if not d["online"]:
                rows.append(f"🔴 **{title}** — OFFLINE")
                continue
            rows.append(f"🟢 **{title}** — ONLINE")
            def field(k,limit=12):
                v = d.get(k)
                return "N/D" if v is None else " ".join(str(v).split()).replace("`","’").replace("@","＠")[:limit]
            count = field("players")
            ping = field("latency")
            if ping != "N/D":
                ping += " ms"
            if key != "TEAMSPEAK":
                if d.get("max_players") is not None:
                    count += "/" + field("max_players")
                rows.extend([f"{indent}👥 Players: `{count}`",
                             f"{indent}🗺️ Map: `{field('map',72)}`",
                             f"{indent}📡 Ping: `{ping}`"])
                players = d.get("player_names") or []
                if players and d.get("player_query_ok"):
                    rows.append(indent+"👤 **Giocatori online**")
                    names.extend(indent*2+"• "+safe_text(n) for n in players)
                else:
                    rows.append(indent+"👤 "+("Nessun giocatore online" if d.get("players")==0 else "Nomi non disponibili"))
            else:
                rows.extend([f"{indent}👥 Utenti: `{count}`",
                             f"{indent}🏠 Stanze: `{field('channels')}`",
                             f"{indent}📡 Ping: `{ping}`","","👤 **Utenti online**"])
                groups = {}
                for user in d.get("users") or []:
                    groups.setdefault(user.get("channel") or "N/D",[]).append(user.get("nickname") or "N/D")
                if not groups:
                    rows.append(indent+("Nessun utente online" if d.get("players")==0 else "Nomi non disponibili"))
                for room in sorted(groups,key=str.casefold):
                    for i,n in enumerate(sorted(groups[room],key=str.casefold)):
                        heading = "" if i else f"\n🎙️ **{safe_text(room)}**\n"
                        names.append(heading+indent+"• "+safe_text(n))
        footer = f"\n-# Rilevazione <t:{int(stamp.timestamp())}:R>"
        def render():
            return "\n\n".join("\n".join(rows) for rows,_ in sections)+footer
        def fits():
            return len((TITLE+"\n"+render()).encode("utf-16-le")) <= 4000
        # Reserve all three summaries before distributing space across lists.
        for rows,names in sections:
            if names:
                rows.append(indent+"… altri nomi con `.players`")
        for i in range(max(len(names) for _,names in sections)):
            for rows,names in sections:
                if i>=len(names):
                    continue
                rows.insert(-1,names[i])
                if not fits():
                    rows.pop(-2)
                    names.clear()
                elif i==len(names)-1:
                    rows.pop()
        return render()
    except (OSError,ValueError,TypeError,KeyError,OverflowError,AttributeError):
        return MISSING


def pages(text):
    buf = ""
    for line in text.splitlines():
        if len((buf+line+"\n").encode("utf-16-le")) > 3950 and buf:
            yield buf.rstrip()
            buf = ""
        buf += line+"\n"
    if buf.strip():
        yield buf.rstrip()


import requests


class APIError(Exception):
    def __init__(self,status,code):
        super().__init__(f"HTTP {status}, codice Discord {code}")
        self.status,self.code=status,code


class Publisher:
    def __init__(self,env):
        self.http=requests.Session()
        self.http.trust_env=False
        self.http.headers.update({"Authorization":"Bot "+env["DISCORD_BOT_TOKEN"],
            "User-Agent":"DiscordBot (https://drunkenreapersveterans.org, 0.2.0) DRV"})
        self.guild=env["DISCORD_GUILD_ID"]
        self.channel=env["DISCORD_COMMAND_CHANNEL_ID"]
        self.panel=env["DISCORD_STATUS_CHANNEL_ID"]
        self.path=Path(env.get("STATE_FILE","state/drv-state.json"))
        self.file=Path(env.get("STATE_DIRECTORY","state"))/f"discord-{self.guild}-{self.panel}.id"
        self.mid=self.file.read_text().strip() if self.file.exists() else None
        if self.mid and not self.mid.isdecimal():
            raise ValueError("ID pannello non valido")
        self.last=None
        self.edited=self.wait=0
        self.valid=set()
        self.age=int(env.get("DISCORD_MAX_AGE",120))

    def api(self,method,path,body=None):
        for attempt in range(3):
            time.sleep(max(0,self.wait-time.monotonic()))
            r=self.http.request(method,"https://discord.com/api/v10"+path,
                json=body,timeout=(5,10),allow_redirects=False)
            try:
                data=r.json()
            except ValueError:
                data={}
            if r.status_code==429:
                delay=float(data.get("retry_after",r.headers.get("Retry-After",10)))
                self.wait=time.monotonic()+max(1,delay)
                if attempt<2:
                    continue
            if r.headers.get("X-RateLimit-Remaining")=="0":
                self.wait=max(self.wait,time.monotonic()+float(r.headers.get("X-RateLimit-Reset-After",1)))
            if not 200<=r.status_code<300:
                raise APIError(r.status_code,data.get("code","-"))
            return data

    def send(self,cid,text,mid=None):
        base="/channels/"+cid
        if cid not in self.valid:
            if self.api("GET",base).get("guild_id")!=self.guild:
                raise ValueError("Canale esterno al server DRV")
            self.valid.add(cid)
        return self.api("PATCH" if mid else "POST",base+"/messages"+("/"+mid if mid else ""),
                        {"content":text,"allowed_mentions":{"parse":[]}})

    def update(self):
        body=TITLE+"\n"+status(self.path,self.age)
        summary=body.split("\n-#")[0]
        if summary==self.last and time.monotonic()-self.edited<300:
            return
        if self.mid:
            try:
                self.send(self.panel,body,self.mid)
            except APIError as exc:
                if (exc.status,exc.code)!=(404,10008):
                    raise
                self.mid=None
        if not self.mid:
            self.mid=self.send(self.panel,body)["id"]
            log.info("Creato pannello %s",self.mid)
        if not self.file.exists() or self.file.read_text().strip()!=self.mid:
            tmp=self.file.with_suffix(".tmp")
            tmp.write_text(self.mid)
            tmp.replace(self.file)
        self.last,self.edited=summary,time.monotonic()

    def reply(self,args):
        if args[0]==".players":
            text=players_text(self.path,args[1:],max_age=self.age)
        elif args[0]==".status":
            text=TITLE+"\n"+status(self.path,self.age)
        else:
            text=HELP
        for line in pages(text):
            self.send(self.channel,line)
