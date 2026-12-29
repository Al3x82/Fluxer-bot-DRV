"""Offline tests: REST and database adapters are simulated; no live actions."""
import importlib.util
import json
import sys
import tempfile
import threading
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

# Import-only shims for minimal environments; no replacement if dependencies exist.
if importlib.util.find_spec('psycopg') is None:
    sys.modules['psycopg'] = types.ModuleType('psycopg')
    errors = types.ModuleType('psycopg.errors')
    errors.UniqueViolation = type('UniqueViolation', (Exception,), {})
    sys.modules['psycopg.errors'] = errors
if importlib.util.find_spec('requests') is None:
    module = types.ModuleType('requests'); module.Session = Mock
    sys.modules['requests'] = module
if importlib.util.find_spec('websocket') is None:
    sys.modules['websocket'] = types.ModuleType('websocket')

from fluxer.bot_commands import BotCommands
from fluxer.bot_client import FluxerBotClient, FluxerAPIError
from fluxer.community import CommunityService, ADMIN, VIEW, SEND, MANAGE_ROLES
from fluxer.players import players_text

class PlayersTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'state.json'
        self.state={'generated_at':datetime.now(timezone.utc).isoformat(),'servers':{
            'ARMA3':{'online':True,'players':1,'player_query_ok':True,'player_names':['@everyone *Alex*']},
            'REFORGER':{'online':True,'players':3,'player_query_ok':False},
            'TEAMSPEAK':{'online':True,'users':[{'nickname':'Mario','channel':'Arma'}]}}}
        self.save()
    def save(self): self.path.write_text(json.dumps(self.state))
    def test_all_and_mentions(self):
        text=players_text(self.path,[])
        self.assertIn('Mario',text); self.assertIn('nomi non disponibili',text); self.assertNotIn('@everyone',text)
    def test_filter(self):
        text=players_text(self.path,['ARMA3']); self.assertIn('Alex',text); self.assertNotIn('REFORGER',text)
    def test_stale(self):
        self.state['generated_at']=(datetime.now(timezone.utc)-timedelta(minutes=10)).isoformat(); self.save()
        self.assertIn('Dati non aggiornati',players_text(self.path,[]))
    def test_corrupt_and_missing(self):
        self.path.write_text('{'); self.assertIn('non valido',players_text(self.path,[]))
        self.path.unlink(); self.assertIn('assente',players_text(self.path,[]))
    def test_bad_filter(self): self.assertTrue(players_text(self.path,['bad']).startswith('Uso:'))
    def test_offline_disabled(self):
        self.state['servers']['ARMA3']['online']=False; del self.state['servers']['TEAMSPEAK']; self.save()
        text=players_text(self.path,[]); self.assertIn('Offline',text); self.assertIn('non disponibile',text)

class CommunityTests(unittest.TestCase):
    def setUp(self):
        self.users=self.enterContext(patch("drv_roles.fluxer_users"))
        s=self.service=CommunityService.__new__(CommunityService)
        s.guild='100'; s.client=Mock(bot_user_id='900'); s.commands=Mock(prefix='.',admin_ids={'800'})
        s.commands.is_admin.side_effect=lambda uid:uid=='800'
        s.operator_ids=set(); s.staff_roles={'700'}; s.log_channel=''
        s.role_cfg={'enabled':True,'level_role_ids':{n:str(1000+n) for n in range(1,11)}}
        s.ticket_cfg={'enabled':True,'category_id':'600'}; s.mod_cfg={'enabled':True}
        s.store=Mock(); s._role_lock=threading.Lock()
        s.store.detached_role_users.return_value=[]
        s.roles=[{'id':'100','position':0,'permissions':'0'},{'id':'botrole','position':20,'permissions':str(ADMIN)},
                 {'id':'staffrole','position':15,'permissions':'0'},
                 *[{'id':str(1000+n),'position':n,'permissions':'0','managed':False} for n in range(1,11)]]
        s.members={'900':{'roles':['botrole']},'800':{'roles':['staffrole']},'200':{'roles':['1001']}}
        def request(method,path,json_body=None):
            if path=='/guilds/100/roles': return s.roles
            if path=='/guilds/100': return {'owner_id':'999'}
            if path=='/channels/600': return {'guild_id':'100','type':4,'permission_overwrites':[{'id':'100','type':0,'deny':str(VIEW),'allow':'0'}]}
            if path=='/channels/500': return {'guild_id':'100','permission_overwrites':s.ticket_overwrites('200')}
            if '/members/' in path and method=='GET': return s.members[path.rsplit('/',1)[1]]
            if path=='/guilds/100/channels' and method=='POST': return {'id':'500'}
        s.client.api_request.side_effect=request
        self.msg={'id':'1234','guild_id':'100','channel_id':'300','author':{'id':'200'}}
    def mutations(self): return [c for c in self.service.client.api_request.call_args_list if c.args[0]!='GET']
    def test_private_permissions(self):
        perms=self.service.ticket_overwrites('200')
        self.assertEqual({p['id'] for p in perms},{'100','700','900','800','200'})
        self.assertEqual(int(next(p for p in perms if p['id']=='100')['deny']) & VIEW,VIEW)
    def test_public_category_is_rejected(self):
        with self.assertRaises(ValueError): self.service.validate_private_channel({'permission_overwrites':[]},'200')
    def test_unrelated_role_cannot_see_ticket(self):
        overwrites=self.service.ticket_overwrites('200') + [{'id':'outsider','type':0,'allow':str(VIEW),'deny':'0'}]
        with self.assertRaises(ValueError): self.service.validate_private_channel({'permission_overwrites':overwrites},'200')
    def test_closed_owner_read_only(self):
        p=next(p for p in self.service.ticket_overwrites('200',True) if p['id']=='200')
        self.assertTrue(int(p['allow']) & VIEW); self.assertFalse(int(p['allow']) & SEND); self.assertTrue(int(p['deny']) & SEND)
    def test_ticket_open(self):
        self.service.store.reserve_ticket.return_value=({'id':1},True)
        self.assertIn('<#500>',self.service.handle(self.msg,'ticket',['open','Aiuto']))
        self.service.store.set_ticket_channel.assert_called_once_with(1,'500')
        self.service.store.reserve_ticket.assert_called_once_with('100','200','Aiuto','1234')
    def test_ticket_duplicate(self):
        self.service.store.reserve_ticket.return_value=({'id':1,'status':'open','channel_id':'500'},False)
        self.service.handle(self.msg,'ticket',['open','Aiuto']); self.assertEqual(self.mutations(),[])
    def test_foreign_category(self):
        orig=self.service.client.api_request.side_effect
        self.service.client.api_request.side_effect=lambda method,path,**kw: {'guild_id':'wrong','type':4} if path=='/channels/600' else orig(method,path,**kw)
        self.assertIn('categoria',self.service.handle(self.msg,'ticket',['open','Aiuto']))
        self.service.store.reserve_ticket.assert_not_called()
    def test_stranger_cannot_close(self):
        self.service.store.ticket.return_value={'id':1,'owner_id':'400','status':'open'}
        self.service.is_staff=Mock(return_value=False)
        self.assertIn('richiedente e staff',self.service.handle(self.msg,'ticket',['close']))
        self.assertEqual(self.mutations(),[])
    def test_close_retains_channel(self):
        self.service.store.ticket.return_value={'id':1,'owner_id':'200','status':'open'}
        self.assertIn('cronologia',self.service.handle(self.msg,'ticket',['close']))
        self.assertFalse(any(c.args[0]=='DELETE' for c in self.mutations()))
    def test_everyone_not_staff(self):
        self.service.staff_roles={'100'}
        with self.assertRaises(ValueError): self.service.ticket_overwrites('200')
    def test_wrong_guild(self):
        self.msg['guild_id']='wrong'
        self.assertIn('community configurata',self.service.handle(self.msg,'ticket',['list']))
        self.service.store.tickets.assert_not_called()
    def test_roles_promote_only_managed_set(self):
        self.service.members['200']['roles']=['1001','unrelated']
        self.users.return_value=[{'user_id':'200','xp':200,'level':2}]
        self.assertIn('2 modifiche',self.service.sync_roles())
        self.assertEqual([(c.args[0],c.args[1]) for c in self.mutations()],[('PUT','/guilds/100/members/200/roles/1002'),('DELETE','/guilds/100/members/200/roles/1001')])
    def test_roles_no_change(self):
        self.users.return_value=[{'user_id':'200','xp':0,'level':1}]
        self.assertIn('0 modifiche',self.service.sync_roles()); self.assertEqual(self.mutations(),[])
    def test_roles_unlink_cleanup(self):
        from fluxer.community_store import CommunityStore
        from test_cards import DB
        db=DB()
        self.addCleanup(db.db.close)
        db.execute("CREATE TABLE drv_role_members(guild_id,user_id,PRIMARY KEY(guild_id,user_id))")
        db.execute("INSERT INTO drv_identities VALUES(2,'200','fluxer')")
        self.service.store=CommunityStore(db)
        self.users.return_value=[{'user_id':'200','level':1}]
        self.service.sync_roles()
        db.execute("DELETE FROM drv_identities WHERE account_id='200'")
        self.users.return_value=[]
        self.service.sync_roles()
        self.assertEqual([(x.args[0],x.args[1]) for x in self.mutations()],
                         [('DELETE','/guilds/100/members/200/roles/1001')])
        self.assertEqual(self.service.store.detached_role_users('100'),[])
    def test_privileged_role_rejected(self):
        self.service.roles[-1]['permissions']=str(ADMIN)
        with self.assertRaises(ValueError): self.service.sync_roles()
        self.users.assert_not_called()
    def test_incomplete_map_rejected(self):
        self.service.role_cfg['level_role_ids']={1:'1001'}
        with self.assertRaises(ValueError): self.service.sync_roles()
    def test_failed_promotion_keeps_previous(self):
        self.users.return_value=[{'user_id':'200','xp':200,'level':2}]
        orig=self.service.client.api_request.side_effect
        def fail(method,path,**kw):
            if method=='PUT': raise RuntimeError('simulated')
            return orig(method,path,**kw)
        self.service.client.api_request.side_effect=fail
        with self.assertLogs('drv-community',level='ERROR'):
            self.assertIn('1 errori',self.service.sync_roles())
        self.assertFalse(any(c.args[0]=='DELETE' for c in self.mutations()))
    def test_nonstaff_cannot_moderate(self):
        self.service.is_staff=Mock(return_value=False)
        self.assertIn('staff umano',self.service.handle(self.msg,'ban',['400','motivo']))
        self.service.store.action.assert_not_called()
    def test_bot_cannot_moderate(self):
        self.msg['author']={'id':'800','bot':True}
        self.assertIn('staff umano',self.service.handle(self.msg,'purge',['5']))
    def test_protected_targets(self):
        for target in ['800','900','999']:
            with self.subTest(target=target), self.assertRaises(ValueError): self.service.protect_target('800',target,MANAGE_ROLES)
    def test_higher_target(self):
        self.service.members['200']['roles']=['botrole']
        with self.assertRaises(ValueError): self.service.protect_target('800','200',MANAGE_ROLES)
    def test_kick_only_queued(self):
        self.msg['author']['id']='800'; self.service.store.action.return_value={'id':1}
        self.assertIn('.confirm',self.service.handle(self.msg,'kick',['200','motivo']))
        self.assertEqual(self.mutations(),[])
    def test_confirmation_context(self):
        self.msg['author']['id']='800'; self.service.store.claim_action.return_value=None
        self.assertIn('scaduto',self.service.handle(self.msg,'confirm',['bad']))
        self.service.store.claim_action.assert_called_once_with('100','800','300','bad')
    def test_warning_no_remote_mutation(self):
        self.msg['author']['id']='800'; self.service.store.action.return_value={'id':7}
        self.assertIn('#7',self.service.handle(self.msg,'warn',['200','motivo']))
        self.service.store.finish_action.assert_called_once_with(7,'done','Richiamo registrato')
        self.assertEqual(self.mutations(),[])
    def test_purge_pin_rechecked(self):
        orig=self.service.client.api_request.side_effect
        self.service.client.api_request.side_effect=lambda method,path,**kw: {'pinned':path.endswith('/1')} if method=='GET' and '/messages/' in path else orig(method,path,**kw)
        row={'id':1,'kind':'purge','target_id':None,'actor_id':'800','channel_id':'300','reason':'test','payload':{'message_ids':['1','2']}}
        self.assertIn('1 messaggi',self.service.execute_action(row))
        self.assertEqual([c.args[1] for c in self.mutations()],['/channels/300/messages/2'])

class DispatcherTests(unittest.TestCase):
    def setUp(self):
        self.bot=BotCommands.__new__(BotCommands); self.bot.prefix='.'; self.bot.allow_text_slash=True
        self.bot.community_config={}; self.bot.community=Mock(); self.bot.links=Mock()
        self.bot.db=unittest.mock.MagicMock()
    def test_leaderboard_regression(self):
        people={i:dict(display_name=str(i),xp=i,games={'arma3':i}) for i in range(1,31)}
        with patch('drv_progress.settings',return_value=(400,'Europe/Rome',1800,10)), patch('drv_progress.snapshot',return_value=people):
            for text,title,count in [('.leaderboard','Tutti i giochi',10),('.top ARMA3 15','Arma 3',15),('.classifica 25','Tutti i giochi',25)]:
                result=self.bot.handle({'content':text})
                self.assertIn(title,result)
                self.assertEqual(len(result.splitlines())-1,count)
            self.assertIn('Uso:',self.bot.handle({'content':'.classifica 50'}))
    def test_slash_same_handler(self):
        msg={'content':'/ticket open aiuto'}; self.bot.handle(msg)
        self.bot.community.handle.assert_called_once_with(msg,'ticket',['open','aiuto'])
    def test_slash_disabled(self):
        self.bot.allow_text_slash=False; self.assertIsNone(self.bot.handle({'content':'/ping'}))
    def test_players_read_only(self):
        with patch('fluxer.bot_commands.players_text',return_value='players') as read:
            self.assertEqual(self.bot.handle({'content':'.players ts'}),'players')
            self.assertEqual(read.call_args.args[1],['ts']); self.bot.community.handle.assert_not_called()

class RestTests(unittest.TestCase):
    def setUp(self):
        self.client=FluxerBotClient.__new__(FluxerBotClient)
        self.client.api_base='https://instance.invalid/api/v1'; self.client._http_lock=threading.Lock(); self.client.http=Mock()
    def test_write_not_replayed(self):
        self.client.http.request.return_value=Mock(status_code=500,text='server failure')
        with self.assertRaises(FluxerAPIError): self.client.api_request('POST','/guilds/100/channels')
        self.assertEqual(self.client.http.request.call_count,1)
    def test_mentions_disabled(self):
        self.client.api_request=Mock(); self.client.send_message('300','@everyone')
        self.assertEqual(self.client.api_request.call_args.kwargs['json_body']['allowed_mentions'],{'parse':[]})
    def test_ticket_close_outside_whitelist(self):
        self.client.allowed_channels={'300'}; self.client.bot_user_id='900'; self.client.guild_id='100'
        self.client.commands=Mock(prefix='.',allow_text_slash=True)
        self.client.commands.community.store.ticket.return_value={'owner_id':'200'}
        msg={'guild_id':'100','channel_id':'500','author':{'id':'200'},'content':'.ticket close'}
        self.assertTrue(self.client._message_allowed(msg))
        msg['content']='.ban 200 no'; self.assertFalse(self.client._message_allowed(msg))

if __name__=='__main__': unittest.main()
