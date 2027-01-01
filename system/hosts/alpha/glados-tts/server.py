"""Voice-only Wyoming adapter; retain speech cleanup without changing reply text."""
import argparse
import asyncio
import re

from sentence_stream import SentenceBoundaryDetector
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.client import AsyncTcpClient
from wyoming.error import Error
from wyoming.info import Describe, Info
from wyoming.server import AsyncEventHandler, AsyncServer
from wyoming.tts import (
    Synthesize, SynthesizeChunk, SynthesizeStart, SynthesizeStop,
    SynthesizeStopped, SynthesizeVoice,
)

from romanize import romanize


def clean_text(text):
    text = re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", text)
    text = re.sub(r"_{1,2}([^_]+)_{1,2}", r"\1", text)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-*]\s+", "", text, flags=re.MULTILINE)
    return romanize(" ".join(text.split()))


class Handler(AsyncEventHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.streaming = False
        self.started = False
        self.voice = SynthesizeVoice(name="deadpan")
        self.sentences = None

    async def speak(self, text):
        text = clean_text(text)
        if not text:
            return
        async with AsyncTcpClient("127.0.0.1", 10212) as backend:
            await backend.write_event(Synthesize(text=text, voice=self.voice).event())
            while True:
                event = await asyncio.wait_for(backend.read_event(), 60)
                if event is None:
                    raise ConnectionError("GLaDOS engine disconnected before audio-stop")
                if Error.is_type(event.type):
                    raise RuntimeError(Error.from_event(event).text)
                if AudioStart.is_type(event.type) and not self.started:
                    self.started = True
                    await self.write_event(event)
                elif AudioChunk.is_type(event.type):
                    await self.write_event(event)
                elif AudioStop.is_type(event.type):
                    break

    async def finish(self):
        if not self.started:
            await self.write_event(AudioStart(rate=24000, width=2, channels=1).event())
        await self.write_event(AudioStop().event())
        if self.streaming:
            await self.write_event(SynthesizeStopped().event())
        self.streaming = False
        self.started = False

    async def handle_event(self, event):
        try:
            if Describe.is_type(event.type):
                async with AsyncTcpClient("127.0.0.1", 10212) as backend:
                    await backend.write_event(event)
                    response = await asyncio.wait_for(backend.read_event(), 15)
                    if response is None or not Info.is_type(response.type):
                        raise ConnectionError("GLaDOS engine did not describe its voices")
                    info = Info.from_event(response)
                    # Retain the existing English pipeline language identifier.
                    for program in info.tts:
                        for voice in program.voices:
                            voice.languages = ["en"]
                    await self.write_event(info.event())
            elif SynthesizeStart.is_type(event.type):
                start = SynthesizeStart.from_event(event)
                self.voice = start.voice or SynthesizeVoice(name="deadpan")
                self.streaming, self.started = True, False
                self.sentences = SentenceBoundaryDetector()
            elif SynthesizeChunk.is_type(event.type) and self.streaming:
                for sentence in self.sentences.add_chunk(SynthesizeChunk.from_event(event).text):
                    await self.speak(sentence)
            elif SynthesizeStop.is_type(event.type) and self.streaming:
                rest = self.sentences.finish()
                if rest:
                    await self.speak(rest)
                await self.finish()
            elif Synthesize.is_type(event.type) and not self.streaming:
                request = Synthesize.from_event(event)
                self.voice = request.voice or SynthesizeVoice(name="deadpan")
                self.started = False
                await self.speak(request.text)
                await self.finish()
        except (OSError, RuntimeError, TimeoutError) as error:
            await self.write_event(Error(text=str(error), code="glados-synthesis").event())
            return False
        return True


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", required=True)
    args = parser.parse_args()
    server = AsyncServer.from_uri(f"tcp://{args.host}:10211")
    await server.run(Handler)


if __name__ == "__main__":
    asyncio.run(main())
