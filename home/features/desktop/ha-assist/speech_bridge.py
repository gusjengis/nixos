"""Expose the existing Parakeet HTTP recognizer to Home Assistant over Wyoming."""
import asyncio
import io
import logging
import re
import wave

import aiohttp
from wyoming.asr import Transcript, Transcribe
from wyoming.audio import AudioStart, AudioChunk, AudioStop
from wyoming.error import Error
from wyoming.info import AsrModel, AsrProgram, Attribution, Describe, Info
from wyoming.server import AsyncEventHandler, AsyncServer

LOG = logging.getLogger(__name__)
MAX_AUDIO_BYTES = 16000 * 2 * 60  # One minute; bound each client's audio buffer.
ATTRIBUTION = Attribution(name="NVIDIA", url="https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3")
WAKE_WORD = re.compile(r"(?<![\w’'-])alexa(?=$|[\s,.:;!?—–])[\s,.:;!?—–-]*", re.IGNORECASE)
INFO = Info(asr=[AsrProgram(
    name="parakeet", attribution=ATTRIBUTION, installed=True,
    description="Alpha Parakeet V3", version="1",
    models=[AsrModel(name="parakeet-tdt-0.6b-v3", attribution=ATTRIBUTION,
                     installed=True, description="Parakeet V3", version="3", languages=["en"])],
)])


def clean_transcript(text):
    """Discard pre-roll through the first standalone Alexa, keeping its command."""
    text = text.strip()
    wake = WAKE_WORD.search(text)
    return text[wake.end():].strip() if wake else text


class Handler(AsyncEventHandler):
    def __init__(self, *args):
        super().__init__(*args)
        self.audio = bytearray()
        self.started = False

    async def handle_event(self, event):
        if Describe.is_type(event.type):
            await self.write_event(INFO.event())
        elif Transcribe.is_type(event.type):
            self.audio.clear()
            self.started = False
        elif AudioStart.is_type(event.type):
            audio = AudioStart.from_event(event)
            if (audio.rate, audio.width, audio.channels) != (16000, 2, 1):
                await self.write_event(Error(text="Expected 16 kHz mono 16-bit PCM", code="format").event())
                return False
            self.audio.clear()
            self.started = True
        elif AudioChunk.is_type(event.type):
            if not self.started:
                return False
            self.audio.extend(AudioChunk.from_event(event).audio)
            if len(self.audio) > MAX_AUDIO_BYTES:
                await self.write_event(Error(text="Speech exceeds one minute", code="too-long").event())
                return False
        elif AudioStop.is_type(event.type):
            if not self.started or not self.audio:
                await self.write_event(Error(text="No audio received", code="no-audio").event())
                return True
            self.started = False
            output = io.BytesIO()
            with wave.open(output, "wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
                wav.writeframes(self.audio)
            self.audio.clear()
            form = aiohttp.FormData()
            form.add_field("file", output.getvalue(), filename="speech.wav", content_type="audio/wav")
            try:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40)) as session:
                    async with session.post("http://alpha:8765/transcribe", data=form) as response:
                        response.raise_for_status()
                        result = await response.json()
                await self.write_event(Transcript(text=clean_transcript(result["text"]), language="en").event())
                LOG.info("Transcription completed")
            except (aiohttp.ClientError, TimeoutError, KeyError, ValueError):
                LOG.exception("Parakeet transcription failed")
                await self.write_event(Error(text="Parakeet unavailable", code="transcription-failed").event())
        return True


async def main():
    server = AsyncServer.from_uri("tcp://127.0.0.1:10300")
    await server.run(Handler)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
