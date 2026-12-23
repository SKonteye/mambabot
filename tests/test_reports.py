import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy"))
import reports as r


class Reporting(unittest.TestCase):
    def test_transient_dedup_and_recovery(self):
        state = {}
        for bad, expected in [(1, []), (0, []), (1, []), (1, ["Alert • HDD"]), (1, []),
                              (0, []), (0, ["Recovered • HDD"]), (0, [])]:
            active, notices = r.changes(state, {"HDD"} if bad else set())
            self.assertEqual(notices, expected)
            state["alerted"] = list(active)

    def test_schedule_and_retry(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(r, "ROOT", Path(tmp)), \
             patch.object(r, "server", return_value=(set(), [])), \
             patch.object(r, "github", return_value=(set(), "GitHub")), patch.object(r, "send") as send:
            now = datetime(2026, 12, 25, 6, tzinfo=r.ZONE)
            r.tick(now)
            send.side_effect = TimeoutError
            with self.assertRaises(TimeoutError):
                r.tick(now + timedelta(hours=1))
            send.side_effect = None
            for hour in (7, 7, 12, 18, 18, 19):
                r.tick(now + timedelta(hours=hour))
            self.assertEqual(send.call_count, 4)
            self.assertIn("Weekly report", send.call_args.args[0])

    def test_github_cache(self):
        now = datetime.now(r.ZONE)
        state = {}
        with patch.object(r, "fetch", side_effect=[{"pushed_at":now.isoformat(),"open_issues_count":3}, [{}]]*4) as get:
            for _ in range(2):
                faults, rows = r.github(state, now)
                self.assertFalse(faults)
                self.assertIn("1 PRs, 2 issues", rows)
            self.assertEqual(get.call_count, 8)

    def test_changes_only_once(self):
        now = datetime(2026, 12, 23, 11, tzinfo=r.ZONE)
        def get(url):
            return [] if "/pulls?" in url else {"pushed_at":now.isoformat(),"open_issues_count":count}
        with tempfile.TemporaryDirectory() as tmp, patch.object(r, "ROOT", Path(tmp)), patch.object(
                r, "server", return_value=(set(), [])), patch.object(r, "send") as send, patch.object(
                r, "fetch", side_effect=get):
            for hour, count in enumerate([0, 1, 1]):
                r.tick(now + timedelta(hours=hour))
            self.assertEqual(send.call_count, 2)
            self.assertIn("GitHub changes", send.call_args.args[0])
