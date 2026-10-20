import copy
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock
from fluxer.training import new_session, apply_session, can_teach, render_training, TrainingService
from fluxer.war_room import apply, render, select_mission
from fluxer.bot_client import FluxerBotClient
from fluxer.roster import render_card

class TrainingLogicTests(unittest.TestCase):
    def setUp(self):
        self.course=dict(game='arma3',qualification='Medico',duration=90,capacity=2,objectives=['Triage'],instructors=['10','11'])
        self.m=new_session(1,self.course,'Medico base')
        self.m.update(instructor='10',assistant='11',date='2026-10-24 21:30',status='iscrizioni aperte')
        self.member=Mock(return_value={'roles':['101']})
    def act(self,m,action,args=(),actor='20',manager=False):
        return apply_session(m,action,list(args),actor,manager,{'Medico':'101'},self.member)
    def test_capacity_reserve_leave_and_no_double_place(self):
        m=self.act(self.m,'partecipa')
        m=self.act(m,'partecipa',actor='21')
        with self.assertRaisesRegex(ValueError,'esauriti'): self.act(m,'partecipa',actor='22')
        m=self.act(m,'riserva',actor='22')
        self.assertEqual(m['reserves'],['22'])
        m=self.act(m,'riserva')
        self.assertNotIn('20',m['students'])
        m=self.act(m,'partecipa',actor='22')
        self.assertNotIn('22',m['reserves'])
        m=self.act(m,'lascia',actor='22')
        self.assertNotIn('22',m['students'])
    def test_prerequisite_failure_preserves_reserve(self):
        m=self.act(self.m,'riserva');m['prerequisite']='Medico';self.member.return_value={'roles':[]}
        original=copy.deepcopy(m)
        with self.assertRaises(ValueError):self.act(m,'partecipa')
        self.assertEqual(m,original)
    def test_staff_and_authorized_instructor_separate_from_qualification(self):
        self.assertTrue(can_teach('10',self.course,self.m))
        self.assertFalse(can_teach('11',self.course,self.m))
        self.assertTrue(can_teach('11',self.course,self.m,assistant=True))
        self.course['instructors']=[]
        self.assertFalse(can_teach('10',self.course,self.m))
        with self.assertRaises(ValueError):self.act(self.m,'durata',['120'])
        for u in ['10','11']:
            with self.assertRaises(ValueError):self.act(self.m,'partecipa',actor=u)
    def test_state_machine_and_metadata(self):
        m=self.act(self.m,'blocca',manager=True)
        with self.assertRaises(ValueError):self.act(m,'partecipa')
        m=self.act(m,'avvia',manager=True)
        self.assertEqual(m['status'],'in corso')
        m=self.act(m,'annulla',['Motivo'],manager=True)
        with self.assertRaises(ValueError):self.act(m,'durata',['20'],manager=True)
    def test_course_snapshot_and_public_privacy(self):
        self.course['objectives'].append('Nuovo')
        self.assertEqual(self.m['objectives'],['Triage'])
        self.m['note']='PRIVATE NOTE';self.m['outcome_private']='da ripetere'
        self.assertNotIn('PRIVATE NOTE',render(self.m))
        self.assertNotIn('da ripetere',render(self.m))
        self.assertIn('🎓',render(self.m))
    def test_war_cannot_mutate_training(self):
        with self.assertRaisesRegex(ValueError,'training'): apply(self.m,['titolo','Hacked'],'1',True)
        conn=Mock();conn.execute.return_value.fetchone.return_value={'data':self.m}
        with self.assertRaisesRegex(ValueError,'training'):select_mission(conn,'g',1,'mostra')
    def test_roster_qualifications_only(self):
        text=render_card('20','Profilo',[],['Medico · Arma 3 / ACE'])['content']
        self.assertIn('Qualifiche',text);self.assertIn('Medico',text)

class MissionPolicyTests(unittest.TestCase):
    def setUp(self):
        self.m=apply(None,['crea','Test'],'1',True)
        self.catalog={'Medico':'101'};self.member=Mock(return_value={'roles':[]})
        for a in [['squadra','crea','Alpha','1'],['ruolo','aggiungi','Alpha','Medico'],['apri']]:self.m=apply(self.m,a,'1',True)
    def act(self,m,a,staff=False):return apply(m,a,'2',staff,self.catalog,self.member)
    def test_advised_accepts_and_warns_required_rejects(self):
        for mode in ['consigliata','obbligatoria']:
            m=self.act(self.m,['ruolo','requisito','Alpha','Medico','Medico',mode],True)
            if mode=='consigliata':
                m=self.act(m,['partecipa','Alpha','Medico'])
                self.assertEqual(m['squads']['Alpha']['slots']['Medico'],'2')
                self.assertIn('⚠️',m['notice'])
            else:
                with self.assertRaises(ValueError):self.act(m,['partecipa','Alpha','Medico'])
    def test_override_requires_staff_reason_and_records_it(self):
        m=self.act(self.m,['ruolo','requisito','Alpha','Medico','Medico','obbligatoria'],True)
        with self.assertRaises(ValueError):self.act(m,['deroga','2','Alpha','Medico','Affiancamento'])
        with self.assertRaises(ValueError):self.act(m,['deroga','2','Alpha','Medico'],True)
        m=self.act(m,['deroga','2','Alpha','Medico','Affiancamento'],True)
        self.assertEqual(m['squads']['Alpha']['waivers']['Medico']['reason'],'Affiancamento')
        self.assertIn('deroga staff',render(m))
        m=self.act(m,['lascia'])
        self.assertNotIn('Medico',m['squads']['Alpha']['waivers'])
    def test_legacy_requirement_stays_mandatory_and_api_failure_is_not_advice(self):
        self.m['squads']['Alpha']['requirements']={'Medico':'Medico'}
        with self.assertRaises(ValueError):self.act(self.m,['partecipa','Alpha','Medico'])
        m=self.act(self.m,['ruolo','requisito','Alpha','Medico','Medico','consigliata'],True)
        self.member.side_effect=RuntimeError()
        with self.assertRaisesRegex(ValueError,'Impossibile verificare'):self.act(m,['partecipa','Alpha','Medico'])

class PrivacyTests(unittest.TestCase):
    def setUp(self):
        self.c=Mock();self.c.guild='100';self.c.client.bot_user_id='900'
        self.c.member.return_value={'user':{'bot':False},'roles':[]}
        self.s=TrainingService.__new__(TrainingService);self.s.c=self.c
        self.msg={'author':{'id':'20'},'channel_id':'300'}
    def test_verified_individual_dm_only(self):
        for channel in [{'type':3,'recipients':[{'id':'20'}]}, {'type':0,'guild_id':'100'}, {'type':1,'recipients':[{'id':'20'},{'id':'30'}]}, {'type':1,'recipients':[]}]:
            self.c.api.return_value=channel
            with self.assertRaises(ValueError):self.s.context(self.msg)
        self.c.api.return_value={'type':1,'recipients':[{'id':'20'}]}
        self.assertEqual(self.s.context(self.msg),('20','300',True))
        self.c.member.side_effect=RuntimeError('not a member')
        with self.assertRaises(RuntimeError):self.s.context(self.msg)
    def test_assessment_requires_dm_and_authorization(self):
        conn=Mock();row={'id':1,'data':{'students':['20'],'instructor':'10','assistant':'11'}}
        course={'instructors':['10','11']}
        for who,staff,private in [('20',False,False),('30',False,True),('11',False,True)]:
            action='nota' if who=='11' else 'valutazione'
            a=['20','secret'] if action=='nota' else ['20']
            with self.assertRaises(ValueError):self.s.assessment(conn,row,course,action,a,who,staff,private)
        conn.execute.assert_not_called()
    def test_gateway_dm_exception_does_not_open_other_commands(self):
        b=FluxerBotClient.__new__(FluxerBotClient)
        b.bot_user_id='900';b.guild_id='100';b.allowed_channels={'400'}
        b.commands=SimpleNamespace(prefix='.',allow_text_slash=True,community_config={'training':{'enabled':True}})
        for command in ['.training 1 nota <@20> "private"','.training 1 valutazione','.training percorso','.qualifiche registro']:
            self.assertTrue(b._message_allowed(dict(self.msg,content=command)))
        for command in ['.award arma3 Alex 100 reason','.training 1 esito <@20> idoneo','.war crea bad','.qualifiche assegna <@20> Medico reason']:
            self.assertFalse(b._message_allowed(dict(self.msg,content=command)))
        b.commands.community_config={}
        self.assertFalse(b._message_allowed(dict(self.msg,content='.training percorso')))
