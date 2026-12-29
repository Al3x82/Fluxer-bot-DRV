import os,sys,yaml
from pathlib import Path
from database.db import Database
from drv_cards import members,render,DDL
from fluxer.players import safe_text

if sys.argv[1:] not in (['preview'],['init'],['audit']):
    sys.exit('Uso: roster_check.py preview | init | audit')
guild=os.getenv('FLUXER_BOT_GUILD_ID') or os.environ['FLUXER_GUILD_ID']
cfg=yaml.safe_load(Path(os.getenv('DRV_CONFIG','config/config.yml')).read_text())
channel=str(cfg['community']['roster']['channel_id'])
with Database().connection() as c:
    if sys.argv[1]!='init':
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
    c.execute("SET LOCAL lock_timeout='2s'")
    c.execute("SET LOCAL statement_timeout='15s'")
    print('DRV_ROSTER_SOURCE_GUILD='+guild)
    people=members(c,guild)
    if not people:
        sys.exit('Nessun membro attivo')
    ids={m['fx']:n for n,m in people.items() if m['fx']}
    cards=c.execute('SELECT * FROM drv_roster_messages WHERE guild_id=%s AND channel_id=%s',(guild,channel)).fetchall()
    if any(x['user_id'] not in ids or x['status']!='active' or not x['message_id'] for x in cards):
        sys.exit('Schede precedenti non allineate')
    print('Profili',len(people),'· messaggi da conservare',len(cards))
    for m in people.values():
        card=render(m)
        if sys.argv[1]=='preview':
            print(card['content'])
            print('Distintivi:',[safe_text(e['title']) for e in card['embeds']])
    if sys.argv[1]=='init':
        if not cards:
            sys.exit('Nessuna scheda precedente. Verifica il canale.')
        c.execute(DDL)
        for x in cards:
            key=('fluxer',guild,channel,ids[x['user_id']])
            c.execute("""INSERT INTO drv_card_delivery(platform,guild,channel,drv_id,message_id)
              VALUES(%s,%s,%s,%s,%s) ON CONFLICT(platform,guild,channel,drv_id) DO NOTHING""",(*key,x['message_id']))
            row=c.execute('SELECT message_id FROM drv_card_delivery WHERE platform=%s AND guild=%s AND channel=%s AND drv_id=%s',key).fetchone()
            if row['message_id']!=x['message_id']:
                sys.exit('ID messaggio in conflitto. Rollback.')
        c.commit()
        print('Inizializzazione OK. Nessuna pubblicazione.')
    if sys.argv[1]=='audit':
        print('Schede generate:',c.execute('SELECT count(*) AS n FROM drv_card_feed WHERE guild=%s',(guild,)).fetchone()['n'])
        for row in c.execute('SELECT platform,channel,drv_id,message_id FROM drv_card_delivery ORDER BY platform,drv_id'):
            print(row['platform'],row['channel'],row['drv_id'],row['message_id'] or 'PENDING')
