#!/usr/bin/env python3
"""Offline tests for gen_scripts — controlled retries on transient
AI failures (429/500/502/503/504). No network, no keys: requests.post
is mocked, and time.sleep is recorded, never actually slept.

Background: the 2026-12-01 research run lost BOTH drafts to a Gemini
503 ("model is overloaded") because each model was tried exactly once.
"""
import json
import os
import sys
import unittest
from unittest import mock

import requests

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

import gen_scripts  # noqa: E402


class _FakeResp:
    """Minimal stand-in for a requests Response."""

    def __init__(self, status=200, body=None, headers=None):
        self.status_code = status
        self._body = body if body is not None else {}
        self.headers = headers or {}
        self.text = json.dumps(self._body)[:200]

    def raise_for_status(self):
        if self.status_code >= 400:
            err = requests.HTTPError(f"{self.status_code} Error")
            err.response = self
            raise err

    def json(self):
        return self._body


def _gemini_ok_payload():
    return {"candidates": [{"content": {"parts": [{"text":
        json.dumps({"hook": "hook line here",
                    "script": "x" * 800,
                    "desc_extra": "d",
                    "stock_query": "honey jars"})}]}}]}


class TestRetryAfterParsing(unittest.TestCase):
    def _err(self, status, body=None, headers=None):
        resp = _FakeResp(status, body, headers)
        err = requests.HTTPError(f"{status} Error")
        err.response = resp
        return err

    def test_header_wins(self):
        e = self._err(503, headers={"Retry-After": "12"})
        self.assertEqual(gen_scripts._retry_after_seconds(e), 12.0)

    def test_retry_delay_in_details(self):
        body = {"error": {"code": 503, "status": "UNAVAILABLE",
                          "details": [{"retryDelay": "8.36s"}]}}
        e = self._err(503, body=body)
        self.assertAlmostEqual(gen_scripts._retry_after_seconds(e), 8.36)

    def test_retry_after_field(self):
        e = self._err(503, body={"error": {"retry_after": 5}})
        self.assertEqual(gen_scripts._retry_after_seconds(e), 5.0)

    def test_no_hint_returns_none(self):
        e = self._err(503, body={"error": {"message": "overloaded"}})
        self.assertIsNone(gen_scripts._retry_after_seconds(e))

    def test_no_response_returns_none(self):
        self.assertIsNone(gen_scripts._retry_after_seconds(RuntimeError("x")))


class TestGeminiRetries(unittest.TestCase):
    def setUp(self):
        self.sleeps = []
        self._sleep_patch = mock.patch.object(
            gen_scripts.time, "sleep", self.sleeps.append)
        self._sleep_patch.start()
        self.addCleanup(self._sleep_patch.stop)
        self._models_patch = mock.patch.object(
            gen_scripts, "GEMINI_MODELS", ["gemini-test-flash"])
        self._models_patch.start()
        self.addCleanup(self._models_patch.stop)

    def _post(self, calls):
        def fake_post(*a, **k):
            resp = calls.pop(0)
            if isinstance(resp, Exception):
                raise resp
            return resp
        return fake_post

    @staticmethod
    def _http_error(status, body=None):
        resp = _FakeResp(status, body)
        err = requests.HTTPError(f"{status} Error")
        err.response = resp
        return err

    def test_503_then_success_retries_same_model(self):
        calls = [self._http_error(503, {"error": {
                     "code": 503, "message": "model is overloaded",
                     "details": [{"retryDelay": "8.36s"}]}}),
                 _FakeResp(200, _gemini_ok_payload())]
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            with mock.patch("requests.post", self._post(calls)):
                out = gen_scripts._gemini_json("prompt")
        self.assertEqual(out["hook"], "hook line here")
        # One retry, waiting the API's own retryDelay (capped at 120s).
        self.assertEqual(self.sleeps, [8.36])

    def test_exponential_backoff_without_retry_after(self):
        calls = [self._http_error(503),
                 self._http_error(503),
                 _FakeResp(200, _gemini_ok_payload())]
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            with mock.patch("requests.post", self._post(calls)):
                out = gen_scripts._gemini_json("prompt")
        self.assertEqual(out["hook"], "hook line here")
        # 10s after the first failure, 20s after the second.
        self.assertEqual(self.sleeps, [10.0, 20.0])

    def test_non_retryable_400_fails_fast(self):
        calls = [self._http_error(400, {"error": {"message": "bad key"}}),
                 _FakeResp(200, _gemini_ok_payload())]
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            with mock.patch("requests.post", self._post(calls)):
                with self.assertRaises(requests.HTTPError):
                    gen_scripts._gemini_json("prompt")
        # No retry, no sleep, second (good) response never consumed.
        self.assertEqual(self.sleeps, [])
        self.assertEqual(len(calls), 1)

    def test_attempts_exhausted_raises_after_3_tries(self):
        calls = [self._http_error(503) for _ in range(5)]
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            with mock.patch("requests.post", self._post(calls)):
                with self.assertRaises(requests.HTTPError):
                    gen_scripts._gemini_json("prompt")
        self.assertEqual(len(calls), 5 - 3)  # exactly 3 attempts made
        self.assertEqual(self.sleeps, [10.0, 20.0])

    def test_deadline_stops_retries(self):
        calls = [self._http_error(503) for _ in range(5)]
        deadline = gen_scripts.time.monotonic() - 1.0  # already past
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            with mock.patch("requests.post", self._post(calls)):
                with self.assertRaises(requests.HTTPError):
                    gen_scripts._gemini_json("prompt", deadline=deadline)
        # Budget already spent: one attempt, no waiting at all.
        self.assertEqual(len(calls), 4)
        self.assertEqual(self.sleeps, [])

    def test_groq_uses_same_retry_loop(self):
        calls = [self._http_error(503),
                 _FakeResp(200, {"choices": [{"message": {"content":
                     json.dumps({"hook": "h", "script": "s"})}}]})]
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "g"}):
            with mock.patch.object(gen_scripts, "GROQ_MODELS",
                                  ["openai/gpt-oss-20b"]):
                with mock.patch("requests.post", self._post(calls)):
                    out = gen_scripts._groq_json("prompt")
        self.assertEqual(out["hook"], "h")
        self.assertEqual(self.sleeps, [10.0])


class TestOpenRouterChain(unittest.TestCase):
    def setUp(self):
        self.sleeps = []
        self._sleep_patch = mock.patch.object(
            gen_scripts.time, "sleep", self.sleeps.append)
        self._sleep_patch.start()
        self.addCleanup(self._sleep_patch.stop)

    def test_openrouter_tried_after_gemini_and_groq_fail(self):
        # Gemini 400 (fails fast), Groq 400 (fails fast), then
        # OpenRouter answers — the draft still gets made.
        def gemini_boom(prompt, deadline=None):
            raise RuntimeError("gemini down")

        def groq_boom(prompt, deadline=None):
            raise RuntimeError("groq down")

        with mock.patch.dict(os.environ,
                             {"GEMINI_API_KEY": "k", "GROQ_API_KEY": "g",
                              "OPENROUTER_API_KEY": "o"}):
            with mock.patch.object(gen_scripts, "_gemini_json",
                                  gemini_boom), \
                 mock.patch.object(gen_scripts, "_groq_json", groq_boom), \
                 mock.patch("openrouter.chat_json",
                            return_value={"hook": "h", "script": "s"}) as oc:
                out = gen_scripts._draft_json("prompt")
        self.assertEqual(out, {"hook": "h", "script": "s"})
        oc.assert_called_once()

    def test_gemini_success_never_calls_openrouter(self):
        def gemini_ok(prompt, deadline=None):
            return {"hook": "h", "script": "s"}

        with mock.patch.dict(os.environ,
                             {"GEMINI_API_KEY": "k",
                              "OPENROUTER_API_KEY": "o"}):
            with mock.patch.object(gen_scripts, "_gemini_json",
                                  gemini_ok), \
                 mock.patch("openrouter.chat_json") as oc:
                out = gen_scripts._draft_json("prompt")
        self.assertEqual(out["hook"], "h")
        oc.assert_not_called()

    def test_openrouter_only_key_works(self):
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "o"},
                             clear=True):
            with mock.patch("openrouter.chat_json",
                            return_value={"hook": "h", "script": "s"}):
                out = gen_scripts._draft_json("prompt")
        self.assertEqual(out["hook"], "h")

    def test_all_three_fail_lists_openrouter(self):
        def boom(prompt, deadline=None):
            raise RuntimeError("down")

        with mock.patch.dict(os.environ,
                             {"GEMINI_API_KEY": "k", "GROQ_API_KEY": "g",
                              "OPENROUTER_API_KEY": "o"}):
            with mock.patch.object(gen_scripts, "_gemini_json", boom), \
                 mock.patch.object(gen_scripts, "_groq_json", boom), \
                 mock.patch.object(gen_scripts, "_openrouter_json", boom):
                with self.assertRaises(RuntimeError) as cm:
                    gen_scripts._draft_json("prompt")
        self.assertIn("openrouter", str(cm.exception))

    def test_openrouter_503_retries_then_succeeds(self):
        resp503 = _FakeResp(503, {"error": {"message": "overloaded"}})
        err = requests.HTTPError("503 Error")
        err.response = resp503
        calls = [err, {"hook": "h", "script": "s"}]
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "o"}):
            with mock.patch("openrouter.chat_json",
                            side_effect=calls):
                out = gen_scripts._openrouter_json("prompt")
        self.assertEqual(out["hook"], "h")
        self.assertEqual(self.sleeps, [10.0])


class TestHookRedraft(unittest.TestCase):
    """Hook scoring wiring: low score -> ONE redraft, best kept.
    _draft_json is mocked; no network, no keys."""

    TOPIC = {"id": "t1", "title": "शहद कभी खराब नहीं होता",
             "slot": "morning", "image_query": "honey"}
    WEAK = {"hook": "आज हम एक कहानी सुनेंगे।",
            "script": "x" * 700, "desc_extra": "d",
            "stock_query": "honey"}
    STRONG = {"hook": ("क्या आप जानते हैं — 97% लोग शहद को गलत तरीके "
                       "से खाते हैं, और आज बताऊँगा सही तरीका?"),
              "script": "y" * 700, "desc_extra": "d",
              "stock_query": "honey"}

    def test_good_hook_no_redraft(self):
        with mock.patch.object(gen_scripts, "_draft_json") as d:
            raw, info, redrafted = \
                gen_scripts._score_hook_and_maybe_redraft(
                    self.TOPIC, "next", None, "", dict(self.STRONG))
            d.assert_not_called()
        self.assertFalse(redrafted)
        self.assertEqual(raw["hook"], self.STRONG["hook"])
        self.assertGreaterEqual(info["score"], 6)

    def test_weak_hook_redrafts_once_and_keeps_better(self):
        with mock.patch.object(gen_scripts, "_draft_json",
                               return_value=dict(self.STRONG)) as d:
            raw, info, redrafted = \
                gen_scripts._score_hook_and_maybe_redraft(
                    self.TOPIC, "next", None, "", dict(self.WEAK))
            d.assert_called_once()
        self.assertTrue(redrafted)
        self.assertEqual(raw["hook"], self.STRONG["hook"])
        self.assertGreaterEqual(info["score"], 6)

    def test_weak_redraft_keeps_first(self):
        with mock.patch.object(gen_scripts, "_draft_json",
                               return_value=dict(self.WEAK)) as d:
            raw, info, redrafted = \
                gen_scripts._score_hook_and_maybe_redraft(
                    self.TOPIC, "next", None, "", dict(self.WEAK))
            d.assert_called_once()
        self.assertFalse(redrafted)
        self.assertEqual(raw["hook"], self.WEAK["hook"])

    def test_redraft_failure_keeps_first(self):
        with mock.patch.object(gen_scripts, "_draft_json",
                               side_effect=Exception("503")) as d:
            raw, info, redrafted = \
                gen_scripts._score_hook_and_maybe_redraft(
                    self.TOPIC, "next", None, "", dict(self.WEAK))
            d.assert_called_once()
        self.assertFalse(redrafted)
        self.assertEqual(raw["hook"], self.WEAK["hook"])

    def test_redraft_bad_shape_keeps_first(self):
        bad = {"hook": "छोटा", "script": "short", "desc_extra": "d",
               "stock_query": "honey"}
        with mock.patch.object(gen_scripts, "_draft_json",
                               return_value=bad) as d:
            raw, info, redrafted = \
                gen_scripts._score_hook_and_maybe_redraft(
                    self.TOPIC, "next", None, "", dict(self.WEAK))
            d.assert_called_once()
        self.assertFalse(redrafted)
        self.assertEqual(raw["hook"], self.WEAK["hook"])


if __name__ == "__main__":
    unittest.main()
