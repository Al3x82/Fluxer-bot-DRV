"""Offline protocol-adapter tests using a simulated asynchronous server."""
import asyncio
import os
import sys
import types
import unittest
from unittest.mock import Mock, patch

from monitor.reforger_rcon import HEADER, _query, enrich_reforger, parse_players, query_players
from xp.engine import XPEngine

UID = "11111111-2222-3333-4444-555555555555"
TABLE = HEADER + "\n1 ; " + UID + " ; Alex"


class ParserTests(unittest.TestCase):
    def test_observed_format(self):
        self.assertEqual(parse_players(TABLE), [{"name": "Alex", "uid": UID, "index": 1}])

    def test_header_only_is_empty(self):
        self.assertEqual(parse_players(HEADER), [])

    def test_semicolon_unicode_in_name(self):
        self.assertEqual(parse_players(TABLE.replace("Alex", "Àlex ; DRV"))[0]["name"], "Àlex ; DRV")

    def test_invalid_reply_never_means_empty_server(self):
        for text in ("", "Processing Command: #players", TABLE + "\ntruncated", TABLE.replace(UID, "bad"), TABLE.replace("Alex", "")):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_players(text)

    def test_ambiguous_identities(self):
        for text in (TABLE + "\n2 ; " + UID + " ; Bob", TABLE.replace("Alex", "player"),
                     TABLE + "\n2 ; 22222222-2222-3333-4444-555555555555 ; ALEX"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_players(text)


class FakeClient:
    mode = "async"
    def __init__(self):
        self.dispatch = types.SimpleNamespace(on_message=self.register)
    def register(self, callback):
        self.callback = callback
        return callback
    def connect(self, *args):
        return self
    async def __aenter__(self):
        if self.mode == "auth_error":
            raise PermissionError("secret must not escape")
        return self
    async def __aexit__(self, *args):
        pass
    async def send_command(self, command):
        if command == "@logout":
            return ""
        if self.mode == "direct":
            return TABLE
        if self.mode == "async":
            async def delayed():
                await asyncio.sleep(0.001)
                await self.callback("Processing Command: #players")
                await self.callback(TABLE)
            asyncio.create_task(delayed())
        return ""


class AsyncTests(unittest.IsolatedAsyncioTestCase):
    async def run_query(self, mode):
        FakeClient.mode = mode
        module = types.SimpleNamespace(RCONClient=FakeClient)
        with patch.dict(sys.modules, {"berconpy": module}):
            return await _query("localhost", 19999, "secret", 0.05)
    async def test_empty_ack_then_asynchronous_players(self):
        self.assertEqual((await self.run_query("async"))[0]["name"], "Alex")
    async def test_direct_reply_supported(self):
        self.assertEqual((await self.run_query("direct"))[0]["name"], "Alex")
    async def test_ack_only_times_out(self):
        with self.assertRaises(asyncio.TimeoutError):
            await self.run_query("silent")
    async def test_failed_login(self):
        with self.assertRaises(PermissionError):
            await self.run_query("auth_error")


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"REFORGER_RCON_ENABLED": "true", "REFORGER_HOST": "test", "REFORGER_RCON_PASSWORD": "secret"}, clear=True)
        self.env.start(); self.addCleanup(self.env.stop)
    def state(self):
        return {"online": True, "players": 1, "player_query_ok": True, "player_names": ["player"]}
    def test_rcon_replaces_a2s_names_preserving_count(self):
        with patch("monitor.reforger_rcon.query_players", return_value={"ok": True, "players": parse_players(TABLE), "error": None}):
            state = enrich_reforger(self.state())
        self.assertEqual(state["player_names"], ["Alex"])
        self.assertEqual(state["players"], 1)
        self.assertEqual(state["player_source"], "rcon")
    def test_failure_preserves_status_and_skips_xp(self):
        with patch("monitor.reforger_rcon.query_players", return_value={"ok": False, "players": [], "error": "TimeoutError"}):
            state = enrich_reforger(self.state())
        self.assertTrue(state["online"])
        self.assertFalse(state["player_query_ok"])
        self.assertEqual(state["player_names"], [])
        db = Mock()
        XPEngine(db, {}).sync_game_presence({"REFORGER": state})
        db.sync_game_sessions.assert_not_called()
        db.close_all_game_sessions.assert_not_called()
    def test_rcon_names_feed_existing_name_based_links(self):
        db = Mock(); db.sync_game_sessions.return_value = []
        state = self.state(); state["player_names"] = ["Alex"]
        XPEngine(db, {}).sync_game_presence({"REFORGER": state})
        self.assertEqual(db.sync_game_sessions.call_args.kwargs["players"],
                         [{"external_id": "reforger:alex", "display_name": "Alex"}])
    def test_offline_does_not_connect(self):
        state = self.state(); state["online"] = False
        with patch("monitor.reforger_rcon.query_players") as query:
            enrich_reforger(state)
            query.assert_not_called()
    def test_disabled_generic_names_are_not_credited(self):
        os.environ["REFORGER_RCON_ENABLED"] = "false"
        self.assertFalse(enrich_reforger(self.state())["player_query_ok"])
    def test_disabled_real_names_preserved(self):
        os.environ["REFORGER_RCON_ENABLED"] = "false"
        state = self.state(); state["player_names"] = ["Bob"]
        self.assertTrue(enrich_reforger(state)["player_query_ok"])
    def test_missing_configuration(self):
        self.assertFalse(query_players("test", 19999, "")["ok"])
    def test_error_does_not_leak_password(self):
        with patch("monitor.reforger_rcon._query", side_effect=PermissionError("secret")):
            self.assertEqual(query_players("test", 19999, "secret")["error"], "PermissionError")
    def test_invalid_config_does_not_crash_monitor(self):
        os.environ["REFORGER_RCON_PORT"] = "bad"
        self.assertFalse(enrich_reforger(self.state())["player_query_ok"])


if __name__ == "__main__":
    unittest.main()
