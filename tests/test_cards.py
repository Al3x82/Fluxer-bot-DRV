import sqlite3,unittest
from unittest.mock import Mock
from drv_cards import members,render,deliver

class DB:
    def __init__(self):
        self.db=sqlite3.connect(':memory:')
        self.db.row_factory=lambda c,row:dict(zip([x[0] for x in c.description],row))
        self.db.executescript("""
        create table drv_qualifications(guild,drv_id,qualification);
        create table drv_admin_xp(message_id primary key,guild_id,actor_id,drv_id,amount,reason);
        create table drv_members(drv_id,display_name,merged_into);
        insert into drv_members values(2,'Fr3eMan',null),(7,'Luca',null);
        create table drv_identities(drv_id,account_id,provider);
        insert into drv_identities values(2,'f','fluxer'),(7,'d','discord');
        create table drv_legacy_links(drv_id,external_id);
        insert into drv_legacy_links values(2,'arma3:a'),(2,'arma3:b'),(2,'reforger:c');
        create table players(external_id,xp,display_name);
        insert into players values('arma3:a',500,'A'),('arma3:b',160,'B'),('reforger:c',10,'C');
        create table game_sessions(external_id,active_seconds);
        insert into game_sessions values('arma3:a',120),('arma3:a',480);
        create table drv_roster_awards(guild_id,code,user_id,awarded_at);
        create table drv_roster_events(guild_id,code,title,kind,game,sticker_url);
        insert into drv_roster_awards values('g','x','f',1);
        insert into drv_roster_events values('g','x','Test','mission','arma3','https://example.org/a.png');
        create table drv_card_delivery(platform,guild,channel,drv_id,message_id,digest,primary key(platform,guild,channel,drv_id));
        """)
    def connection(self):return self
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def commit(self):self.db.commit()
    def execute(self,q,a=()):return self.db.execute(q.replace('public.','').replace('%s','?').replace(' FOR UPDATE',''),a)

class Tests(unittest.TestCase):
    def setUp(self):
        self.db=DB()
        self.m=members(self.db,'g')
        self.key=('discord','g','c',7)
    def test_xp(self):
        self.assertEqual(self.m[2]['xp'],670)
        self.assertIn('0h 10m',render(self.m[2])['content'])
    def test_qual_discord(self):
        self.db.execute("insert into drv_qualifications values ('g',7,'Medico'),('other',7,'Pilota')")
        text=render(members(self.db,'g')[7])['content']
        self.assertIn('Medico',text)
        self.assertNotIn('Pilota',text)
        self.assertNotIn('Qualifiche e riconoscimenti non disponibili',text)

    def test_discord_only(self):
        self.assertIn('DRV-000007',render(self.m[7])['content'])
    def test_awards(self):
        self.assertEqual(len(render(self.m[2],['Medico'])['embeds']),1)
    def test_reuse(self):
        send=Mock()
        deliver(self.db,('fluxer','g','c',2),{},send,'555')
        send.assert_called_once_with('555',{})
    def test_idempotent(self):
        send=Mock(return_value={'id':'444'})
        for d in ('a','a','b'):
            deliver(self.db,self.key,{},send,digest=d)
        self.assertEqual(send.call_count,2)
        self.assertEqual(send.call_args.args[0],'444')
    def test_timeout(self):
        with self.assertRaises(TimeoutError):
            deliver(self.db,self.key,{},Mock(side_effect=TimeoutError))
        self.assertEqual(deliver(self.db,self.key,{},Mock()),'pending')
