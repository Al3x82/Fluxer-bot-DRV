import unittest
from unittest.mock import Mock,patch
import war_shared as w
import drv_war

class Tests(unittest.TestCase):
    def setUp(self):
        self.ids={('fluxer','11'):'drv:1',('discord','21'):'drv:1',('discord','22'):'drv:2'}
        self.names={'drv:1':'Alex','drv:2':'Luca'}
        self.roles={'drv:1':{'Medico'}}
        self.data=dict(title='Antistasi',status='iscrizioni aperte',squads={'Ribelli':dict(
            slots={'Medico - 1':'11','Fuciliere - 2':None},capacity=2)},reserves=[],objectives=[])
    def act(self,args,uid='21',p='discord',staff=False):
        self.data=w.transition(self.data,args,p,uid,staff,(self.ids,self.names,self.roles),{'Medico':'99'})
    def test_move_leave(self):
        self.act(['entra','2'])
        self.assertEqual(list(self.data['squads']['Ribelli']['slots'].values()),[None,'drv:1'])
        self.act(['lascia'],'11','fluxer')
        self.assertEqual(list(self.data['squads']['Ribelli']['slots'].values()),[None,None])
    def test_discord_only(self):
        self.act(['partecipa','Ribelli','Fuciliere - 2'],'22')
        self.assertIn('Luca',w.board(self.data,self.names,7))
        self.act(['riserva'],'22')
        self.assertEqual(self.data['reserves'],['drv:2'])
        self.act(['rimuovi','DRV-000002'],'11','fluxer',True)
        self.assertFalse(self.data['reserves'])
    def test_busy(self):
        with self.assertRaises(ValueError):self.act(['entra','1'],'22')
    def test_locked(self):
        self.data['status']='bloccata'
        with self.assertRaises(ValueError):self.act(['entra','2'])
    def test_required(self):
        self.data['squads']['Ribelli']['requirements']={'Fuciliere - 2':'Medico'}
        with self.assertRaises(w.war.MissingQualification):self.act(['entra','2'],'22')
        self.act(['entra','2'])
    def test_advisory(self):
        self.data['squads']['Ribelli'].update(requirements={'Fuciliere - 2':'Medico'},requirement_modes={'Fuciliere - 2':'consigliata'})
        self.act(['entra','2'],'22')
        self.assertIn('consigliata',self.data['notice'])
    def test_staff(self):
        with self.assertRaises(ValueError):self.act(['annulla'])
        self.act(['assegna','<@11>','Ribelli','Fuciliere - 2'],'11','fluxer',True)
        self.assertIsNone(self.data['squads']['Ribelli']['slots']['Medico - 1'])
    def test_unlinked(self):
        with self.assertRaises(ValueError):self.act(['riserva'],'88')
    def test_order(self):
        self.act(['ruolo','rimuovi','Ribelli','Fuciliere - 2'],'11','fluxer',True)
        self.act(['ruolo','aggiungi','Ribelli','Nuovo'],'11','fluxer',True)
        self.assertEqual(w.number_slots(self.data)[3],('Ribelli','Nuovo'))
    def test_training(self):
        self.data['kind']='training'
        with self.assertRaises(ValueError):self.act(['lascia'])
    def test_patch(self):
        row=dict(id=7,data=self.data,closed=False,digest='old',mission_id=7,message_id='89')
        pub=Mock()
        pub.api.return_value={'id':'89','channel_id':w.DC}
        with patch.object(drv_war,'load',return_value=([row],self.names)),patch.object(drv_war,'channel'):
            drv_war.process(Mock(),pub,w.FX,True)
            self.assertEqual(pub.api.call_args.args[0],'PATCH')
