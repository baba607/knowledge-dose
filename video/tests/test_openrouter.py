#!/usr/bin/env python3
"""Offline tests for openrouter — daily cap + JSON parsing. No network,
no key: requests.post is mocked and the counter file lives in a temp dir.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import requests

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

import openrouter  # noqa: E402


class _FakeResp:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body if body is not None else {}
        self.text = json.dumps(self._body)[:200]

    def raise_for_status(self):
        if self.status_code >= 400:
            err = requests.HTTPError(f"{self.status_code} Error")
            err.response = self
            raise err

    def json(self):
        return self._body


def _ok_payload():
    return {"choices": [{"message": {"content":
        json.dumps({"hook": "h", "script": "s"})}}]}


class TestCounter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._patch = mock.patch.object(
            openrouter, "COUNTER_FILE",
            os.path.join(self.tmp.name, "usage.json"))
        self._patch.start()
        self.addCleanup(self._patch.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_fresh_counter_is_zero(self):
        self.assertEqual(openrouter.calls_today(), 0)

    def test_save_load_roundtrip(self):
        openrouter._save_counter(7)
        self.assertEqual(openrouter.calls_today(), 7)

    def test_other_day_resets(self):
        with open(openrouter.COUNTER_FILE, "w") as f:
            json.dump({"date": "2000-01-01", "count": 19}, f)
        self.assertEqual(openrouter.calls_today(), 0)

    def test_corrupt_file_is_zero(self):
        with open(openrouter.COUNTER_FILE, "w") as f:
            f.write("{not json")
        self.assertEqual(openrouter.calls_today(), 0)


class TestAvailable(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._patch = mock.patch.object(
            openrouter, "COUNTER_FILE",
            os.path.join(self.tmp.name, "usage.json"))
        self._patch.start()
        self.addCleanup(self._patch.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_no_key_not_available(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(openrouter.available())

    def test_key_and_headroom_available(self):
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "k"}):
            self.assertTrue(openrouter.available())

    def test_cap_reached_not_available(self):
        openrouter._save_counter(openrouter.MAX_CALLS_PER_DAY)
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "k"}):
            self.assertFalse(openrouter.available())


class TestChatJson(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._patch = mock.patch.object(
            openrouter, "COUNTER_FILE",
            os.path.join(self.tmp.name, "usage.json"))
        self._patch.start()
        self.addCleanup(self._patch.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_success_parses_openai_shape_and_counts_call(self):
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "k"}):
            with mock.patch("requests.post",
                            return_value=_FakeResp(200, _ok_payload())) as p:
                out = openrouter.chat_json("prompt")
        self.assertEqual(out, {"hook": "h", "script": "s"})
        self.assertEqual(openrouter.calls_today(), 1)
        body = p.call_args[1]["json"]
        self.assertEqual(body["model"], "openrouter/free")
        self.assertEqual(body["messages"][0]["content"], "prompt")

    def test_model_env_override(self):
        env = {"OPENROUTER_API_KEY": "k",
               "OPENROUTER_MODEL": "some/model:free"}
        with mock.patch.dict(os.environ, env):
            with mock.patch("requests.post",
                            return_value=_FakeResp(200, _ok_payload())) as p:
                openrouter.chat_json("prompt")
        self.assertEqual(p.call_args[1]["json"]["model"], "some/model:free")

    def test_fenced_json_stripped(self):
        payload = {"choices": [{"message": {"content":
            "```json\n" + json.dumps({"a": 1}) + "\n```"}}]}
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "k"}):
            with mock.patch("requests.post",
                            return_value=_FakeResp(200, payload)):
                self.assertEqual(openrouter.chat_json("p"), {"a": 1})

    def test_cap_reached_raises_without_network(self):
        openrouter._save_counter(openrouter.MAX_CALLS_PER_DAY)
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "k"}):
            with mock.patch("requests.post") as p:
                with self.assertRaises(RuntimeError):
                    openrouter.chat_json("prompt")
                p.assert_not_called()

    def test_no_key_raises_without_network(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch("requests.post") as p:
                with self.assertRaises(RuntimeError):
                    openrouter.chat_json("prompt")
                p.assert_not_called()

    def test_http_error_propagates_with_response(self):
        resp = _FakeResp(503, {"error": {"message": "overloaded"}})
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "k"}):
            with mock.patch("requests.post", return_value=resp):
                with self.assertRaises(requests.HTTPError):
                    openrouter.chat_json("prompt")
        # The attempt still counted (it was a real call).
        self.assertEqual(openrouter.calls_today(), 1)


if __name__ == "__main__":
    unittest.main()
