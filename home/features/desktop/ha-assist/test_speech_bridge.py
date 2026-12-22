import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from wyoming.asr import Transcript
from wyoming.audio import AudioStart, AudioChunk, AudioStop
from wyoming.info import Describe, Info
from wyoming.error import Error

import speech_bridge as bridge


class TranscriptTests(unittest.TestCase):
    def test_leading_alexa_is_removed(self):
        for text in ('Alexa turn on the lights', 'Alexa, turn on the lights',
                     ' ALEXA: turn on the lights ', 'alexa. turn on the lights',
                     'Alexa! Turn on the lights', 'Alexa—turn on the lights'):
            with self.subTest(text=text):
                self.assertEqual(bridge.clean_transcript(text).lower(), 'turn on the lights')

    def test_speech_before_wake_word_is_removed(self):
        for text in ('Oh Alexa, what time is it?', 'Well, ALEXA: what time is it?',
                     'a few earlier words. Alexa—what time is it?',
                     'Ask Alexa what time is it?'):
            with self.subTest(text=text):
                self.assertEqual(bridge.clean_transcript(text), 'what time is it?')

    def test_text_without_standalone_wake_word_is_preserved(self):
        for text in ('Turn on the lights',
                     'Alexandra turn on the lights', 'Alexas lights',
                     "Alexa's volume is too loud", 'Alexa-enabled lights',
                     'NotAlexa, what time is it?', 'non-Alexa lights',
                     'my_alexa lights'):
            with self.subTest(text=text):
                self.assertEqual(bridge.clean_transcript(text), text)

    def test_empty_and_wake_only_transcripts(self):
        for text in ('', '   ', 'Alexa', 'Alexa,', ' ALEXA! ', 'Oh Alexa!'):
            with self.subTest(text=text):
                self.assertEqual(bridge.clean_transcript(text), '')

    def test_only_one_leading_occurrence_is_removed(self):
        self.assertEqual(bridge.clean_transcript('Alexa, ask Alexa to stop'), 'ask Alexa to stop')
        self.assertEqual(bridge.clean_transcript('Oh Alexa, ask Alexa to stop'), 'ask Alexa to stop')


class SpeechBridgeTests(unittest.IsolatedAsyncioTestCase):
    def handler(self):
        handler = bridge.Handler(None, None)
        handler.write_event = AsyncMock()
        return handler

    async def test_describe(self):
        handler = self.handler()
        await handler.handle_event(Describe().event())
        info = Info.from_event(handler.write_event.call_args.args[0])
        self.assertEqual(info.asr[0].models[0].languages, ['en'])
        self.assertTrue(info.asr[0].requires_external_vad)

    async def test_wrong_format_rejected(self):
        handler = self.handler()
        self.assertFalse(await handler.handle_event(AudioStart(rate=48000, width=2, channels=2).event()))
        self.assertEqual(Error.from_event(handler.write_event.call_args.args[0]).code, 'format')

    async def test_buffer_bounded(self):
        handler = self.handler()
        await handler.handle_event(AudioStart(rate=16000, width=2, channels=1).event())
        with patch.object(bridge, 'MAX_AUDIO_BYTES', 16):
            self.assertFalse(await handler.handle_event(AudioChunk(rate=16000, width=2, channels=1, audio=b'0' * 18).event()))

    async def test_transcription(self):
        handler = self.handler()
        await handler.handle_event(AudioStart(rate=16000, width=2, channels=1).event())
        await handler.handle_event(AudioChunk(rate=16000, width=2, channels=1, audio=b'\x00\x00' * 100).event())
        response = MagicMock()
        response.json = AsyncMock(return_value={'text': ' Oh Alexa, airflow '})
        response_context = MagicMock()
        response_context.__aenter__ = AsyncMock(return_value=response)
        session = MagicMock()
        session.post.return_value = response_context
        session_context = MagicMock()
        session_context.__aenter__ = AsyncMock(return_value=session)
        with patch.object(bridge.aiohttp, 'ClientSession', return_value=session_context):
            self.assertTrue(await handler.handle_event(AudioStop().event()))
        transcript = Transcript.from_event(handler.write_event.call_args.args[0])
        self.assertEqual(transcript.text, 'airflow')
        self.assertEqual(len(handler.audio), 0)
        self.assertEqual(session.post.call_args.args[0], 'http://alpha:8765/transcribe')

    async def test_failure_returns_protocol_error(self):
        handler = self.handler()
        await handler.handle_event(AudioStart(rate=16000, width=2, channels=1).event())
        await handler.handle_event(AudioChunk(rate=16000, width=2, channels=1, audio=b'00').event())
        with patch.object(bridge.aiohttp, 'ClientSession', side_effect=bridge.aiohttp.ClientError('offline')):
            self.assertTrue(await handler.handle_event(AudioStop().event()))
        self.assertEqual(Error.from_event(handler.write_event.call_args.args[0]).code, 'transcription-failed')


if __name__ == '__main__':
    unittest.main()
