"""
Tests for disk_reporter.py
Run with: python -m pytest test_disk_reporter.py -v
"""
import json
import unittest
import urllib.error
from unittest.mock import patch, MagicMock
from io import StringIO
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))
from disk_reporter import bytes_to_human, get_partition_usage, build_terminal_report, send_slack


class TestBytesToHuman(unittest.TestCase):
    """Tests for the bytes_to_human() helper."""

    def test_bytes(self):
        self.assertEqual(bytes_to_human(512), "512.0 B")

    def test_kilobytes(self):
        self.assertEqual(bytes_to_human(1024), "1.0 KB")

    def test_megabytes(self):
        self.assertEqual(bytes_to_human(1024 * 1024), "1.0 MB")

    def test_gigabytes(self):
        self.assertEqual(bytes_to_human(1024 ** 3), "1.0 GB")

    def test_terabytes(self):
        self.assertEqual(bytes_to_human(1024 ** 4), "1.0 TB")

    def test_fractional(self):
        result = bytes_to_human(1536)   # 1.5 KB
        self.assertIn("1.5", result)
        self.assertIn("KB", result)

    def test_zero(self):
        self.assertEqual(bytes_to_human(0), "0.0 B")


class TestPartitionUsage(unittest.TestCase):
    """Tests for get_partition_usage()."""

    def test_returns_list(self):
        result = get_partition_usage()
        self.assertIsInstance(result, list)

    def test_each_item_has_required_keys(self):
        result = get_partition_usage()
        if result:   # may be empty in sandbox
            for item in result:
                for key in ["mount", "total", "used", "free", "percent"]:
                    self.assertIn(key, item, f"Missing key '{key}' in partition data")

    def test_percent_range(self):
        result = get_partition_usage()
        for item in result:
            self.assertGreaterEqual(item["percent"], 0)
            self.assertLessEqual(item["percent"], 100)

    def test_sorted_descending(self):
        result = get_partition_usage()
        percents = [p["percent"] for p in result]
        self.assertEqual(percents, sorted(percents, reverse=True))


class TestBuildTerminalReport(unittest.TestCase):
    """Tests for build_terminal_report()."""

    def _make_partition(self, mount, pct):
        total = 100 * 1024 ** 3   # 100 GB
        used  = int(total * pct / 100)
        return {
            "mount":   mount,
            "total":   total,
            "used":    used,
            "free":    total - used,
            "percent": pct,
        }

    def test_returns_string(self):
        partitions = [self._make_partition("/", 50)]
        top_dirs   = [{"path": "/usr", "name": "usr",
                       "size_bytes": 1024**3, "size_human": "1.0 GB"}]
        result = build_terminal_report(partitions, top_dirs, "/", 80)
        self.assertIsInstance(result, str)
        self.assertIn("Disk Usage Report", result)

    def test_warning_appears_when_above_threshold(self):
        partitions = [self._make_partition("/", 90)]
        top_dirs   = []
        result = build_terminal_report(partitions, top_dirs, "/", 80)
        self.assertIn("WARNING", result)

    def test_no_warning_when_below_threshold(self):
        partitions = [self._make_partition("/", 50)]
        top_dirs   = []
        result = build_terminal_report(partitions, top_dirs, "/", 80)
        self.assertNotIn("WARNING", result)

    def test_top_dirs_listed(self):
        partitions = [self._make_partition("/", 40)]
        top_dirs   = [
            {"path": "/usr",  "name": "usr",  "size_bytes": 2*1024**3, "size_human": "2.0 GB"},
            {"path": "/home", "name": "home", "size_bytes": 1*1024**3, "size_human": "1.0 GB"},
        ]
        result = build_terminal_report(partitions, top_dirs, "/", 80)
        self.assertIn("/usr",  result)
        self.assertIn("/home", result)


class TestSendSlack(unittest.TestCase):
    """Tests for send_slack() — mocks all HTTP calls."""

    @patch("urllib.request.urlopen")
    def test_sends_on_success(self, mock_urlopen):
        mock_resp        = MagicMock()
        mock_resp.status = 200
        mock_urlopen.return_value.__enter__ = lambda s: mock_resp
        mock_urlopen.return_value.__exit__  = MagicMock(return_value=False)

        result = send_slack("https://hooks.slack.com/fake", "report text", [])
        self.assertTrue(result)
        mock_urlopen.assert_called_once()

    @patch("urllib.request.urlopen")
    def test_returns_false_on_network_error(self, mock_urlopen):
        mock_urlopen.side_effect = urllib.error.URLError("connection refused")
        result = send_slack("https://hooks.slack.com/fake", "report text", [])
        self.assertFalse(result)

    @patch("urllib.request.urlopen")
    def test_payload_contains_warning_on_high_usage(self, mock_urlopen):
        mock_resp        = MagicMock()
        mock_resp.status = 200
        mock_urlopen.return_value.__enter__ = lambda s: mock_resp
        mock_urlopen.return_value.__exit__  = MagicMock(return_value=False)

        warnings = [{"mount": "/", "percent": 92, "free": 1024}]
        send_slack("https://hooks.slack.com/fake", "report", warnings)

        # Inspect what was actually sent
        call_args = mock_urlopen.call_args
        request_obj = call_args[0][0]
        payload = json.loads(request_obj.data.decode("utf-8"))
        self.assertIn("WARNING", payload["text"])

    @patch("urllib.request.urlopen")
    def test_payload_is_all_clear_when_no_warnings(self, mock_urlopen):
        mock_resp        = MagicMock()
        mock_resp.status = 200
        mock_urlopen.return_value.__enter__ = lambda s: mock_resp
        mock_urlopen.return_value.__exit__  = MagicMock(return_value=False)

        send_slack("https://hooks.slack.com/fake", "report", [])

        call_args   = mock_urlopen.call_args
        request_obj = call_args[0][0]
        payload     = json.loads(request_obj.data.decode("utf-8"))
        self.assertIn("all clear", payload["text"])


if __name__ == "__main__":
    unittest.main()
