import copy
from datetime import datetime, timedelta, timezone
import json
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import circadian
from circadian import lighting_seconds, parse, target


class CircadianTimeTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 17, 22, 0, tzinfo=timezone.utc)
        self.data = dict(rise='07:45:00', sunset='20:15:00', transition=60,
                         golden=60, dawn=30, dusk=60, day_gain=100, night_gain=70,
                         day_kelvin=6500, night_kelvin=4500)

    def test_legacy_schedule_unchanged(self):
        self.assertEqual(lighting_seconds(self.now, self.data), 22*3600)
        self.assertEqual(target(22*3600, *parse(json.dumps(self.data))), ('night', 4500, 70))

    def test_advances_and_expires_without_network(self):
        self.data['override'] = dict(offset=-5*3600, expires=(self.now+timedelta(minutes=15)).timestamp())
        self.assertEqual(lighting_seconds(self.now, self.data), 17*3600)
        self.assertEqual(lighting_seconds(self.now+timedelta(minutes=10), self.data), 17*3600+600)
        self.assertEqual(lighting_seconds(self.now+timedelta(minutes=15), self.data), 22*3600+900)
        self.assertEqual(target(lighting_seconds(self.now, self.data), *parse(json.dumps(self.data))), ('day', 6500, 100))

    def test_screens_day_settings_immediately_at_wake(self):
        for rise in ('07:45:00', '22:00:00'):
            data = {**self.data, 'rise': rise,
                    'sunset': '20:15:00' if rise == '07:45:00' else '10:30:00'}
            start, span, parsed = parse(json.dumps(data))
            for delta in (0, 1, 1800, 3600):
                with self.subTest(rise=rise, delta=delta):
                    self.assertEqual(target((start+delta) % 86400, start, span, parsed)[1:],
                                     (6500, 100))
            self.assertEqual(target((start-1) % 86400, start, span, parsed)[1:], (4500, 70))
            self.assertEqual(target((start+span-1800) % 86400, start, span, parsed)[1:], (5500, 85))
            self.assertEqual(target((start+span) % 86400, start, span, parsed)[1:], (4500, 70))

    def test_screen_evening_and_night_curve_unchanged(self):
        start, span, data = parse(json.dumps(self.data))
        for age in range(data['transition']*60, 86400):
            daylight = max(0, min(1, min(age, span-age)/(data['transition']*60)))
            expected = tuple(round((1-daylight)*data['night_'+key] + daylight*data['day_'+key])
                             for key in ('kelvin', 'gain'))
            self.assertEqual(target((start+age) % 86400, start, span, data)[1:], expected)

    def test_midnight_wrap_and_restore(self):
        self.data['override'] = dict(offset=3*3600, expires=self.now.timestamp()+900)
        self.assertEqual(lighting_seconds(self.now, self.data), 3600)
        self.data['override'] = {}
        self.assertEqual(lighting_seconds(self.now, self.data), 22*3600)

    def test_rejects_corrupt_override(self):
        for override in (None, [], {'offset': '5'}, {'expires': float('nan')}, {'offset': 90000}):
            data = copy.deepcopy(self.data)
            data['override'] = override
            with self.subTest(override=override), self.assertRaises(ValueError):
                parse(json.dumps(data))

    def test_subscription_uses_disconnect_cleanup_and_parses_pty_output(self):
        # PTYs use CRLF and can merge SSH diagnostics into stdout.
        output = 'Connection diagnostic\r\n' + json.dumps(self.data) + '\r\n'
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(circadian, 'cache', Path(directory)/'day.json'), \
                patch.dict(circadian.os.environ, CIRCADIAN_HOSTS='/known-hosts'), \
                patch.object(circadian.sp, 'Popen') as popen, \
                patch.object(circadian.time, 'sleep', side_effect=InterruptedError):
            popen.return_value.__enter__.return_value.stdout = StringIO(output)
            try:
                with self.assertRaises(InterruptedError):
                    circadian.subscribe()
                args = popen.call_args.args[0]
                self.assertIn('-tt', args)
                self.assertNotIn('-T', args)
                self.assertEqual(json.loads(circadian.cache.read_text()), self.data)
                self.assertTrue(circadian.changed.is_set())
            finally:
                circadian.changed.clear()


if __name__ == '__main__':
    unittest.main()
