"""Run inside the pinned LVA image with wake-interrupt.patch applied."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from aioesphomeapi.api_pb2 import VoiceAssistantAnnounceRequest, VoiceAssistantRequest
from aioesphomeapi.model import VoiceAssistantEventType as Event
from linux_voice_assistant.pipeline.standard import StandardPipeline
from linux_voice_assistant.stop_word import StopWordRequests
from linux_voice_assistant.wake_word.detection import gate_wake_words


class Player:
    def __init__(self):
        self.callback = None
        self.stops = 0

    def play(self, url, done_callback=None):
        self.callback = done_callback

    def stop(self):
        self.stops += 1
        callback, self.callback = self.callback, None
        if callback:
            callback()


class WakeInterruptTests(unittest.TestCase):
    def setUp(self):
        self.state = SimpleNamespace(
            muted=False, tts_player=Player(), stop_word_requests=StopWordRequests(),
            peripheral_api=None, duck_music=Mock(), unduck_music=Mock(),
            alarm_player=Mock(), timer_alarm=Mock(), thinking_sound_enabled=False,
            listen_during_wake_sound=True, wakeup_sound="wake.flac",
            start_listening_sound="listen.flac", pipeline_ended_sound="end.flac",
            continue_conversation_delay=0.5,
        )
        self.connection = Mock()
        self.pipeline = StandardPipeline(self.state, self.connection)
        self.word = SimpleNamespace(wake_word="Computer")

    def requests(self):
        return [message for call in self.connection.send_messages.call_args_list
                for message in call.args[0] if isinstance(message, VoiceAssistantRequest)]

    def reply(self, follow_up=False, end_run=True):
        self.pipeline.wakeup(self.word)
        self.pipeline.handle_voice_event(Event.VOICE_ASSISTANT_RUN_START, {})
        if follow_up:
            self.pipeline.handle_voice_event(Event.VOICE_ASSISTANT_INTENT_END,
                                             {"continue_conversation": "1"})
        self.pipeline.handle_voice_event(Event.VOICE_ASSISTANT_TTS_END, {"url": "reply.flac"})
        if end_run:
            self.pipeline.handle_voice_event(Event.VOICE_ASSISTANT_RUN_END, {})

    def test_repeat_wake_stops_reply_and_starts_one_new_request(self):
        self.reply()
        self.assertTrue(self.pipeline.active)
        self.assertFalse(self.pipeline.wake_word_blocked)
        self.assertTrue(gate_wake_words([], None, self.pipeline.wake_word_blocked, False))
        self.pipeline.wakeup(self.word)
        self.assertEqual(self.state.tts_player.stops, 1)
        self.assertEqual(len(self.requests()), 2)
        self.assertTrue(self.requests()[-1].start)
        self.assertEqual(self.requests()[-1].wake_word_phrase, "Computer")
        self.assertTrue(self.pipeline.wake_word_blocked)

    def test_barge_in_cancels_old_follow_up(self):
        self.reply(follow_up=True)
        with patch("linux_voice_assistant.pipeline.standard.threading.Timer") as timer:
            self.pipeline.wakeup(self.word)
        timer.assert_not_called()
        self.assertFalse(self.pipeline._continue_conversation)
        self.assertEqual(len(self.requests()), 2)

    def test_muted_reply_cannot_be_interrupted(self):
        self.reply()
        self.state.muted = True
        self.pipeline.wakeup(self.word)
        self.assertEqual(self.state.tts_player.stops, 0)
        self.assertEqual(len(self.requests()), 1)

    def test_listening_and_thinking_still_block_repeat_wake(self):
        self.pipeline.wakeup(self.word)
        self.assertTrue(self.pipeline.wake_word_blocked)
        self.pipeline.wakeup(self.word)
        self.pipeline.handle_voice_event(Event.VOICE_ASSISTANT_INTENT_START, {})
        self.assertTrue(self.pipeline.wake_word_blocked)
        self.pipeline.wakeup(self.word)
        self.assertEqual(len(self.requests()), 1)

    def test_waits_for_old_ha_run_end_before_allowing_new_run(self):
        self.reply(end_run=False)
        self.assertTrue(self.pipeline.wake_word_blocked)
        self.pipeline.wakeup(self.word)
        self.assertEqual(len(self.requests()), 1)

    def test_stop_word_still_stops_without_starting_new_request(self):
        self.reply()
        self.state.stop_word_requests.handle_detection()
        self.assertEqual(self.state.tts_player.stops, 1)
        self.assertFalse(self.pipeline.active)
        self.assertEqual(len(self.requests()), 1)

    def test_normal_follow_up_remains_unchanged(self):
        self.reply(follow_up=True)
        with patch("linux_voice_assistant.pipeline.standard.threading.Timer") as timer:
            self.state.tts_player.stop()
        timer.assert_called_once()
        self.assertTrue(self.pipeline.wake_word_blocked)

    def test_announcement_can_be_interrupted(self):
        self.pipeline.announce(VoiceAssistantAnnounceRequest(
            media_id="announcement.flac", start_conversation=True))
        with patch("linux_voice_assistant.pipeline.standard.threading.Timer") as timer:
            self.pipeline.wakeup(self.word)
        timer.assert_not_called()
        self.assertFalse(self.pipeline.announcing)
        self.assertEqual(self.state.tts_player.stops, 1)
        self.assertEqual(len(self.requests()), 1)

    def test_reset_clears_reply_state(self):
        self.reply()
        self.pipeline.reset()
        self.assertFalse(self.pipeline._reply_playing)
        self.assertFalse(self.pipeline.active)


if __name__ == "__main__":
    unittest.main()
