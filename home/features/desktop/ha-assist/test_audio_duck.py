import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from audio_duck import SendspinDucker


def stream(index, name, volumes):
    return SimpleNamespace(index=index, client=index, proplist={'application.name': name},
                           volume=SimpleNamespace(values=list(volumes)))


class DuckTests(unittest.TestCase):
    def test_tagged_native_stream_without_hardware_monitor(self):
        music = stream(1, 'PipeWire ALSA', [1.0])
        music.proplist['application.id'] = 'org.sendspin.cli'
        pulse = Mock()
        pulse.client_list.return_value = []
        pulse.sink_input_list.return_value = [music]
        ducker = SendspinDucker(pulse)
        ducker.sync(True)
        self.assertEqual(music.volume.values, [0.35])
        ducker.sync(False)
        self.assertEqual(music.volume.values, [1.0])

    def test_song_replacement_inherits_duck_even_across_idle_gap(self):
        for during_command in (True, False):
            with self.subTest(during_command=during_command):
                pulse = Mock()
                pulse.client_list.return_value = []
                pulse.sink_input_list.return_value = [stream(1, 'Sendspin', [1.0, 0.8])]
                ducker = SendspinDucker(pulse)
                ducker.sync(True)
                pulse.sink_input_list.return_value = []
                ducker.sync(during_command)
                replacement = stream(2, 'Sendspin', [0.350006, 0.28])
                pulse.sink_input_list.return_value = [replacement]
                if during_command:
                    ducker.sync(True)
                    self.assertEqual(replacement.volume.values, [0.350006, 0.28])
                ducker.sync(False)
                self.assertEqual(replacement.volume.values, [1.0, 0.8])

    def test_alsa_playback_owned_by_monitor_process(self):
        music, other = [stream(i, 'PipeWire ALSA [python3.14]', [1.0]) for i in (1, 2)]
        pulse = Mock()
        pulse.sink_input_list.return_value = [music, other]
        pulse.client_list.return_value = [
            SimpleNamespace(index=3, proplist={'application.id': 'org.sendspin.cli',
                                               'application.process.id': '6012'}),
            SimpleNamespace(index=1, proplist={'application.process.id': '6012'}),
            SimpleNamespace(index=2, proplist={'application.process.id': '9876'}),
        ]
        ducker = SendspinDucker(pulse)
        ducker.sync(True)
        self.assertEqual(music.volume.values, [0.35])
        self.assertEqual(other.volume.values, [1.0])
        pulse.client_list.return_value = []
        ducker.sync(False)
        self.assertEqual(music.volume.values, [1.0])

    def test_only_sendspin_ducked_and_restored_once(self):
        music = stream(1, 'Sendspin', [0.8, 0.6])
        browser = stream(2, 'Chromium', [0.5, 0.5])
        pulse = Mock()
        pulse.client_list.return_value = []
        pulse.sink_input_list.return_value = [music, browser]
        ducker = SendspinDucker(pulse)
        ducker.sync(True)
        self.assertAlmostEqual(music.volume.values[0], 0.28)
        self.assertEqual(browser.volume.values, [0.5, 0.5])
        ducker.sync(True)
        self.assertEqual(pulse.volume_set.call_count, 1)
        ducker.sync(False)
        self.assertEqual(music.volume.values, [0.8, 0.6])
        self.assertEqual(ducker.original, {})

    def test_new_stream_and_disappeared_stream(self):
        pulse = Mock()
        pulse.client_list.return_value = []
        pulse.sink_input_list.return_value = []
        ducker = SendspinDucker(pulse)
        ducker.sync(True)
        music = stream(3, 'Sendspin', [1.0])
        pulse.sink_input_list.return_value = [music]
        ducker.sync(True)
        self.assertEqual(music.volume.values, [0.35])
        pulse.sink_input_list.return_value = []
        ducker.sync(False)
        self.assertEqual(ducker.original, {})


if __name__ == '__main__':
    unittest.main()
