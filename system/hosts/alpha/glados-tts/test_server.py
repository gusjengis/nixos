import unittest
from unittest.mock import patch

from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.error import Error
from wyoming.tts import Synthesize, SynthesizeChunk, SynthesizeStart, SynthesizeStop

from server import Handler, clean_text


class Backend:
    requests = []
    disconnect = False

    def __init__(self, *args):
        self.events = iter([
            AudioStart(rate=24000, width=2, channels=1).event(),
            AudioChunk(audio=b"\0\0" * 20, rate=24000, width=2, channels=1).event(),
            AudioStop().event(),
        ])

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def write_event(self, event):
        self.requests.append(Synthesize.from_event(event))

    async def read_event(self):
        return None if self.disconnect else next(self.events)


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        Backend.requests = []
        Backend.disconnect = False
        self.handler = Handler(None, None)
        self.output = []

        async def write_event(event):
            self.output.append(event)

        self.handler.write_event = write_event
        self.patch = patch("server.AsyncTcpClient", Backend)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    async def test_plain_speech_default_is_deadpan(self):
        self.assertTrue(await self.handler.handle_event(Synthesize(text="Hello.").event()))
        self.assertEqual(Backend.requests[0].voice.name, "deadpan")
        self.assertEqual([e.type for e in self.output], ["audio-start", "audio-chunk", "audio-stop"])

    async def test_streaming_cjk_split_and_compatibility_copy(self):
        await self.handler.handle_event(SynthesizeStart().event())
        for text in ["Playing 宇多", "田ヒ", "カル."]:
            await self.handler.handle_event(SynthesizeChunk(text=text).event())
        # HA sends this backwards-compatibility copy; it must not be spoken twice.
        await self.handler.handle_event(Synthesize(text="Playing 宇多田ヒカル.").event())
        await self.handler.handle_event(SynthesizeStop().event())
        self.assertEqual([r.text for r in Backend.requests], ["Playing utada hikaru."])
        self.assertEqual([e.type for e in self.output],
                         ["audio-start", "audio-chunk", "audio-stop", "synthesize-stopped"])

    async def test_multiple_sentences_share_single_audio_envelope(self):
        await self.handler.handle_event(SynthesizeStart().event())
        for text in ["First sentence. ", "Second sentence. ", "Third sentence."]:
            await self.handler.handle_event(SynthesizeChunk(text=text).event())
        await self.handler.handle_event(SynthesizeStop().event())
        types = [e.type for e in self.output]
        self.assertEqual(types.count("audio-start"), 1)
        self.assertEqual(types.count("audio-stop"), 1)
        self.assertEqual(types.count("synthesize-stopped"), 1)
        self.assertEqual(" ".join(r.text for r in Backend.requests),
                         "First sentence. Second sentence. Third sentence.")

    async def test_empty_stream_completes(self):
        await self.handler.handle_event(SynthesizeStart().event())
        await self.handler.handle_event(SynthesizeStop().event())
        self.assertEqual([e.type for e in self.output],
                         ["audio-start", "audio-stop", "synthesize-stopped"])

    async def test_long_clause_not_truncated_by_adapter(self):
        text = "The hallway lights are on " * 200 + "blue lantern."
        await self.handler.handle_event(Synthesize(text=text).event())
        self.assertEqual(Backend.requests[0].text, text)

    async def test_backend_disconnect_is_explicit_error(self):
        Backend.disconnect = True
        self.assertFalse(await self.handler.handle_event(Synthesize(text="Hello.").event()))
        self.assertEqual(self.output[-1].type, "error")
        self.assertIn("disconnected", Error.from_event(self.output[-1]).text)


class CleanupTests(unittest.TestCase):
    def test_markdown(self):
        self.assertEqual(clean_text("## **Hello**\n- world."), "Hello world.")

    def test_english_unchanged(self):
        self.assertEqual(clean_text("Playing Mac DeMarco, volume 42%."),
                         "Playing Mac DeMarco, volume 42%.")

    def test_japanese_default(self):
        self.assertEqual(clean_text("Playing 東京事変."), "Playing toukyou jihen.")

    def test_chinese_hint(self):
        self.assertEqual(clean_text("Chinese artist 周杰伦."), "Chinese artist zhou jie lun.")


if __name__ == "__main__":
    unittest.main()
