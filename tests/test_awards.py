import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from test_cards import DB
from drv_cards import members,render
from drv_awards import parse,record,command,GUILD
from xp.drv_clock import pay

class Test(unittest.TestCase):
    def setUp(self):
        self.db=DB()
        self.db.db.create_function("pg_advisory_xact_lock",1,lambda x:1)
    def award(self,k='a',n=7,x=50):
        return record(self.db,k,'123',n,x,'test')
    def test_discord_only(self):
        self.award()
        self.award()
        self.award('b',7,-10)
        m=members(self.db,'g')[7]
        self.assertEqual(m['xp'],40)
        self.assertIn('+40',render(m)['content'])
    def test_alias(self):
        self.award(n=2)
        self.assertEqual(members(self.db,'g')[2]['xp'],720)
        self.assertEqual(self.db.execute("select sum(xp) as x from players").fetchone()['x'],670)
    def test_invalid(self):
        self.award(n=2,x=-1)
        self.award(n=99)
        self.assertFalse(self.db.execute('select * from drv_admin_xp').fetchall())
        for s in ['award 1 0 prova','award 1 10001 prova','award 1 20']:
            self.assertIsNone(parse(s.split()))
        self.assertEqual(parse('award DRV-000001 50 evento'.split()),(1,50,'evento'))
    def test_access(self):
        bot=Mock()
        bot.is_admin.return_value=False
        self.assertIn('Riservato',command(bot,dict(author=dict(id='5'),id='123456',guild_id=GUILD),[]))
        bot.db.connection.assert_not_called()
    def test_cap(self):
        c=Mock()
        c.execute.return_value.fetchone.side_effect=[dict(earned=350),dict(bonus=50)]
        pay(c,SimpleNamespace(daily_cap_timezone='Europe/Rome',daily_cap=400,game_interval_xp=10),1,{},1,1)
        self.assertEqual(c.execute.call_count,2)
