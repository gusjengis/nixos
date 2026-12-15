import os
import sys
import unittest
from unittest.mock import Mock, patch

import assist


class PushToTalkTests(unittest.TestCase):
    def test_native_identity_and_announcement(self):
        requests = Mock()
        requests.post.side_effect = [
            Mock(json=lambda: {'text': 'airflow'}),
            Mock(json=lambda: {'response': {'speech': {'plain': {'speech': 'Office blind set.'}}}}),
            Mock(json=lambda: []),
        ]
        env = {'ASSIST_ASR': 'http://asr/transcribe', 'ASSIST_HA': 'http://ha',
               'ASSIST_DEVICE_ID': 'native-device', 'ASSIST_SATELLITE': 'assist_satellite.pc'}
        with patch.dict(os.environ, env), patch.dict(sys.modules, {'requests': requests}), \
                patch.object(assist, 'token', return_value='test-token'):
            assist.respond(b'audio')
        payload = requests.post.call_args_list[1].kwargs['json']
        self.assertEqual(payload['device_id'], 'native-device')
        self.assertEqual(payload['satellite_id'], 'assist_satellite.pc')
        announcement = requests.post.call_args_list[2]
        self.assertTrue(announcement.args[0].endswith('/services/assist_satellite/announce'))
        self.assertEqual(announcement.kwargs['json'], {
            'entity_id': 'assist_satellite.pc', 'message': 'Office blind set.', 'preannounce': False})
        requests.get.assert_not_called()

    def test_empty_transcript_has_no_side_effect(self):
        requests = Mock()
        requests.post.return_value.json.return_value = {'text': ' '}
        with patch.dict(os.environ, {'ASSIST_ASR': 'http://asr/transcribe'}), \
                patch.dict(sys.modules, {'requests': requests}):
            with self.assertRaisesRegex(RuntimeError, 'No speech'):
                assist.respond(b'audio')
        self.assertEqual(requests.post.call_count, 1)


if __name__ == '__main__':
    unittest.main()
