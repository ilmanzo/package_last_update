import json
import io
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from last_update import convert_to_epoch, get_last_changes, parse_args, run


class TestEpochParsing(unittest.TestCase):

    def test_date_with_year(self):
        expected = int(datetime(2022, 12, 17, tzinfo=timezone.utc).timestamp())
        self.assertEqual(expected, convert_to_epoch('Dec 17 2022'))

    def test_date_without_year(self):
        now = datetime(2026, 8, 14, 12, 0)
        ref = int(datetime(2026, 1, 22, 15, 35, tzinfo=timezone.utc).timestamp())
        self.assertEqual(ref, convert_to_epoch('Jan 22 15:35', now=now))

    def test_yearless_date_in_future_rolls_back(self):
        # a change dated 'Dec 15' seen in January belongs to the previous year
        now = datetime(2026, 1, 10, 9, 0)
        ref = int(datetime(2025, 12, 15, 10, 44, tzinfo=timezone.utc).timestamp())
        self.assertEqual(ref, convert_to_epoch('Dec 15 10:44', now=now))

    def test_aware_now_uses_utc_year(self):
        # A clock in UTC+02 has already entered 2027 while OBS is still in 2026.
        now = datetime(2027, 1, 1, 1, 15, tzinfo=timezone(timedelta(hours=2)))
        expected = int(datetime(2026, 12, 31, 23, 0, tzinfo=timezone.utc).timestamp())
        self.assertEqual(expected, convert_to_epoch('Dec 31 23:00', now=now))

    def test_same_minute_is_not_previous_year(self):
        now = datetime(2026, 7, 1, 10, 4, tzinfo=timezone.utc)
        self.assertEqual(int(now.timestamp()), convert_to_epoch('Jul 01 10:04', now=now))

    def test_explicit_leap_date(self):
        expected = int(datetime(2024, 2, 29, tzinfo=timezone.utc).timestamp())
        self.assertEqual(expected, convert_to_epoch('Feb 29  2024'))

    def test_yearless_leap_date_in_current_year(self):
        now = datetime(2024, 3, 1, tzinfo=timezone.utc)
        expected = int(datetime(2024, 2, 29, 23, 59, tzinfo=timezone.utc).timestamp())
        self.assertEqual(expected, convert_to_epoch('Feb 29 23:59', now=now))

    def test_yearless_leap_date_from_previous_year(self):
        now = datetime(2025, 1, 1, tzinfo=timezone.utc)
        expected = int(datetime(2024, 2, 29, 10, 44, tzinfo=timezone.utc).timestamp())
        self.assertEqual(expected, convert_to_epoch('Feb 29 10:44', now=now))

    def test_invalid_date(self):
        now = datetime(2026, 8, 14, tzinfo=timezone.utc)
        for value in ('foobar', '', 'Feb 29 2025', 'Feb 29 12:00',
                      'Apr 31 2026', 'Jul 01 24:00', 'Jul 01 10:60', 'Foo 15 2026'):
            with self.subTest(value=value):
                self.assertIsNone(convert_to_epoch(value, now=now))


class TestChangesListing(unittest.TestCase):
    osc_cmd = ['osc', '--apiurl', 'https://api.opensuse.org']
    project = 'openSUSE:Factory'
    package = 'demo'

    @patch('last_update.subprocess.run')
    def test_ignores_backup_and_parses_exact_changes_filename(self, cmd):
        cmd.return_value = subprocess.CompletedProcess([], 0, stdout=(
            '0123456789abcdef0123456789abcdef      10       100 Dec 17  2022 demo.changes.old\n'
            '0123456789abcdef0123456789abcdef      11       200 Jul 01 10:04 demo.changes\n'
        ))
        self.assertEqual(['Jul', '01', '10:04'], get_last_changes(self.osc_cmd, self.project, self.package))
        cmd.assert_called_once_with(self.osc_cmd + ['ls', '-l', f'{self.project}/{self.package}'],
                                    capture_output=True, text=True, timeout=30)

    @patch('last_update.subprocess.run')
    def test_no_exact_changes_file(self, cmd):
        cmd.return_value = subprocess.CompletedProcess([], 0, stdout=(
            '0123456789abcdef0123456789abcdef      10       100 Dec 17  2022 demo.changes.old\n'
        ))
        self.assertEqual([], get_last_changes(self.osc_cmd, self.project, self.package))

    @patch('last_update.subprocess.run')
    def test_failed_listing_is_not_parsed(self, cmd):
        cmd.return_value = subprocess.CompletedProcess([], 1, stdout=(
            '0123456789abcdef0123456789abcdef      11       200 Jul 01 10:04 demo.changes\n'
        ))
        self.assertEqual([], get_last_changes(self.osc_cmd, self.project, self.package))

    @patch('last_update.subprocess.run', side_effect=subprocess.TimeoutExpired('osc', 30))
    def test_listing_timeout(self, cmd):
        self.assertEqual([], get_last_changes(self.osc_cmd, self.project, self.package))

    @patch('last_update.anitya_upstream', return_value=None)
    @patch('last_update.is_newer_on_repology', return_value=(0, None))
    @patch('last_update.get_obs_version', return_value='1.2.3')
    @patch('last_update.cli_tools_installed', return_value=True)
    @patch('last_update.subprocess.run')
    def test_machine_readable_output_uses_utc_epoch(self, cmd, tools, version, repology, anitya):
        cmd.return_value = subprocess.CompletedProcess([], 0, stdout=(
            '0123456789abcdef0123456789abcdef      10       100 Dec 17  2022 demo.changes\n'
        ))
        with patch('sys.stdout', new_callable=io.StringIO) as output:
            self.assertEqual(0, run(parse_args(['demo', '-m'])))
            result = json.loads(output.getvalue())
        self.assertEqual('Dec 17 2022', result['changed'])
        self.assertEqual(int(datetime(2022, 12, 17, tzinfo=timezone.utc).timestamp()), result['changed_epoch'])


if __name__ == '__main__':
    unittest.main()
