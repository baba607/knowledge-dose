"""Offline tests for Knowledge Dose preflight's liveness classification.

Regression guard (from the sister channel's 2026-11-02 evening run):
read probes demanded permissions the posting tokens never carried
(pages_read_engagement, YouTube readonly scope) and preflight killed
a run whose credentials were fine. Permission errors must read as
ALIVE; only real token-death signals (OAuth 190 / invalid_grant) may
fail the run.

KD specifics tested here: the Meta token is the system-user token
(META_SYSTEM_USER_TOKEN); the Page token is fetched from it at
runtime, and the Instagram id is resolved from the Page's
instagram_business_account field — no IG id is stored anywhere.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import requests  # noqa: E402

import preflight  # noqa: E402

# NOTE: the Page id is a literal here, not preflight.PAGE_ID — when the
# whole suite runs in one process, test_pipeline installs a fake
# "preflight" module in sys.modules, so importing the real one from
# this file would silently get the stub.
PAGE_ID = "1403609802846808"  # must match preflight.PAGE_ID
ENV = {"META_SYSTEM_USER_TOKEN": "tok",
       "YOUTUBE_CLIENT_ID": "cid", "YOUTUBE_CLIENT_SECRET": "sec",
       "YOUTUBE_REFRESH_TOKEN": "rtok"}


class Resp:
    def __init__(self, status, payload=None, text=""):
        self.status_code = status
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


PERM_ERR = {"error": {"message": "Any of the pages_read_engagement, "
                                 "pages_manage_metadata permission(s) must "
                                 "be granted", "code": 10}}
DEAD_ERR = {"error": {"message": "Error validating access token: Session "
                                 "has expired on Sunday", "code": 190}}


def _meta_get(url, params=None, **k):
    """URL/params-aware fake for the Meta probes: Page token fetch and
    Page read both hit the Page id; the fields param tells them apart.
    A payload with the wrong Page id proves the id-mismatch guard."""
    fields = (params or {}).get("fields", "")
    if fields == "access_token":
        return Resp(200, {"id": PAGE_ID, "access_token": "page-tok"})
    if fields == "instagram_business_account":
        return Resp(200, {"instagram_business_account": {"id": "987654321"}})
    return Resp(200, {"id": PAGE_ID, "name": "Knowledge Dose"})


def run_with(get=None, post=None):
    old_env = dict(os.environ)
    os.environ.update(ENV)
    old_get, old_post = requests.get, requests.post
    if get is not None:
        requests.get = get
    if post is not None:
        requests.post = post
    try:
        return {n: (ok, d) for n, ok, d in preflight.check_all()}
    finally:
        requests.get, requests.post = old_get, old_post
        os.environ.clear()
        os.environ.update(old_env)


def test_meta_ok_when_reachable():
    res = run_with(get=_meta_get)
    assert res["facebook"][0] is True, res["facebook"]
    assert res["instagram"][0] is True, res["instagram"]
    assert "987654321" in res["instagram"][1]


def test_meta_permission_error_means_alive():
    res = run_with(get=lambda *a, **k: Resp(400, PERM_ERR, "perm"))
    assert res["facebook"][0] is True, res["facebook"]
    assert "alive" in res["facebook"][1]


def test_meta_permission_error_with_code_190_still_alive():
    # The exact 2026-11-03 05:00 production case: the permissions
    # message arrived attached to code 190 and was misread as DEAD.
    err = {"error": {"message": PERM_ERR["error"]["message"], "code": 190}}
    res = run_with(get=lambda *a, **k: Resp(400, err, "perm190"))
    assert res["facebook"][0] is True, res["facebook"]
    assert res["instagram"][0] is True, res["instagram"]


def test_meta_dead_token_fails():
    res = run_with(get=lambda *a, **k: Resp(400, DEAD_ERR, "dead"))
    assert res["facebook"][0] is False, res["facebook"]
    assert res["instagram"][0] is False, res["instagram"]


def test_meta_network_error_proceeds():
    def boom(*a, **k):
        raise requests.ConnectionError("no route")
    res = run_with(get=boom)
    assert res["facebook"][0] is True, res["facebook"]


def test_instagram_missing_link_fails():
    def no_link(url, params=None, **k):
        fields = (params or {}).get("fields", "")
        if fields == "access_token":
            return Resp(200, {"id": PAGE_ID, "access_token": "page-tok"})
        return Resp(200, {"instagram_business_account": None})
    res = run_with(get=no_link)
    assert res["instagram"][0] is False, res["instagram"]


def test_youtube_refresh_ok_without_channels_call():
    calls = []

    def fake_post(url, **k):
        calls.append(url)
        return Resp(200, {"access_token": "x"})

    def no_get(*a, **k):
        raise AssertionError("channels.list must not be called")

    res = run_with(get=no_get, post=fake_post)
    assert res["youtube"][0] is True, res["youtube"]
    assert calls == ["https://oauth2.googleapis.com/token"]


def test_youtube_dead_refresh_fails():
    res = run_with(post=lambda *a, **k: Resp(400, {}, "invalid_grant"))
    assert res["youtube"][0] is False, res["youtube"]


def test_threads_skipped_without_secrets():
    res = run_with(get=_meta_get)
    assert res["threads"][0] is True, res["threads"]
    assert "skipped" in res["threads"][1]


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("ok:", fn.__name__)
    print(f"{len(fns)} preflight tests passed")
