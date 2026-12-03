#!/usr/bin/env python3
"""Offline tests for healthchecks.py — network is mocked everywhere;
no real ping URL is ever used (dummy values only, never printed)."""
import io
import os
import sys
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

import healthchecks  # noqa: E402

DUMMY_URL = "https://hc-ping.example.invalid/00000000-0000-0000-0000-000000000000"


class FakeResp:
    """Minimal urlopen stand-in: context manager + status."""

    def __init__(self, status=200):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class TestPing(unittest.TestCase):
    def test_success_on_2xx(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=FakeResp(200)) as urlopen:
            self.assertTrue(healthchecks.ping(DUMMY_URL))
        self.assertEqual(urlopen.call_count, 1)
        called_url = urlopen.call_args[0][0].full_url
        self.assertEqual(called_url, DUMMY_URL)

    def test_suffix_appended(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=FakeResp(200)) as urlopen:
            self.assertTrue(healthchecks.ping(DUMMY_URL, "/start"))
        called_url = urlopen.call_args[0][0].full_url
        self.assertTrue(called_url.endswith("/start"))

    def test_retries_once_then_false_on_error(self):
        with mock.patch("urllib.request.urlopen",
                        side_effect=Exception("down")) as urlopen, \
                mock.patch("time.sleep") as sleep:
            self.assertFalse(healthchecks.ping(DUMMY_URL))
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once()

    def test_non_2xx_retries_then_false(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=FakeResp(500)) as urlopen, \
                mock.patch("time.sleep"):
            self.assertFalse(healthchecks.ping(DUMMY_URL))
        self.assertEqual(urlopen.call_count, 2)

    def test_empty_url_returns_false_without_request(self):
        with mock.patch("urllib.request.urlopen") as urlopen:
            self.assertFalse(healthchecks.ping(""))
        urlopen.assert_not_called()

    def test_never_raises(self):
        with mock.patch("urllib.request.urlopen",
                        side_effect=Exception("boom")), \
                mock.patch("time.sleep"):
            # Must return False, not raise — a dead monitor never
            # fails a video/research run.
            self.assertFalse(healthchecks.ping(DUMMY_URL))


class TestPingEnv(unittest.TestCase):
    def test_absent_var_skips_silently(self):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("HEALTHCHECKS_")}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch("urllib.request.urlopen") as urlopen, \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertFalse(
                healthchecks.ping_env("HEALTHCHECKS_RESEARCH_URL"))
        urlopen.assert_not_called()
        self.assertEqual(out.getvalue(), "")

    def test_url_never_printed(self):
        env = dict(os.environ)
        env["HEALTHCHECKS_RESEARCH_URL"] = DUMMY_URL
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch("urllib.request.urlopen",
                           return_value=FakeResp(200)), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertTrue(
                healthchecks.ping_env("HEALTHCHECKS_RESEARCH_URL"))
        # The var NAME may appear; the URL value must never appear.
        self.assertIn("HEALTHCHECKS_RESEARCH_URL", out.getvalue())
        self.assertNotIn(DUMMY_URL, out.getvalue())
        self.assertNotIn("00000000", out.getvalue())

    def test_cli_ok_and_fail_paths(self):
        env = dict(os.environ)
        env["HEALTHCHECKS_DAILY_URL"] = DUMMY_URL
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch("urllib.request.urlopen",
                           return_value=FakeResp(200)) as urlopen, \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(
                healthchecks.main(["HEALTHCHECKS_DAILY_URL"]), 0)
            self.assertEqual(
                healthchecks.main(["HEALTHCHECKS_DAILY_URL", "fail"]), 0)
        called = [c[0][0].full_url for c in urlopen.call_args_list]
        self.assertEqual(called, [DUMMY_URL, DUMMY_URL + "/fail"])

    def test_cli_absent_var_exits_0(self):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("HEALTHCHECKS_")}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(
                healthchecks.main(["HEALTHCHECKS_DAILY_URL"]), 0)

    def test_cli_bad_args(self):
        with mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(healthchecks.main([]), 2)
            self.assertEqual(
                healthchecks.main(["HEALTHCHECKS_DAILY_URL", "bogus"]), 2)


if __name__ == "__main__":
    unittest.main()
