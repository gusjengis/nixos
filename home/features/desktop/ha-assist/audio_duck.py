"""Lower only the existing Sendspin audio stream while the satellite needs attention."""
import asyncio
import json
import logging
import math
import os
import signal
import subprocess
from array import array

import pulsectl
import websockets

LOG = logging.getLogger(__name__)
DUCK = 0.35


class SendspinDucker:
    def __init__(self, pulse):
        self.pulse = pulse
        self.original = {}
        self.pending = {}
        self.active = False

    def sync(self, active):
        if not active and not self.original and not self.pending:
            return
        # PipeWire exposes Sendspin's ALSA playback as a generic Python client.
        # Its monitor has the application ID and shares the playback process.
        clients = self.pulse.client_list()
        pids = {c.proplist['application.process.id'] for c in clients
                if c.proplist.get('application.id') == 'org.sendspin.cli'
                and c.proplist.get('application.process.id')}
        owners = {c.index for c in clients if c.proplist.get('application.process.id') in pids}
        streams = {s.index: s for s in self.pulse.sink_input_list()
                   if s.index in self.original or s.client in owners
                   or s.proplist.get('application.id') == 'org.sendspin.cli'
                   or 'sendspin' in s.proplist.get('application.name', '').lower()}
        for index in list(self.original):
            if index not in streams:
                # PipeWire may carry the ducked volume across a song change,
                # even when the new stream appears after the idle event.
                key, levels = self.original.pop(index)
                self.pending[key] = levels
        for index, stream in streams.items():
            key = stream.proplist.get('module-stream-restore.id') or stream.proplist.get('application.name')
            if index not in self.original and key in self.pending:
                levels = self.pending.pop(key)
                current = stream.volume.values
                if len(current) == len(levels) and all(
                        abs(v - old * DUCK) < 0.0001 for v, old in zip(current, levels)):
                    self.original[index] = (key, levels)
            if active and index not in self.original:
                # Copy channel volumes; do not change music transport or group volume.
                levels = list(stream.volume.values)
                self.original[index] = (key, levels)
                stream.volume.values = [value * DUCK for value in levels]
                self.pulse.volume_set(stream, stream.volume)
            elif not active and index in self.original:
                stream.volume.values = self.original[index][1]
                self.pulse.volume_set(stream, stream.volume)
                self.original.pop(index)


def play_chime():
    # Soft rising fifth with a short attack and a click-free decay. paplay
    # drains the Pulse stream before returning, unlike a fire-and-forget cue.
    samples = array('h')
    for i in range(4800):
        t = i / 24000
        sample = 0
        for start, hz in ((0, 659), (0.052, 988)):
            age = t - start
            if age > 0:
                envelope = min(1, age / .006, (.2 - t) / .025) * math.exp(-22 * age)
                sample += 4200 * envelope * math.sin(math.tau * hz * age)
        samples.append(round(sample))
    subprocess.run([os.environ['PAPLAY'], '--raw', '--rate=24000', '--channels=1',
                    '--format=s16le', '--latency-msec=25',
                    '--property=application.id=org.home-assistant.voice',
                    '--property=node.name=home-assistant-voice'],
                   input=samples.tobytes(), timeout=2, check=True)


async def confirmations(ducker):
    from assist import token
    while True:
        try:
            async with websockets.connect('ws://t470:8123/api/websocket') as ws:
                await ws.recv()
                await ws.send(json.dumps({'type': 'auth', 'access_token': token()}))
                if json.loads(await ws.recv())['type'] != 'auth_ok':
                    raise RuntimeError('HA authentication failed')
                await ws.send(json.dumps({'id': 1, 'type': 'subscribe_events',
                                          'event_type': 'pc_voice_confirm'}))
                seq = 1
                async for raw in ws:
                    msg = json.loads(raw)
                    if msg.get('success') is False:
                        raise RuntimeError('HA rejected confirmation event')
                    if msg['type'] != 'event':
                        continue
                    ticket = msg['event']['data'].get('ticket')
                    if not ticket:
                        continue
                    await asyncio.to_thread(play_chime)
                    ducker.active = False
                    ducker.sync(False)
                    seq += 1
                    await ws.send(json.dumps({'id': seq, 'type': 'fire_event',
                                              'event_type': 'pc_voice_drained',
                                              'event_data': {'ticket': ticket}}))
                    LOG.info('Chime drained; Sendspin released')
        except (OSError, RuntimeError, subprocess.SubprocessError, pulsectl.PulseError,
                websockets.WebSocketException) as exc:
            LOG.warning('Confirmation unavailable: %s', exc)
            await asyncio.sleep(2)


async def watch():
    while True:
        try:
            with pulsectl.Pulse('assist-sendspin-duck') as pulse:
                ducker = SendspinDucker(pulse)
                listener = None
                try:
                    async with websockets.connect('ws://127.0.0.1:6055/v1') as ws:
                        listener = asyncio.create_task(confirmations(ducker))
                        while True:
                            try:
                                raw = await asyncio.wait_for(ws.recv(), timeout=1)
                            except TimeoutError:
                                ducker.sync(ducker.active)
                                continue
                            event = json.loads(raw)['event']
                            if event in ('wake_word_detected', 'listening', 'thinking',
                                         'tts_speaking', 'timer_ringing'):
                                ducker.active = True
                            elif event in ('idle', 'disconnected', 'wake_word_rejected'):
                                ducker.active = False
                            ducker.sync(ducker.active)
                finally:
                    if listener is not None:
                        listener.cancel()
                        await asyncio.gather(listener, return_exceptions=True)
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
