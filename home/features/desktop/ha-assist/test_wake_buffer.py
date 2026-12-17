"""Run in pinned LVA image with both satellite patches and PYTHONPATH=/app."""
import unittest
from unittest.mock import patch

from aioesphomeapi.api_pb2 import VoiceAssistantAudio, VoiceAssistantRequest
from aioesphomeapi.model import VoiceAssistantEventType as Event
import test_wake_interrupt as interruption


class WakeBufferTests(interruption.WakeInterruptTests):
    def setUp(self):
        super().setUp()
        self.state.continue_conversation_sound_enabled = False

    def audio(self, channel='data'):
        return b''.join(getattr(message, channel)
                        for call in self.connection.send_messages.call_args_list
                        for message in call.args[0] if isinstance(message, VoiceAssistantAudio))

    def test_detection_block_replayed_before_live_without_duplication(self):
        self.pipeline.handle_audio(b'aa', b'11')
        self.pipeline.handle_audio(b'bb', b'22')
        self.assertEqual(self.audio(), b'')
        self.pipeline.wakeup(self.word)
        self.pipeline.handle_audio(b'cc', b'33')
        self.assertEqual(self.audio(), b'aabbcc')
        self.assertEqual(self.audio('data2'), b'112233')
        first_batch = self.connection.send_messages.call_args_list[0].args[0]
        self.assertIsInstance(first_batch[0], VoiceAssistantRequest)
        self.assertIsInstance(first_batch[1], VoiceAssistantAudio)
        self.assertEqual(first_batch[0].wake_word_audio_bytes, 0)
        self.assertFalse(self.pipeline._wake_word_audio)

    def test_buffer_bounded_to_last_1500_ms(self):
        for i in range(50):
            self.pipeline.handle_audio(bytes([i, 0]) * 1024, bytes([i, 1]) * 1024)
        self.pipeline.wakeup(self.word)
        expected = b''.join(bytes([i, 0]) * 1024 for i in range(50))[-48000:]
        self.assertEqual(self.audio(), expected)
        self.assertEqual(len(self.audio('data2')), 48000)

    def test_single_channel_is_buffered(self):
        self.pipeline.handle_audio(b'abcd')
        self.pipeline.wakeup(self.word)
        self.assertEqual(self.audio(), b'abcd')
        self.assertEqual(self.audio('data2'), b'abcd')

    def test_button_start_does_not_replay_idle_audio(self):
        self.pipeline.handle_audio(b'aa', b'11')
        with patch('linux_voice_assistant.pipeline.standard.has_active_wake_word', return_value=True):
            self.pipeline.start_listening()
        self.state.tts_player.callback()
        self.pipeline.handle_audio(b'bb', b'22')
        self.assertEqual(self.audio(), b'bb')

    def test_chime_wait_keeps_audio_through_handoff(self):
        self.state.listen_during_wake_sound = False
        self.pipeline.handle_audio(b'aa', b'11')
        self.pipeline.wakeup(self.word)
        self.pipeline.handle_audio(b'bb', b'22')
        self.assertEqual(self.requests(), [])
        self.state.tts_player.callback()
        self.pipeline.handle_audio(b'cc', b'33')
        self.assertEqual(self.audio(), b'aabbcc')

    def test_mute_discards_previous_and_muted_audio(self):
        self.pipeline.handle_audio(b'aa', b'11')
        self.state.muted = True
        self.pipeline.mute()
        self.pipeline.handle_audio(b'bb', b'22')
        self.state.muted = False
        self.pipeline.handle_audio(b'cc', b'33')
        self.pipeline.wakeup(self.word)
        self.assertEqual(self.audio(), b'cc')

    def test_reset_discards_audio(self):
        self.pipeline.handle_audio(b'aa', b'11')
        self.pipeline.reset()
        self.pipeline.wakeup(self.word)
        self.assertEqual(self.audio(), b'')

    def test_stop_during_chime_cannot_replay_cancelled_command(self):
        self.state.listen_during_wake_sound = False
        self.pipeline.handle_audio(b'aa', b'11')
        self.pipeline.wakeup(self.word)
        self.pipeline.stop_listening()
        self.assertEqual(self.audio(), b'')
        self.assertFalse(self.pipeline._replay_wake_audio)
        self.assertFalse(self.pipeline._wake_word_audio)

    def test_barge_in_preserves_current_preroll_not_previous_command(self):
        self.pipeline.handle_audio(b'old!', b'old!')
        self.reply(follow_up=True)
        self.connection.reset_mock()
        self.pipeline.handle_audio(b'new!', b'raw!')
        with patch('linux_voice_assistant.pipeline.standard.threading.Timer') as timer:
            self.pipeline.wakeup(self.word)
        timer.assert_not_called()
        self.pipeline.handle_audio(b'live', b'LIVE')
        self.assertEqual(self.audio(), b'new!live')
        self.assertEqual(self.audio('data2'), b'raw!LIVE')

    def test_follow_up_does_not_replay_wake_audio(self):
        self.pipeline.handle_audio(b'aa', b'11')
        self.reply(follow_up=True)
        self.connection.reset_mock()
        with patch('linux_voice_assistant.pipeline.standard.threading.Timer') as timer:
            self.state.tts_player.stop()
        timer.call_args.args[1]()
        self.pipeline.handle_audio(b'bb', b'22')
        self.assertEqual(self.audio(), b'bb')

    def test_thinking_audio_is_not_retained(self):
        self.pipeline.wakeup(self.word)
        self.pipeline.handle_voice_event(Event.VOICE_ASSISTANT_STT_VAD_END, {})
        self.pipeline.handle_audio(b'aa', b'11')
        self.assertFalse(self.pipeline._wake_word_audio)


if __name__ == '__main__':
    unittest.main()
