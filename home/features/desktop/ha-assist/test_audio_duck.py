import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from audio_duck import SendspinDucker


def stream(index, name, volumes):
    return SimpleNamespace(index=index, proplist={'application.name': name},
                           volume=SimpleNamespace(values=list(volumes)))


class DuckTests(unittest.TestCase):
    def test_only_sendspin_ducked_and_restored_once(self):
        music = stream(1, 'Sendspin', [0.8, 0.6])
        browser = stream(2, 'Chromium', [0.5, 0.5])
        pulse = Mock()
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
