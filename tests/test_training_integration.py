"""SQL integration tests. Set DRV_TRAINING_TEST_DSN to a TEST PostgreSQL database.
Each test uses a new isolated schema, then drops only that schema. REST is fake.
"""
import copy
import json
import os
import unittest
import uuid
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch
from fluxer.war_room import WarRoom
from fluxer.training import TrainingService

class PostgresDatabase:
    def __init__(self,dsn):
        import psycopg
        self.psycopg=psycopg;self.dsn=dsn;self.schema='training_test_'+uuid.uuid4().hex
        with psycopg.connect(dsn,autocommit=True) as conn:conn.execute('CREATE SCHEMA '+self.schema)
    @contextmanager
    def connection(self):
        from psycopg.rows import dict_row
        with self.psycopg.connect(self.dsn,row_factory=dict_row) as conn:
            conn.execute('SET search_path TO '+self.schema);yield conn
    def close(self):
        with self.psycopg.connect(self.dsn,autocommit=True) as conn:conn.execute('DROP SCHEMA '+self.schema+' CASCADE')

@unittest.skipUnless(os.getenv('DRV_TRAINING_TEST_DSN') or os.getenv('DRV_TRAINING_PGLITE'),'Set DRV_TRAINING_TEST_DSN for PostgreSQL integration tests')
class TrainingIntegrationTests(unittest.TestCase):
    def setUp(self):
        if os.getenv('DRV_TRAINING_PGLITE'):
            from pglite_adapter import Database
            self.db=Database(os.environ['DRV_TRAINING_PGLITE'])
        else:self.db=PostgresDatabase(os.environ['DRV_TRAINING_TEST_DSN'])
        self.addCleanup(self.db.close)
        self.members={u:{'user':{'id':u,'bot':False},'roles':[]} for u in ['1','10','11','20','21','22']}
        self.messages={};self.counter=1000;self.cmdcounter=2000;self.role_calls=[];self.fail_role=False;self.ambiguous=False
        c=self.c=SimpleNamespace(guild='100',cfg={'training':{'enabled':True},'war_room':{'qualification_role_ids':{'Medico':'101','Pilota':'102'}},'roster':{'enabled':False}},commands=SimpleNamespace(prefix='.'),client=SimpleNamespace(bot_user_id='900'))
        def member(uid):
            if uid not in self.members:raise ValueError('Not a member')
            return copy.deepcopy(self.members[uid])
        c.member=member;c.is_staff=lambda uid:uid=='1';c.context=self.context;c.api=self.api
        c.bot_permission=lambda _:([{'id':'101','position':1,'permissions':'0'},{'id':'102','position':1,'permissions':'0'}],{})
        c.highest=lambda *args:10
        with patch.dict('os.environ',{'WAR_ROOM_CHANNEL_ID':'300'}):c.war=WarRoom(c,self.db)
        c.training=TrainingService(c,self.db)
    def context(self,msg):
        if msg.get('guild_id')!='100':raise ValueError('Wrong guild')
        return msg['author']['id'],msg['channel_id']
    def api(self,method,path,body=None):
        if '/members/' in path and '/roles/' in path:
            uid,rid=path.split('/')[4],path.split('/')[-1];self.role_calls.append((method,uid,rid))
            if self.fail_role:raise TimeoutError('offline')
            if method=='PUT' and rid not in self.members[uid]['roles']:self.members[uid]['roles'].append(rid)
            if method=='DELETE' and rid in self.members[uid]['roles']:self.members[uid]['roles'].remove(rid)
            if self.ambiguous:raise TimeoutError('applied, reply lost')
            return {}
        if method=='GET' and path in ['/channels/500','/channels/501','/channels/502','/channels/503']:
            uid={'500':'20','501':'10','502':'1','503':'22'}[path.split('/')[-1]]
            return {'type':1,'recipients':[{'id':uid}]}
        if method=='POST' and path=='/channels/300/messages':
            self.counter+=1;mid=str(self.counter);self.messages[mid]=dict(body,author={'id':'900'},id=mid)
            return self.messages[mid]
        if method in {'GET','PATCH'} and path.startswith('/channels/300/messages/'):
            mid=path.split('/')[-1]
            if mid not in self.messages:
                e=ValueError('gone');e.status_code=404;raise e
            if method=='PATCH':self.messages[mid].update(body)
            return self.messages[mid]
        raise ValueError('Unexpected API '+method+' '+path)
    def command(self,text,actor='1',dm=False,mid=None):
        self.cmdcounter+=1
        msg={'id':mid or str(self.cmdcounter),'author':{'id':actor},'channel_id':{'20':'500','10':'501','1':'502','22':'503'}[actor] if dm else '300','content':text}
        if not dm:msg['guild_id']='100'
        command=text.split()[0][1:]
        return self.c.war.handle(msg,[]) if command=='war' else self.c.training.handle(msg,command,[])
    def rows(self,sql,params=()):
        with self.db.connection() as conn:return conn.execute(sql,params).fetchall()
    def prepare(self):
        self.command('.corso crea "Medico base" arma3 Medico');cid=self.rows('SELECT id FROM drv_training_courses')[0]['id']
        self.assertIn('Medico base',self.command('.corso lista'))
        self.assertIn('Medico base',self.command(f'.corso mostra {cid}'))
        self.command(f'.corso {cid} programma "Triage e stabilizzazione"')
        self.command(f'.corso {cid} istruttore <@10> abilita')
        self.command(f'.training crea {cid} "Medico sabato"')
        sid=self.rows("SELECT id FROM drv_war_missions WHERE data->>'kind'='training'")[0]['id']
        self.command(f'.training {sid} istruttore <@10>')
        self.command(f'.training {sid} data 2026-10-24 21:30',actor='10')
        self.command(f'.training {sid} apri',actor='10');self.command(f'.training {sid} partecipa',actor='20')
        return cid,sid
    def start(self,sid):
        self.command(f'.training {sid} blocca',actor='10');self.command(f'.training {sid} avvia',actor='10')
    def test_complete_flow_private_notes_audit_and_role(self):
        cid,sid=self.prepare();self.start(sid)
        with self.assertRaisesRegex(ValueError,'ogni allievo'):self.command(f'.training {sid} termina',actor='10')
        self.command(f'.training {sid} nota <@20> "Triage superato, evacuazione da completare"',actor='10',dm=True)
        self.command(f'.training {sid} esito <@20> "da completare"',actor='10');self.assertEqual(self.role_calls,[])
        self.assertIn('evacuazione da completare',self.command(f'.training {sid} valutazione',actor='20',dm=True))
        self.assertIn('da completare',self.command('.training percorso',actor='20',dm=True))
        with self.assertRaises(ValueError):self.command(f'.training {sid} valutazione <@20>',actor='22',dm=True)
        with self.assertRaises(ValueError):self.command(f'.training {sid} valutazione <@20>')
        public=' '.join(m['content'] for m in self.messages.values())
        self.assertNotIn('evacuazione da completare',public);self.assertNotIn('da completare',public)
        self.command(f'.training {sid} esito <@20> idoneo',actor='10');self.assertEqual(self.members['20']['roles'],['101'])
        self.assertIn('Medico',self.command('.qualifiche <@20>'))
        self.command(f'.training {sid} termina',actor='10');self.assertEqual(len(self.messages),1)
        audit=self.rows('SELECT actor,created_at,payload FROM drv_training_audit WHERE kind=%s',('training',))
        self.assertTrue(any(r['actor']=='10' and len(r['payload']['args'])>1 and r['payload']['args'][1]=='esito' for r in audit))
        with self.assertRaises(ValueError):self.command(f'.training {sid} esito <@20> assente',actor='10')
    def test_duplicate_delivery_and_ambiguous_role_recovery(self):
        _,sid=self.prepare();self.start(sid);self.ambiguous=True
        with self.assertLogs('drv-training',level='WARNING'):self.command(f'.training {sid} esito <@20> idoneo',actor='10',mid='9999')
        self.assertEqual(self.command(f'.training {sid} esito <@20> idoneo',actor='10',mid='9999'),'Comando già registrato.')
        row=self.rows('SELECT * FROM drv_training_role_changes')[0]
        self.assertEqual(row['status'],'pending');self.assertEqual(len(self.role_calls),1);self.ambiguous=False
        self.command(f".qualifiche riprova {row['id']}");self.assertEqual(len(self.role_calls),1)
        self.assertEqual(self.rows('SELECT status FROM drv_training_role_changes')[0]['status'],'done')
    def test_pending_grant_superseded_by_revoke_and_correction(self):
        _,sid=self.prepare();self.start(sid);self.fail_role=True
        with self.assertLogs('drv-training',level='WARNING'):self.command(f'.training {sid} esito <@20> idoneo',actor='10')
        self.command(f'.training {sid} esito <@20> "da ripetere"',actor='10')
        self.assertEqual(self.rows('SELECT status FROM drv_training_role_changes')[0]['status'],'cancelled')
        with self.assertLogs('drv-training',level='WARNING'):self.command(f'.training {sid} esito <@20> idoneo',actor='10')
        self.fail_role=False;self.command('.qualifiche revoca <@20> Medico "Correzione staff"')
        self.assertEqual([r['status'] for r in self.rows('SELECT status FROM drv_training_role_changes ORDER BY id')],['cancelled','superseded','done'])
        self.assertEqual(self.members['20']['roles'],[])
    def test_revoked_instructor_loses_access(self):
        cid,sid=self.prepare();self.start(sid);self.command(f'.corso {cid} istruttore <@10> revoca')
        for text,dm in [(f'.training {sid} esito <@20> idoneo',False),(f'.training {sid} nota <@20> text',True),(f'.training {sid} valutazione <@20>',True)]:
            with self.assertRaises(ValueError):self.command(text,actor='10',dm=dm)
        self.assertNotIn(f'#{sid} ·',self.command('.training percorso <@20>',actor='10',dm=True))
    def test_war_cannot_bypass_training_and_parallel_sessions(self):
        cid,sid=self.prepare()
        for cmd in ['mostra','titolo bad','termina','assegna <@20> Alpha Medico']:
            with self.assertRaisesRegex(ValueError,'training'):self.command(f'.war {sid} {cmd}')
        self.command(f'.training crea {cid} "Seconda sessione"');self.command('.war crea "Missione vera"')
        self.assertNotIn('Medico sabato',self.command('.war lista'));self.assertIn('Missione vera',self.command('.war mostra'));self.assertEqual(len(self.messages),3)
    def test_deleted_board_recovers(self):
        _,sid=self.prepare();old=self.rows('SELECT message_id FROM drv_war_missions WHERE id=%s',(sid,))[0]['message_id']
        del self.messages[old];self.command(f'.training {sid} durata 120',actor='10');self.c.war.sync()
        row=self.rows('SELECT id,message_id,data FROM drv_war_missions WHERE id=%s',(sid,))[0]
        self.assertEqual(row['id'],sid);self.assertNotEqual(row['message_id'],old);self.assertEqual(row['data']['duration'],120)
    def test_mission_advice_required_and_logged_override(self):
        self.command('.war crea "Operazione"');mid=self.rows('SELECT id FROM drv_war_missions')[0]['id']
        for cmd in ['squadra crea Alpha 1','ruolo aggiungi Alpha Medico','ruolo requisito Alpha Medico Medico consigliata','apri']:self.command(f'.war {mid} {cmd}')
        self.assertIn('⚠️',self.command(f'.war {mid} partecipa Alpha Medico',actor='20'));self.command(f'.war {mid} lascia',actor='20')
        self.command(f'.war {mid} ruolo requisito Alpha Medico Medico obbligatoria')
        with self.assertRaises(ValueError):self.command(f'.war {mid} partecipa Alpha Medico',actor='20')
        self.command(f'.war {mid} deroga <@20> Alpha Medico "Affiancato a istruttore"')
        data=self.rows('SELECT data FROM drv_war_missions WHERE id=%s',(mid,))[0]['data']
        self.assertEqual(data['squads']['Alpha']['waivers']['Medico']['actor'],'1')
        self.assertTrue(any(json.loads(r['command'])[0]=='deroga' for r in self.rows('SELECT command FROM drv_war_audit')))

    def test_privileged_qualification_role_is_never_assigned(self):
        self.c.bot_permission=lambda _:([{'id':'101','position':1,'permissions':'8'}],{})
        with self.assertLogs('drv-training',level='WARNING'):
            self.command('.qualifiche assegna <@20> Medico "Riconoscimento precedente"')
        self.assertEqual(self.role_calls,[])
        self.assertEqual(self.rows('SELECT status FROM drv_training_role_changes')[0]['status'],'pending')

    def test_assistant_is_separate_and_notes_not_shared(self):
        cid,sid=self.prepare()
        self.command(f'.corso {cid} istruttore <@22> abilita')
        self.command(f'.training {sid} assistente <@22>')
        self.start(sid)
        self.command(f'.training {sid} nota <@20> "Nota privata"',actor='10',dm=True)
        with self.assertRaises(ValueError):self.command(f'.training {sid} valutazione <@20>',actor='22',dm=True)
        with self.assertRaises(ValueError):self.command(f'.training {sid} esito <@20> idoneo',actor='22')
        self.assertIn('<@22>',self.command(f'.training {sid} mostra'))
