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
            c.cfg = {}
            w = WarRoom(c, db)
            c.context.return_value = ('1', '999')
            with self.assertRaises(ValueError):
                w.handle({'author': {'id': '1'}}, [])
            c.context.return_value = ('1', '123')
            with self.assertRaises(ValueError):
                w.handle({'author': {'id': '1', 'bot': True}}, [])


class MultiMissionTests(unittest.TestCase):
    def test_parse_and_legacy_alias(self):
        from fluxer.war_room import parse_args
        self.assertEqual(parse_args('2 partecipa Alpha "Fuciliere 1"'), (2, ['partecipa', 'Alpha', 'Fuciliere 1']))
        self.assertEqual(parse_args('mostra 2'), (2, ['mostra']))
        self.assertEqual(parse_args('2'), (2, ['mostra']))
        for command in ['0 mostra', '2 crea Test', '2 mostra 3']:
            with self.assertRaises(ValueError):
                parse_args(command)

    def test_ambiguous_target_refused(self):
        from fluxer.war_room import select_mission
        conn = Mock()
        conn.execute.return_value.fetchall.return_value = [{'id': 2}, {'id': 3}]
        with self.assertRaisesRegex(ValueError, 'Più operazioni'):
            select_mission(conn, 'guild', None, 'blocca')
        conn.execute.return_value.fetchall.return_value = [{'id': 2}]
        self.assertEqual(select_mission(conn, 'guild', None, 'blocca')['id'], 2)

    def test_explicit_target_scoped_to_guild(self):
        from fluxer.war_room import select_mission
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = None
        with self.assertRaisesRegex(ValueError, 'non trovata'):
            select_mission(conn, 'guild', 99, 'mostra')
        self.assertEqual(conn.execute.call_args.args[1], ('guild', 99))

    def test_parallel_missions_independent(self):
        one = apply(None, ['crea', 'Uno'], '1', True)
        two = apply(one, ['crea', 'Due'], '1', True)
        for args in [['squadra', 'crea', 'Alpha', '1'], ['ruolo', 'aggiungi', 'Alpha', 'Medico'], ['apri'], ['partecipa', 'Alpha', 'Medico']]:
            one = apply(one, args, '1', True)
            two = apply(two, args, '1', True)
        one = apply(one, ['blocca'], '1', True)
        self.assertEqual(two['status'], 'iscrizioni aperte')
        self.assertEqual(two['squads']['Alpha']['slots']['Medico'], '1')
        two = apply(two, ['lascia'], '1', False)
        self.assertEqual(one['squads']['Alpha']['slots']['Medico'], '1')

    def test_failed_board_does_not_block_next(self):
        c, db = Mock(), MagicMock()
        c.cfg = {}
        c.guild = 'guild'
        with patch.dict('os.environ', {'WAR_ROOM_CHANNEL_ID': '123'}):
            w = WarRoom(c, db)
        conn = db.connection.return_value.__enter__.return_value
        data = apply(None, ['crea', 'Test'], '1', True)
        conn.execute.return_value.fetchall.return_value = [
            dict(id=2, data=data, channel='123', message_id=None, publishing=True),
            dict(id=3, data=data, channel='123', message_id='333', publishing=False)]
        with self.assertLogs('drv-war', level='ERROR'):
            with self.assertRaises(RuntimeError):
                w.sync()
        c.api.assert_called_once()
        self.assertEqual(c.api.call_args.args[:2], ('PATCH', '/channels/123/messages/333'))

    def test_schema_upgrade_removes_single_active_constraint(self):
        from fluxer.war_room import SCHEMA
        self.assertIn('DROP INDEX IF EXISTS drv_war_active', SCHEMA)
        self.assertNotIn('CREATE UNIQUE INDEX', SCHEMA)

if __name__ == '__main__':
    unittest.main()

