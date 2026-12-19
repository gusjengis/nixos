"""Focused tests for the PC handoff around official MCP tools."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from homeassistant.exceptions import HomeAssistantError

spec = importlib.util.spec_from_file_location(
    "voice_mcp_test", Path(__file__).with_name("voice_confirm.py"))
voice = importlib.util.module_from_spec(spec)
spec.loader.exec_module(voice)
setup_spec = importlib.util.spec_from_file_location(
    "setup_music_mcp_test", Path(__file__).with_name("setup_mcp.py"))
setup = importlib.util.module_from_spec(setup_spec)
setup_spec.loader.exec_module(setup)


class MigrationTests(unittest.TestCase):
    def test_preserves_existing_config_and_is_idempotent(self):
        from copy import deepcopy
        config = {"data": {"entries": [
            {"domain": "music_assistant", "data": {"url": "http://localhost:8095/",
                                                 "token": "test-only-token"}},
            {"domain": "llama_cpp", "subentries": [
                {"subentry_type": "conversation", "data": {
                    "chat_model": "existing-model", "llm_hass_api": ["assist"]}}]},
            {"domain": "unrelated", "data": {"preserve": True}},
        ]}}
        original = deepcopy(config)
        entry_id, apis = setup.migrate(config)
        self.assertEqual(apis, ["assist", "mcp-" + entry_id])
        self.assertEqual(config["data"]["entries"][0], original["data"]["entries"][0])
        self.assertEqual(config["data"]["entries"][2], original["data"]["entries"][2])
        mcp = config["data"]["entries"][-1]
        self.assertEqual(mcp["data"]["url"], "http://localhost:8095/mcp")
        self.assertEqual(mcp["data"]["api_token"], "test-only-token")
        self.assertEqual(config["data"]["entries"][1]["subentries"][0]["data"]["chat_model"],
                         "existing-model")
        first = deepcopy(config)
        setup.migrate(config)
        self.assertEqual(config, first)


class MCPHandoffTests(unittest.IsolatedAsyncioTestCase):
    async def call(self, name="music-assistant__play", args=None, error=False,
                   pc=True, mix=False, drained=True):
        api = SimpleNamespace(async_call_tool=AsyncMock(
            return_value=SimpleNamespace(error=error)))
        tool = SimpleNamespace(tool_name=name, tool_args=args or {"player": "pc"})
        played = [] if pc else None
        token = voice.playback.set(played)
        turn = voice.music_turn.set({"mix_only": mix})
        chime = AsyncMock(return_value=drained)
        try:
            with patch.object(voice, "chime", chime):
                result = await voice.call_tool(None, api, tool)
            return played, api, chime, result
        finally:
            voice.playback.reset(token)
            voice.music_turn.reset(turn)

    async def test_play_chimes_and_records_success(self):
        played, api, chime, _ = await self.call()
        self.assertEqual(played, ["pc"])
        chime.assert_awaited_once()
        api.async_call_tool.assert_awaited_once()

    async def test_remote_error_does_not_record_playback(self):
        played, _, _, _ = await self.call(error=True)
        self.assertEqual(played, [])

    async def test_failed_handoff_blocks_remote_play(self):
        with self.assertRaisesRegex(HomeAssistantError, "speaker"):
            await self.call(drained=False)

    async def test_mix_rejects_single_result_tools(self):
        for name in ("play", "search_music"):
            with self.assertRaisesRegex(HomeAssistantError, "saved_mix"):
                await self.call(name="music-assistant__" + name, mix=True)

    async def test_read_controls_and_enqueue_do_not_confirm_playback(self):
        for name, args in (
            ("music-assistant__get_players", {}),
            ("music-assistant__play", {"player": "pc", "mode": "add"}),
            ("music-assistant__control_player", {"player": "pc", "command": "pause"}),
            ("media_player__saved_mix", {"artists": "Mac DeMarco"}),
            ("HassTurnOn", {}),
            ("other__play", {}),
        ):
            played, _, chime, _ = await self.call(name, args)
            self.assertEqual(played, [])
            chime.assert_not_awaited()

    async def test_transport_chimes(self):
        played, _, chime, _ = await self.call(
            "music-assistant__control_player", {"player": "pc", "command": "next"})
        self.assertEqual(played, ["pc"])
        chime.assert_awaited_once()

    async def test_non_pc_has_no_handoff(self):
        played, _, chime, _ = await self.call(pc=False)
        self.assertIsNone(played)
        chime.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
