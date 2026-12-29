"""Roster regression tests: simulated REST, persistent store boundary."""
import threading
import json
from test_cards import DB

class CardDB(DB):
    def execute(self,q,a=()):
        if q.startswith("SET TRANSACTION"):
            return
        return super().execute(q.replace("::jsonb",""),a)

import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

from fluxer.roster import RosterService, render_card, badge_url


class APIError(Exception):
    def __init__(self, status):
        self.status_code = status


class MemoryStore:
    def __init__(self):
        self.rows = {}
        self.bound = ['200']
        self.available = True
    @contextmanager
    def lock(self, guild):
        yield self.available
    def users(self): return self.bound
    def cards(self, *args): return list(self.rows.values())
    def awards(self, *args): return []
    def reserve(self, guild, channel, user):
        self.rows[user] = {'user_id':user, 'status':'creating','message_id':None}
    def save_message(self, guild, channel, user, message):
        self.rows[user].update(status='active',message_id=message)
    def forget(self, guild, channel, user): del self.rows[user]


class RosterTests(unittest.TestCase):
    def setUp(self):
        s = self.s = RosterService.__new__(RosterService)
        s.guild='100'; s.channel='300'; s.store=MemoryStore(); s._stop=threading.Event()
        self.db=s.store.db=CardDB()
        self.addCleanup(self.db.db.close)
        self.db.db.executescript("""
            DELETE FROM drv_members WHERE drv_id=7;
            UPDATE drv_identities SET account_id='200' WHERE drv_id=2;
            CREATE TABLE drv_card_feed(guild,drv_id,payload,digest,PRIMARY KEY(guild,drv_id));
        """)
        s.commands=Mock()
        s.community=Mock(client=SimpleNamespace(bot_user_id='900'))
        s.community.training.current_qualifications.return_value=[]
        s.community.context.return_value=('800','400')
        s.community.is_staff.return_value=True
        s.community.member.return_value={'user':{'id':'200','bot':False}}
        self.msg={'author':{'id':'800'},'guild_id':'100','channel_id':'400'}
        self.calls=[]
        self.api_failure=None
        def api(method,path,body=None):
            self.calls.append((method,path,body))
            if method=='GET' and path=='/channels/300': return {'guild_id':'100','type':0}
            if self.api_failure and method==self.api_failure[0]: raise self.api_failure[1]
            if method=='POST': return {'id':'500'}
            return {}
        s.community.api.side_effect=api
    def mutations(self): return [c for c in self.calls if c[0]!='GET']
    def test_create_then_edit_same_id_after_restart(self):
        self.s.sync()
        self.assertEqual(self.db.execute('SELECT message_id FROM drv_card_delivery WHERE drv_id=2').fetchone()['message_id'],'500')
        self.calls.clear()
        # A restarted service retains the database mapping, not an in-memory message cache.
        self.s.sync()
        self.assertEqual([(c[0],c[1]) for c in self.mutations()],[('PATCH','/channels/300/messages/500')])
    def test_two_game_profiles_still_one_card(self):
        self.s.sync()
        self.assertEqual(len(self.mutations()),1)
        text=json.dumps(self.mutations()[0][2])
        self.assertIn('Arma 3',text); self.assertIn('Reforger',text)
    def test_deleted_message_recreated(self):
        self.s.sync(); self.calls.clear(); self.api_failure=('PATCH',APIError(404))
        self.s.sync()
        self.assertEqual([c[0] for c in self.mutations()],['PATCH','POST'])
    def test_legacy_replacement_updates_both_ids(self):
        self.db.execute("CREATE TABLE drv_roster_messages(guild_id,channel_id,user_id,message_id,status)")
        self.db.execute("INSERT INTO drv_roster_messages VALUES('100','300','200','444','active')")
        self.s.store.reserve('100','300','200')
        self.s.store.save_message('100','300','200','444')
        self.api_failure=('PATCH',APIError(404))
        self.assertIn('1 aggiornate',self.s.sync())
        for table in ('drv_roster_messages','drv_card_delivery'):
            self.assertEqual(self.db.execute('SELECT message_id FROM '+table).fetchone()['message_id'],'500')

    def test_uncertain_replacement_not_repeated(self):
        self.s.sync()
        api=self.s.community.api.side_effect
        def fail(method,path,body=None):
            if method=='PATCH':
                raise APIError(404)
            if method=='POST':
                raise TimeoutError()
            return api(method,path,body)
        self.s.community.api.side_effect=fail
        with self.assertLogs('drv-roster',level='ERROR'):
            self.s.sync()
        self.s.community.api.side_effect=api
        self.calls.clear()
        self.assertIn('1 da verificare',self.s.sync())
        self.assertEqual(self.mutations(),[])

    def test_forbidden_edit_never_recreates(self):
        self.s.sync(); self.calls.clear(); self.api_failure=('PATCH',APIError(403))
        with self.assertLogs('drv-roster',level='ERROR'): self.s.sync()
        self.assertEqual([c[0] for c in self.mutations()],['PATCH'])
        self.assertEqual(self.db.execute('SELECT message_id FROM drv_card_delivery WHERE drv_id=2').fetchone()['message_id'],'500')
    def test_ambiguous_send_is_not_repeated(self):
        self.api_failure=('POST',TimeoutError())
        with self.assertLogs('drv-roster',level='ERROR'): self.s.sync()
        self.calls.clear(); self.api_failure=None
        self.assertIn('1 da verificare',self.s.sync())
        self.assertEqual(self.mutations(),[])
    def test_cross_process_lock(self):
        self.s.store.available=False; self.s.sync(); self.assertEqual(self.mutations(),[])
    def test_staff_and_human_only(self):
        self.s.community.is_staff.return_value=False
        with self.assertRaises(ValueError): self.s.handle(self.msg,'mission',['list'])
        self.s.community.is_staff.return_value=True
        self.msg['author']['bot']=True
        with self.assertRaises(ValueError): self.s.handle(self.msg,'roster',['sync'])
        self.assertEqual(self.mutations(),[])
    def test_unbind_preserves_unmatched_legacy_card(self):
        self.s.store.reserve('100','300','200')
        self.s.store.save_message('100','300','200','500')
        self.s.sync()
        self.calls.clear()
        self.db.execute("DELETE FROM drv_identities WHERE account_id='200'")
        with self.assertRaisesRegex(ValueError,'Nessuna cancellazione'):
            self.s.sync()
        self.assertEqual(self.mutations(),[])
        self.assertEqual(self.s.store.rows['200']['message_id'],'500')
    def test_unbound_refresh_rejected(self):
        with self.assertRaises(ValueError): self.s.sync('999')
    def test_wrong_guild_rejected(self):
        self.s.community.api.side_effect=lambda *a: {'guild_id':'999','type':0}
        with self.assertRaises(ValueError): self.s.sync()
    def test_db_error_does_not_delete_cards(self):
        self.s.sync(); self.calls.clear(); self.db.execute=Mock(side_effect=RuntimeError())
        with self.assertRaises(RuntimeError): self.s.sync()
        self.assertEqual(self.mutations(),[])
    def test_registration_has_no_implicit_publish(self):
        self.s.store.record=Mock()
        result=self.s.handle(self.msg,'mission',['create','ev1','event','community','Anniversario','DRV'])
        self.assertIn('salvata',result)
        self.s.store.record.assert_called_once_with('100','800','create',('ev1','event','community','Anniversario DRV'))
        self.assertEqual(self.mutations(),[])
    def test_all_targets_validated_before_award(self):
        self.s.store.record=Mock()
        with self.assertRaises(ValueError):
            self.s.handle(self.msg,'mission',['complete','op1','200','999'])
        self.s.store.record.assert_not_called()
    def test_recover_rejects_foreign_author(self):
        self.s.store.reserve('100','300','200')
        self.s.community.api.side_effect=lambda *a: {'author':{'id':'999'},'content':'📋 **Roster DRV · <@200>**'}
        with self.assertRaises(ValueError): self.s.handle(self.msg,'roster',['recover','200','500'])
        self.assertEqual(self.s.store.rows['200']['status'],'creating')
    def test_sticker_and_counter(self):
        rows=[{'kind':'mission','game':'arma3','title':'Iron Valley','sticker_url':'https://cdn.example/iron.png'},
              {'kind':'event','game':'community','title':'Anniversario','sticker_url':None}]
        payload=render_card('200','profilo',rows)
        self.assertIn('Missioni completate: 1',payload['content'])
        self.assertEqual(payload['embeds'][0]['image'],{'url':'https://cdn.example/iron.png'})
        self.assertEqual(payload['embeds'][0]['title'],'Iron Valley')
        self.assertEqual(payload['allowed_mentions'],{'parse':[]})
    def test_overflow_keeps_full_count(self):
        rows=[{'kind':'mission','game':'reforger','title':str(n)} for n in range(20)]
        payload=render_card('200','profilo',rows)
        self.assertEqual(len(payload['embeds']),10)
        self.assertIn('Missioni completate: 20',payload['content'])
        self.assertIn('ultimi 10',payload['content'])
    def test_profile_not_truncated(self):
        text='XP totali\n' + 'x'*300 + '\nRating 1100'
        self.assertIn(text,render_card('200',text,[])['content'])
    def test_bad_image_url(self):
        for url in ('http://example.org/a.png','file:///etc/passwd','https://user:pw@example.org/a.png'):
            with self.assertRaises(ValueError): badge_url(url)
        self.assertIsNone(badge_url('-'))

if __name__=='__main__': unittest.main()

