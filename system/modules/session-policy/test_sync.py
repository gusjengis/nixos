import contextlib
import io
import json
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

from sync import QUERY, bedtime, sync


class SyncTests(unittest.TestCase):
    def test_offset(self):
        self.assertEqual(bedtime('23:30:00\n', '60.0'), '22:30')
        self.assertEqual(bedtime('22:15:00', '60'), '21:15')
        self.assertEqual(bedtime('00:15:00', '60'), '23:15')
        self.assertEqual(bedtime('01:00:00', '60'), '00:00')
        self.assertEqual(bedtime('23:30:00', '30'), '23:00')
        self.assertEqual(bedtime('23:30:00', '0'), '23:30')
        self.assertEqual(bedtime('06:00:00', '480'), '22:00')

    def test_invalid_states(self):
        for value in ['unknown', 'unavailable', '', '25:00:00', '23:30:00+01:00']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                bedtime(value, '60')

    def test_invalid_duration(self):
        for value in ['unknown', 'unavailable', '', '-1', '481', '60.5', 'nan', 'inf']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                bedtime('23:30:00', value)

    def test_recorder_reads_latest_states(self):
        with tempfile.NamedTemporaryFile(suffix='.db') as db:
            connection = sqlite3.connect(db.name)
            connection.executescript('''
                CREATE TABLE states_meta (metadata_id INTEGER, entity_id TEXT);
                CREATE TABLE states (state_id INTEGER, metadata_id INTEGER, state TEXT);
                INSERT INTO states_meta VALUES (1, 'input_datetime.sleep_time'),
                    (2, 'input_number.circadian_wind_down_duration');
                INSERT INTO states VALUES (1, 1, '23:30:00'), (2, 2, '30.0'),
                    (3, 2, '60.0');
            ''')
            connection.close()
            query = QUERY.replace('/config/home-assistant_v2.db', db.name)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                exec(query, {})
            self.assertEqual(json.loads(output.getvalue()),
                             {'sleep_time': '23:30:00', 'wind_down_duration': '60.0'})

    def state(self):
        return json.dumps({'sleep_time': '23:30:00', 'wind_down_duration': '60.0'})

    def test_uses_existing_arbitration(self):
        run = Mock(side_effect=[subprocess.CompletedProcess([], 0, self.state()),
                                subprocess.CompletedProcess([], 0)])
        sync(['reader'], 'python', 'policy', run)
        self.assertEqual(run.call_args_list[0].kwargs['input'], QUERY)
        self.assertEqual(run.call_args_list[1].args[0],
                         ['python', 'policy', 'adopt', '22:30'])

    def test_unavailable_keeps_existing_schedule(self):
        for error in [subprocess.TimeoutExpired('reader', 20),
                      subprocess.CalledProcessError(1, 'reader'), OSError('offline')]:
            run = Mock(side_effect=error)
            sync(['reader'], 'python', 'policy', run)
            self.assertEqual(run.call_count, 1)
        for value in ['unavailable', '{}', '[]',
                      '{"sleep_time":"23:30:00","wind_down_duration":"unavailable"}']:
            run = Mock(return_value=subprocess.CompletedProcess([], 0, value))
            sync(['reader'], 'python', 'policy', run)
            self.assertEqual(run.call_count, 1)

    def test_rejected_change_is_not_retried_without_gate(self):
        run = Mock(side_effect=[subprocess.CompletedProcess([], 0, self.state()),
                                subprocess.CompletedProcess([], 2)])
        sync(['reader'], 'python', 'policy', run)
        self.assertEqual(run.call_count, 2)


if __name__ == '__main__':
    unittest.main()
