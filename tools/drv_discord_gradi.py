"""Bootstrap manuale dei ruoli XP. Nessuna assegnazione ai membri."""
import argparse
import os
import time
import fcntl
import sys
from xp.levels import LEVEL_THRESHOLDS

def plan(roles, owned, guild, levels):
    if [n for n,_,_ in levels] != list(range(1,11)):
        raise ValueError('Servono i livelli 1-10')
    if len({s.strip().casefold() for _,s,_ in levels}) != 10:
        raise ValueError('Nomi dei gradi non univoci')
    own = [r for r in roles if r['id'] in {guild,*owned}]
    perms = 0
    for r in own:
        perms |= int(r['permissions'])
    highest = max(r['position'] for r in own)
    allowed = bool(perms & ((1<<28)|8))
    result = []
    for n,name,_ in levels:
        hits = [r for r in roles if r['name'].strip().casefold()==name.strip().casefold()]
        if len(hits)>1:
            raise ValueError('Ruolo duplicato: '+name)
        if hits:
            r = hits[0]
            if (r['id']==guild or r['managed'] or int(r['permissions']) or
                    r['position']>=highest or r['name']!=name):
                raise ValueError('Verificare nome, permessi e posizione di '+name)
        result.append((n,name,hits[0]['id'] if hits else None))
    return allowed,result

def run(guild,write,api):
    base='/guilds/'+guild
    path=base+'/roles'
    uid=api('/users/@me')['id']
    def read():
        owned=api(base+'/members/'+uid)['roles']
        return plan(api(path),owned,guild,LEVEL_THRESHOLDS)
    allowed,rows=read()
    print('Server',guild,'| gestione ruoli',allowed)
    for n,name,rid in rows:
        print(n,name,rid or 'da creare')
    if not allowed:
        raise ValueError('Manca Gestisci ruoli')
    if write:
        # Inserimento dal grado più alto, senza riordinare i ruoli esistenti.
        for n,name,rid in reversed(rows):
            if rid:
                continue
            created=api(path,dict(name=name,permissions='0',hoist=False,mentionable=False))
            if created['name']!=name or int(created['permissions']) or created['managed']:
                raise ValueError('Risposta inattesa per '+name)
            print('Creato',name,created['id'],flush=True)
            time.sleep(1)
        allowed,rows=read()
        if not allowed or any(not row[2] for row in rows):
            raise ValueError('Verifica finale incompleta')
    if all(row[2] for row in rows):
        print('DISCORD_XP_ROLE_IDS='+','.join(row[2] for row in rows))

def main():
    import requests
    parser=argparse.ArgumentParser()
    parser.add_argument('--create',metavar='GUILD_ID')
    args=parser.parse_args()
    guild=os.environ['DISCORD_GUILD_ID'].strip()
    if not guild.isascii() or not guild.isdigit() or (args.create is not None and args.create!=guild):
        raise ValueError('Controllare ID server')
    session=requests.Session()
    session.headers.update(Authorization='Bot '+os.environ['DISCORD_BOT_TOKEN'].strip())
    def api(path,body=None):
        for attempt in range(3):
            res=session.request('GET' if body is None else 'POST',
                'https://discord.com/api/v10'+path,json=body,timeout=15,allow_redirects=False)
            if res.status_code==429 and attempt<2:
                delay=float(res.json()['retry_after'])
                if 0<=delay<=60:
                    time.sleep(delay+0.3)
                    continue
            if res.status_code not in (200,201):
                raise RuntimeError('HTTP '+str(res.status_code))
            return res.json()
    with open(__file__,'rb') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run(guild,args.create is not None,api)

if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print('Stop:',str(exc) if type(exc) in (ValueError,RuntimeError) else type(exc).__name__)
        sys.exit('Rieseguire prima in anteprima. I ruoli già creati restano sul server.')
