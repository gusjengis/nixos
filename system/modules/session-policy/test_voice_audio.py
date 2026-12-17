"""Focused mute/exemption/restoration tests; no real audio required."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from unittest.mock import patch

from voice_audio import Guard, SoftMute, VOICE_ID, SENDSPIN_ID


def stream(index, muted=False, app="desktop", serial=None):
    return SimpleNamespace(index=index, mute=False, soft_mute=muted, proplist={
        "application.id": app, "object.serial": str(serial or index),
    })


class Pulse:
    def __init__(self, *streams):
        self.streams = list(streams)
        self.cookie = 1

    def server_info(self):
        return self

    def sink_input_list(self):
        return self.streams

    def mute_state(self, stream):
        return stream.soft_mute

    def set_mute(self, stream, muted):
        stream.soft_mute = muted


class Tests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.state = Path(self.directory.name) / "state.json"
        self.guard = Guard(self.state)

    def test_desktop_muted_voice_exempt_original_mutes_restored(self):
        pulse = Pulse(stream(1), stream(2, True), stream(3, app=VOICE_ID))
        self.guard.apply(pulse)
        self.assertEqual([item.soft_mute for item in pulse.streams], [True, True, False])
        self.guard.restore(pulse)
        self.assertEqual([item.soft_mute for item in pulse.streams], [False, True, False])

    def test_new_streams_and_attempts_to_unmute(self):
        pulse = Pulse(stream(1))
        self.guard.apply(pulse)
        pulse.streams[0].mute = False
        pulse.streams.extend([stream(2), stream(3, app=VOICE_ID)])
        self.guard.apply(pulse)
        self.assertEqual([item.soft_mute for item in pulse.streams], [True, True, False])

    def test_crash_restart_retains_original_mutes(self):
        pulse = Pulse(stream(1))
        self.guard.apply(pulse)
        guard = Guard(self.state)
        guard.apply(pulse)
        guard.restore(pulse)
        self.assertFalse(pulse.streams[0].soft_mute)

    def test_reused_index_does_not_restore_other_stream(self):
        pulse = Pulse(stream(1))
        self.guard.apply(pulse)
        pulse.streams = [stream(1, True, serial=200)]
        self.guard.restore(pulse)
        self.assertTrue(pulse.streams[0].soft_mute)

    def test_new_server_does_not_restore_old_state(self):
        pulse = Pulse(stream(1))
        self.guard.apply(pulse)
        pulse.cookie = 2
        pulse.streams = [stream(1, True)]
        self.guard.apply(pulse)
        self.guard.restore(pulse)
        self.assertTrue(pulse.streams[0].soft_mute)

    def test_guard_never_unmutes_voice(self):
        pulse = Pulse(stream(1, True, app=VOICE_ID))
        self.guard.apply(pulse)
        self.guard.restore(pulse)
        self.assertTrue(pulse.streams[0].soft_mute)

    def test_sendspin_exempt_even_across_track_change(self):
        pulse = Pulse(stream(1, app=SENDSPIN_ID), stream(2))
        self.guard.apply(pulse)
        pulse.streams[0] = stream(3, app=SENDSPIN_ID)
        self.guard.apply(pulse)
        self.assertFalse(pulse.streams[0].soft_mute)
        self.assertTrue(pulse.streams[1].soft_mute)

    def test_regular_mute_never_changed_or_inherited_by_replacement(self):
        pulse = Pulse(stream(1))
        self.guard.apply(pulse)
        self.assertFalse(pulse.streams[0].mute)
        # WirePlumber restores ordinary mute, not the temporary softMute.
        replacement = stream(2, muted=pulse.streams[0].mute)
        pulse.streams = [replacement]
        self.guard.apply(pulse)
        self.guard.restore(pulse)
        self.assertFalse(replacement.soft_mute)
        self.assertFalse(replacement.mute)

    def test_intentional_user_mute_preserved(self):
        pulse = Pulse(stream(1))
        pulse.streams[0].mute = True
        self.guard.apply(pulse)
        self.guard.restore(pulse)
        self.assertTrue(pulse.streams[0].mute)
        self.assertFalse(pulse.streams[0].soft_mute)

    def test_backend_sets_only_nonpersistent_softmute(self):
        item = stream(1)
        item.proplist['object.id'] = '123'
        node = {'id': 123, 'info': {'props': {'object.serial': 1},
                                 'params': {'Props': [{'softMute': False, 'mute': True}]}}}
        import json
        with patch.dict('os.environ', {'PW_DUMP': 'pw-dump', 'PW_CLI': 'pw-cli'}), \
                patch('voice_audio.subprocess.check_output', return_value=json.dumps([node])), \
                patch('voice_audio.subprocess.run') as run:
            backend = SoftMute(None)
            self.assertFalse(backend.mute_state(item))
            backend.set_mute(item, True)
            self.assertEqual(json.loads(run.call_args.args[0][-1]), {'softMute': True})

    def test_backend_rejects_reused_node_id(self):
        item = stream(1)
        item.proplist['object.id'] = '123'
        with patch.dict('os.environ', {'PW_DUMP': 'pw-dump'}), \
                patch('voice_audio.subprocess.check_output', return_value='[{"id":123,"info":{"props":{"object.serial":2}}}]'):
            with self.assertRaises(RuntimeError):
                SoftMute(None).mute_state(item)


if __name__ == "__main__":
    unittest.main()
