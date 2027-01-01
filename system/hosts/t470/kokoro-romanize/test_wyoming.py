"""Live server checks. Generates audio without playing it on any speaker."""

import asyncio
import hashlib
import os
import unittest

from wyoming.audio import AudioChunk, AudioStop
from wyoming.client import AsyncTcpClient
from wyoming.error import Error
from wyoming.tts import Synthesize, SynthesizeChunk, SynthesizeStart, SynthesizeStop


async def synthesize(text, chunks=None):
    async with AsyncTcpClient(os.environ.get("TTS_HOST", "127.0.0.1"), 10210) as client:
        if chunks is None:
            await client.write_event(Synthesize(text=text).event())
        else:
            await client.write_event(SynthesizeStart().event())
            for chunk in chunks:
                await client.write_event(SynthesizeChunk(text=chunk).event())
            await client.write_event(SynthesizeStop().event())
        audio = bytearray()
        while True:
            event = await asyncio.wait_for(client.read_event(), timeout=60)
            if event is None:
                raise AssertionError("Server disconnected before audio-stop")
            if Error.is_type(event.type):
                raise AssertionError(Error.from_event(event))
            if AudioChunk.is_type(event.type):
                audio.extend(AudioChunk.from_event(event).audio)
            if AudioStop.is_type(event.type):
                break
        assert audio, "Server returned empty audio"
        return hashlib.sha256(audio).hexdigest(), len(audio)


class LiveWyomingTests(unittest.IsolatedAsyncioTestCase):
    async def test_japanese_matches_romanized_audio(self):
        self.assertEqual(await synthesize("Playing 宇多田ヒカル."),
                         await synthesize("Playing utada hikaru."))

    async def test_kanji_only_matches_japanese_audio(self):
        self.assertEqual(await synthesize("Playing 東京事変."),
                         await synthesize("Playing toukyou jihen."))

    async def test_chinese_matches_pinyin_audio(self):
        self.assertEqual(await synthesize("Chinese artist 周杰伦."),
                         await synthesize("Chinese artist zhou jie lun."))

    async def test_streaming_name_split_across_chunks(self):
        self.assertEqual(await synthesize("", ["Playing 宇多", "田ヒ", "カル."]),
                         await synthesize("Playing utada hikaru."))

    async def test_streaming_chinese_label_split_across_chunks(self):
        self.assertEqual(await synthesize("", ["Chinese art", "ist 周", "杰伦."]),
                         await synthesize("Chinese artist zhou jie lun."))


if __name__ == "__main__":
    unittest.main()
