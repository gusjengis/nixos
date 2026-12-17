"""Temporary desktop soft-muting, independent of saved/user audio mute."""

import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import time

VOICE_ID = "org.home-assistant.voice"
SENDSPIN_ID = "org.sendspin.cli"
SPEAKER_IDS = {VOICE_ID, SENDSPIN_ID}


class StreamGone(RuntimeError):
    pass


class SoftMute:
    """PipeWire softMute is not persisted by WirePlumber's stream-state hook.

    Ordinary Pulse mute is saved, and can outlive a stream that disappears at
    night. Never use it for this policy. Resolve native node IDs afresh and
    check serials before applying changes, since both node/stream IDs get reused.
    """

    def __init__(self, pulse):
        self.pulse = pulse

    def server_info(self):
        return self.pulse.server_info()

    def sink_input_list(self):
        return self.pulse.sink_input_list()

    def node(self, stream):
        node_id = stream.proplist['object.id']
        try:
            nodes = json.loads(subprocess.check_output(
                [os.environ['PW_DUMP'], node_id], timeout=2))
        except subprocess.CalledProcessError as exc:
            raise StreamGone('Playback node disappeared') from exc
        node = next((node for node in nodes
                     if str(node.get('info', {}).get('props', {}).get('object.serial'))
                     == stream.proplist['object.serial']), None)
        if node is None:
            raise StreamGone('Playback node disappeared')
        return node

    def mute_state(self, stream):
        props = self.node(stream)['info']['params']['Props']
        return bool(props[0].get('softMute', False))

    def set_mute(self, stream, muted):
        node = self.node(stream)
        subprocess.run([os.environ['PW_CLI'], 'set-param', str(node['id']),
                        'Props', json.dumps({'softMute': muted})],
                       check=True, timeout=2, stdout=subprocess.DEVNULL)


class Guard:
    def __init__(self, state):
        self.state = Path(state)
        self.original = json.loads(self.state.read_text()) if self.state.exists() else {}
        self.applied = set()

    def save(self):
        temporary = self.state.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.original))
        temporary.replace(self.state)

    @staticmethod
    def identity(cookie, stream):
        # Cookie distinguishes Pulse server restarts; serial distinguishes reused IDs.
        serial = stream.proplist.get("object.serial")
        if serial is None:
            raise RuntimeError("Audio stream has no stable object.serial")
        return f"{cookie}:{serial}"

    def apply(self, pulse):
        cookie = pulse.server_info().cookie
        streams = pulse.sink_input_list()
        live = {self.identity(cookie, stream) for stream in streams}
        retained = {key: value for key, value in self.original.items() if key in live}
        if retained != self.original:
            self.original = retained
            self.save()
        self.applied.intersection_update(live)
        for stream in streams:
            if stream.proplist.get("application.id") in SPEAKER_IDS:
                continue
            key = self.identity(cookie, stream)
            try:
                if key not in self.original:
                    self.original[key] = pulse.mute_state(stream)
                    self.save()  # Save before muting, including across service restarts.
                if key not in self.applied:
                    pulse.set_mute(stream, True)
                    self.applied.add(key)
            except StreamGone:
                continue

    def restore(self, pulse):
        cookie = pulse.server_info().cookie
        for stream in pulse.sink_input_list():
            key = self.identity(cookie, stream)
            if key in self.original:
                try:
                    pulse.set_mute(stream, self.original[key])
                except StreamGone:
                    continue
        self.original.clear()
        self.save()


def notify_ready():
    address = os.environ.get("NOTIFY_SOCKET")
    if address:
        if address.startswith("@"):
            address = "\0" + address[1:]
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as connection:
            connection.sendto(b"READY=1", address)


def main():
    import pulsectl

    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    guard = Guard(Path(os.environ["RUNTIME_DIRECTORY"]) / "soft-mute-state.json")
    with pulsectl.Pulse("assist-night-audio") as connection:
        pulse = SoftMute(connection)
        try:
            guard.apply(pulse)
            notify_ready()
            while running:
                time.sleep(0.1)
                guard.apply(pulse)
        finally:
            guard.restore(pulse)


if __name__ == "__main__":
    main()
