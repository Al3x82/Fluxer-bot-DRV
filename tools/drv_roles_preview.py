"""Anteprima ruoli DRV. Solo GET e transazione READ ONLY."""
import os
import sys
import time

def inspect_roles(get, guild, levels, configured, members):
    base = '/guilds/' + guild
    roles = {str(r['id']): r for r in get(base+'/roles')}
    bot = get(base+'/members/'+str(get('/users/@me')['id']))
    owned = [roles[str(i)] for i in [guild, *bot['roles']]]
    top = max(int(r['position']) for r in owned)
    perms = 0
    for r in owned:
        perms |= int(r['permissions'])
    can = bool(perms & (8 | (1 << 28)))
    print('Posizione bot', top, '| gestione ruoli (permessi base)', can)
    mapping = {}
    for level, title, _ in levels:
        ids = ([configured.get(level)] if configured is not None else
               [i for i,r in roles.items() if r['name'].strip().casefold()==title.casefold()])
        if len(ids)!=1 or ids[0] not in roles:
            print(level, title, 'ambiguo' if len(ids)>1 else 'assente o ID errato')
            continue
        i = ids[0]
        r = roles[i]
        problems = []
        if i==guild or r.get('managed'): problems.append('riservato')
        if int(r['permissions']): problems.append('permessi extra')
        if int(r['position'])>=top: problems.append('gerarchia')
        print(level, title, i, repr(r['name']), ', '.join(problems) or 'OK')
        mapping[level] = i
    complete = len(mapping)==len(levels)==len(set(mapping.values()))
    print('Mappa completa e univoca', complete)
    for n, uid, xp, level in members:
        prefix = f'DRV-{n:06d} | {xp} XP | grado previsto {level}'
        if not uid.isascii() or not uid.isdigit():
            print(prefix, 'ID anomalo')
            continue
        try:
            member = get(base+'/members/'+uid)
        except Exception as e:
            print(prefix, 'lettura fallita', type(e).__name__, getattr(e,'status_code',''))
            continue
        if member.get('user',{}).get('bot'):
            print(prefix, 'bot escluso')
            continue
        held = set(map(str,member['roles']))
        current = sorted(k for k,v in mapping.items() if v in held)
        print(prefix, '| gradi rilevati', current,
              '|', 'mappa incompleta' if not complete else 'allineato' if current==[level] else 'differenza')
    print('Account esaminati', len(members))

def main(provider):
    from database.db import Database
    from drv_progress import snapshot, settings
    from xp.levels import level_for_xp, LEVEL_THRESHOLDS
    with Database().connection() as c:
        people = snapshot(c, settings()[1])
        members = []
        for row in c.execute("SELECT drv_id, account_id FROM public.drv_identities WHERE provider=%s ORDER BY drv_id",(provider,)):
            n = row['drv_id']
            if n not in people:
                raise ValueError('Profilo non attivo')
            xp = people[n]['xp']
            members.append((n,str(row['account_id']),xp,level_for_xp(xp)))
    if provider=='fluxer':
        from bot_main import load_config
        from fluxer.bot_client import FluxerBotClient
        client = FluxerBotClient(None)
        guild = os.environ.get('FLUXER_BOT_GUILD_ID') or os.environ['FLUXER_GUILD_ID']
        cfg = load_config()['community']['roles']
        mapping = {int(k):str(v) for k,v in cfg['level_role_ids'].items()}
        def get(path):
            return client.api_request('GET',path)
    else:
        import requests
        guild = os.environ['DISCORD_GUILD_ID']
        mapping = None
        session = requests.Session()
        session.headers['Authorization']='Bot '+os.environ['DISCORD_BOT_TOKEN'].strip()
        def get(path):
            for attempt in range(2):
                response = session.get('https://discord.com/api/v10'+path,timeout=12,allow_redirects=False)
                if response.status_code==429 and not attempt:
                    delay=float(response.json()['retry_after'])
                    if 0<=delay<=15:
                        time.sleep(delay+0.2)
                        continue
                if response.status_code!=200:
                    error=RuntimeError()
                    error.status_code=response.status_code
                    raise error
                return response.json()
    if not guild.isascii() or not guild.isdigit():
        raise ValueError('Guild')
    print(provider, 'simulation GET')
    inspect_roles(get,guild,LEVEL_THRESHOLDS,mapping,members)

if __name__=='__main__':
    if sys.argv[1:] not in (['fluxer'],['discord']):
        sys.exit('Usage: drv_roles_preview.py fluxer|discord')
    try:
        main(sys.argv[1])
    except Exception as exc:
        sys.exit(f'Interrotto: {type(exc).__name__} {getattr(exc,"status_code","")} riga {exc.__traceback__.tb_next.tb_lineno if exc.__traceback__.tb_next else "?"}')
