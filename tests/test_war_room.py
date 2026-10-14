import unittest
from unittest.mock import Mock, MagicMock, patch
from fluxer.war_room import apply, render, WarRoom


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.m = apply(None, ['crea', 'Ultimo Giro'], '1', True)
        for args in [['squadra', 'crea', 'Alpha', '3'], ['ruolo', 'aggiungi', 'Alpha', 'Medico'],
                     ['ruolo', 'aggiungi', 'Alpha', 'Fuciliere 1'], ['apri']]:
            self.m = apply(self.m, args, '1', True)

    def test_occupied_slot_preserves_both_assignments(self):
        m = apply(self.m, ['partecipa', 'Alpha', 'Medico'], '2', False)
        m = apply(m, ['partecipa', 'Alpha', 'Fuciliere 1'], '3', False)
        with self.assertRaises(ValueError):
            apply(m, ['partecipa', 'Alpha', 'Medico'], '3', False)
        self.assertEqual(m['squads']['Alpha']['slots'], {'Medico': '2', 'Fuciliere 1': '3'})

    def test_one_slot_and_reserve_exclusive(self):
        m = apply(self.m, ['partecipa', 'Alpha', 'Medico'], '2', False)
        m = apply(m, ['partecipa', 'Alpha', 'Fuciliere 1'], '2', False)
        self.assertIsNone(m['squads']['Alpha']['slots']['Medico'])
        m = apply(m, ['riserva'], '2', False)
        m = apply(m, ['riserva'], '2', False)
        self.assertEqual(m['reserves'], ['2'])
        self.assertTrue(all(x is None for x in m['squads']['Alpha']['slots'].values()))

    def test_lock_blocks_players_but_staff_can_assign(self):
        m = apply(self.m, ['blocca'], '1', True)
        for args in [['partecipa', 'Alpha', 'Medico'], ['riserva'], ['lascia']]:
            with self.assertRaises(ValueError):
                apply(m, args, '2', False)
        m = apply(m, ['assegna', '<@2>', 'Alpha', 'Medico'], '1', True)
        self.assertEqual(m['squads']['Alpha']['slots']['Medico'], '2')
        self.assertIn('2', m['notice'])

    def test_staff_permissions(self):
        for args in [['crea', 'Bad'], ['blocca'], ['assegna', '2', 'Alpha', 'Medico'], ['obiettivo', 'aggiungi', 'Bad']]:
            with self.assertRaises(ValueError):
                apply(self.m, args, '2', False)

    def test_lifecycle_and_archive_immutable(self):
        m = self.m
        for args in [['blocca'], ['avvia'], ['termina', 'Successo']]:
            m = apply(m, args, '1', True)
        with self.assertRaises(ValueError):
            apply(m, ['briefing', 'changed'], '1', True)
        new = apply(m, ['crea', 'Seconda'], '1', True)
        self.assertEqual(new['status'], 'preparazione')
        self.assertEqual(m['outcome'], 'Successo')

    def test_limits_and_objective_validation(self):
        with self.assertRaises(ValueError):
            apply(self.m, ['briefing', 'x' * 4000], '1', True)
        with self.assertRaises(ValueError):
            apply(self.m, ['obiettivo', '0', 'completato'], '1', True)
        m = apply(self.m, ['obiettivo', 'aggiungi', 'Radio'], '1', True)
        m = apply(m, ['obiettivo', '1', 'completato'], '1', True)
        self.assertEqual(m['objectives'][0]['status'], 'completato')

    def test_mentions_in_free_text_are_neutralized(self):
        m = apply(self.m, ['briefing', '@everyone <@123>'], '1', True)
        self.assertNotIn('@everyone', render(m))
        self.assertNotIn('<@123>', render(m))

    def test_wrong_channel_and_bots_rejected_before_db(self):
        with patch.dict('os.environ', {'WAR_ROOM_CHANNEL_ID': '123'}):
            c, db = Mock(), MagicMock()
            w = WarRoom(c, db)
            c.context.return_value = ('1', '999')
            with self.assertRaises(ValueError):
                w.handle({'author': {'id': '1'}}, [])
            c.context.return_value = ('1', '123')
            with self.assertRaises(ValueError):
                w.handle({'author': {'id': '1', 'bot': True}}, [])


if __name__ == '__main__':
    unittest.main()
