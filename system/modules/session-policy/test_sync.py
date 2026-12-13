import subprocess
import unittest
from unittest.mock import Mock

from sync import QUERY, bedtime, sync


class SyncTests(unittest.TestCase):
    def test_offset(self):
        self.assertEqual(bedtime('23:30:00\n'), '23:00')
        self.assertEqual(bedtime('22:15:00'), '21:45')
        self.assertEqual(bedtime('00:15:00'), '23:45')
        self.assertEqual(bedtime('00:30:00'), '00:00')

    def test_invalid_states(self):
        for value in ['unknown', 'unavailable', '', '25:00:00', '23:30:00+01:00']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                bedtime(value)

    def test_uses_existing_arbitration(self):
        run = Mock(side_effect=[subprocess.CompletedProcess([], 0, '23:30:00'),
                                subprocess.CompletedProcess([], 0)])
        sync(['reader'], 'python', 'policy', run)
        self.assertEqual(run.call_args_list[0].kwargs['input'], QUERY)
        self.assertEqual(run.call_args_list[1].args[0],
                         ['python', 'policy', 'adopt', '23:00'])

    def test_unavailable_keeps_existing_schedule(self):
        for error in [subprocess.TimeoutExpired('reader', 20),
                      subprocess.CalledProcessError(1, 'reader'), OSError('offline')]:
            run = Mock(side_effect=error)
            sync(['reader'], 'python', 'policy', run)
            self.assertEqual(run.call_count, 1)
        run = Mock(return_value=subprocess.CompletedProcess([], 0, 'unavailable'))
        sync(['reader'], 'python', 'policy', run)
        self.assertEqual(run.call_count, 1)

    def test_rejected_change_is_not_retried_without_gate(self):
        run = Mock(side_effect=[subprocess.CompletedProcess([], 0, '23:30:00'),
                                subprocess.CompletedProcess([], 2)])
        sync(['reader'], 'python', 'policy', run)
        self.assertEqual(run.call_count, 2)


if __name__ == '__main__':
    unittest.main()
