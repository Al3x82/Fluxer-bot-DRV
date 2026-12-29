import copy
import unittest
from unittest.mock import Mock, MagicMock, patch
from fluxer.war_room import apply, render, qualification_catalog, WarRoom

class Qualifications(unittest.TestCase):
    def setUp(self):
        self.catalog = {'Medico': '101', 'Operatore UAV': '102'}
        self.member = Mock(return_value={'roles': ['101']})
        self.m = apply(None, ['crea', 'Test'], '1', True)
        for a in [['squadra','crea','Alpha','2'], ['ruolo','aggiungi','Alpha','Medico'], ['ruolo','aggiungi','Alpha','Libero'], ['apri'], ['ruolo','requisito','Alpha','Medico','medico']]:
            self.m = self.act(self.m, a)
    def act(self,m,a,staff=True):
        return apply(m,a,'2',staff,self.catalog,self.member)
    def test_accept_and_deny_both_paths_preserving_state(self):
        for a in [['partecipa','Alpha','Medico'],['assegna','2','Alpha','Medico']]:
            self.member.return_value={'roles':['101']}
            self.assertEqual(self.act(self.m,a)['squads']['Alpha']['slots']['Medico'],'2')
            self.member.assert_called_with('2')
            for prior in [['riserva'],['partecipa','Alpha','Libero']]:
                m=self.act(self.m,prior)
                before=copy.deepcopy(m)
                self.member.return_value={'roles':[]}
                with self.assertRaisesRegex(ValueError,'manca la qualifica Medico'):
                    self.act(m,a)
                self.assertEqual(m,before)
    def test_fail_closed(self):
        self.member.side_effect=RuntimeError('API failure')
        with self.assertRaisesRegex(ValueError,'Impossibile verificare'):
            self.act(self.m,['partecipa','Alpha','Medico'])
        with self.assertRaisesRegex(ValueError,'non configurata'):
            apply(self.m,['partecipa','Alpha','Medico'],'2',False)
    def test_existing_occupant_checked(self):
        m=self.act(self.m,['partecipa','Alpha','Medico'])
        with self.assertRaisesRegex(ValueError,'manca la qualifica'):
            self.act(m,['ruolo','requisito','Alpha','Medico','Operatore UAV'])
        self.assertEqual(m['squads']['Alpha']['requirements']['Medico'],'Medico')
    def test_removal_permissions_unknown_and_render(self):
        a=['ruolo','requisito','Alpha','Medico','nessuno']
        with self.assertRaisesRegex(ValueError,'organizzatori'): self.act(self.m,a,False)
        with self.assertRaisesRegex(ValueError,'sconosciuta'): self.act(self.m,a[:-1]+['Unknown'])
        self.assertIn('Qualifica obbligatoria: Medico',render(self.m))
        m=self.act(self.m,a)
        self.member.side_effect=RuntimeError()
        self.act(m,['partecipa','Alpha','Medico'],False)
        self.member.assert_not_called()
    def test_catalog(self):
        self.assertEqual(qualification_catalog({'war_room':{'qualification_role_ids':self.catalog}}),self.catalog)
        for v in [{'A':'101','B':'101'},{'A':'101','a':'102'},{'A':'bad'},{'nessuno':'101'}]:
            with self.assertRaises(ValueError): qualification_catalog({'war_room':{'qualification_role_ids':v}})
    def test_handle_no_write_on_denial(self):
        c,db=Mock(),MagicMock()
        c.cfg={'war_room':{'qualification_role_ids':self.catalog}}
        c.guild='999'
        c.context.return_value=('2','123')
        c.member.return_value={'roles':[]}
        c.is_staff.return_value=True
        with patch.dict('os.environ',{'WAR_ROOM_CHANNEL_ID':'123'}): w=WarRoom(c,db)
        conn=db.connection.return_value.__enter__.return_value
        for command in ['partecipa Alpha Medico','assegna <@2> Alpha Medico']:
            conn.reset_mock()
            def execute(sql,params=None):
                if 'FROM drv_members m' in sql:
                    return [dict(drv_id=2, display_name='Alex',provider='fluxer',account_id='2')]
                if 'FROM drv_qualifications' in sql:
                    return []
                r=Mock()
                r.fetchone.return_value={'id':1,'data':self.m} if sql.startswith('SELECT * FROM drv_war_missions') else None
                return r
            conn.execute.side_effect=execute
            with self.assertRaisesRegex(ValueError,'manca la qualifica'):
                w.handle({'id':'1234','author':{'id':'2'},'content':'.war 1 '+command},[])
            self.assertFalse(any(x.args[0].startswith(('UPDATE','INSERT')) for x in conn.execute.call_args_list))
