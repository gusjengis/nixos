"""Lower only the existing Sendspin audio stream while the satellite needs attention."""
import asyncio
import json
import logging
import signal

import pulsectl
import websockets

LOG = logging.getLogger(__name__)


class SendspinDucker:
    def __init__(self, pulse):
        self.pulse = pulse
        self.original = {}

    def sync(self, active):
        streams = {s.index: s for s in self.pulse.sink_input_list()
                   if 'sendspin' in s.proplist.get('application.name', '').lower()}
        for index in list(self.original):
            if index not in streams:
                self.original.pop(index)
        for index, stream in streams.items():
            if active and index not in self.original:
                # Copy channel volumes; do not change music transport or group volume.
                self.original[index] = list(stream.volume.values)
                stream.volume.values = [value * 0.35 for value in self.original[index]]
                self.pulse.volume_set(stream, stream.volume)
            elif not active and index in self.original:
                stream.volume.values = self.original.pop(index)
                self.pulse.volume_set(stream, stream.volume)


async def watch():
    while True:
        try:
            with pulsectl.Pulse('assist-sendspin-duck') as pulse:
                ducker = SendspinDucker(pulse)
                try:
                    async with websockets.connect('ws://127.0.0.1:6055/v1') as ws:
                        active = False
                        while True:
                            try:
                                raw = await asyncio.wait_for(ws.recv(), timeout=1)
                            except TimeoutError:
                                ducker.sync(active)
                                continue
                            event = json.loads(raw)['event']
                            if event in ('wake_word_detected', 'listening', 'thinking',
                                         'tts_speaking', 'timer_ringing'):
                                active = True
                            elif event in ('idle', 'disconnected'):
                                active = False
                            ducker.sync(active)
                finally:
                    ducker.sync(False)
        except (OSError, pulsectl.PulseError, websockets.WebSocketException):
            LOG.warning('Satellite/audio unavailable; retrying', exc_info=False)
            await asyncio.sleep(2)


async def main():
    task = asyncio.create_task(watch())
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, task.cancel)
    try:
        await task
    except asyncio.CancelledError:
        pass


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
