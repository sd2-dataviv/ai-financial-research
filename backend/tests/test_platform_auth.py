"""WorkflowHub platform sign-in: fail-closed verification, the /api gate and the owner lock."""
import time
from contextlib import contextmanager

import httpx
import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import platform_auth as pa

INFO = {"sub": "42", "email": "owner@example.com", "name": "Owner"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(pa, "AUTH_MODE", "platform")
    pa._cache.clear()
    app = FastAPI()
    app.middleware("http")(pa.auth_middleware)
    app.include_router(pa.router, prefix="/api")

    @app.get("/api/ping")
    def ping():
        return {"ok": True}

    @app.get("/")
    def home():
        return {"page": True}

    return TestClient(app)


class _Resp:
    def __init__(self, status, body=None, text=""):
        self.status_code, self._body, self.text = status, body, text

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


def test_verify_fails_closed(monkeypatch):
    pa._cache.clear()

    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(pa.httpx, "get", boom)
    with pytest.raises(pa.AuthUnavailable):
        pa.verify_platform_token("t1")
    monkeypatch.setattr(pa.httpx, "get", lambda *a, **k: _Resp(502, None, "bad gateway"))
    with pytest.raises(pa.AuthUnavailable):
        pa.verify_platform_token("t1")
    monkeypatch.setattr(pa.httpx, "get", lambda *a, **k: _Resp(401, {"detail": "expired"}, "expired"))
    assert pa.verify_platform_token("t2") is None
    monkeypatch.setattr(pa.httpx, "get", lambda *a, **k: _Resp(200, None, "not json"))
    assert pa.verify_platform_token("t3") is None
    monkeypatch.setattr(pa.httpx, "get", lambda *a, **k: _Resp(200, {"full_name": "No id"}))
    assert pa.verify_platform_token("t4") is None


def test_auth_service_down_is_503_and_never_a_session(client, monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(pa.httpx, "get", boom)
    monkeypatch.setattr(pa.httpx, "post", boom)
    assert client.get("/api/ping", headers={"Authorization": "Bearer t"}).status_code == 503
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer t"}).status_code == 503
    r = client.post("/api/auth/platform-session", json={"token": "t"})
    assert r.status_code == 503 and "set-cookie" not in r.headers
    assert client.post("/api/auth/login", json={"email": "a@b.c", "password": "x"}).status_code == 503
    assert client.get("/api/ping").status_code == 401  # nobody signed in at all


def test_verify_success_is_cached(monkeypatch):
    pa._cache.clear()
    calls = []

    def ok(url, headers, timeout):
        calls.append(headers["X-Auth-Token"])
        return _Resp(200, {"sub": 42, "email": " Owner@Example.com ", "full_name": "Owner"})

    monkeypatch.setattr(pa.httpx, "get", ok)
    assert pa.verify_platform_token("good") == INFO
    assert pa.verify_platform_token("good") == INFO
    assert calls == ["good"]


def test_gate_blocks_api_without_session(client, monkeypatch):
    monkeypatch.setattr(pa, "verify_platform_token", lambda t: None)
    assert client.get("/api/ping").status_code == 401
    assert client.get("/api/ping", headers={"Authorization": "Bearer forged"}).status_code == 401
    assert client.get("/api/auth/platform-config").json()["sso_enabled"] is True
    assert client.get("/").status_code == 200  # only /api is gated


def test_gate_allows_owner_and_rejects_others(client, monkeypatch):
    monkeypatch.setattr(pa, "verify_platform_token", lambda t: INFO if t == "owner" else {**INFO, "email": "x@y.z"})
    monkeypatch.setattr(pa, "is_allowed", lambda email, sub='', claim=False: email == INFO["email"])
    assert client.get("/api/ping", headers={"Authorization": "Bearer owner"}).json() == {"ok": True}
    assert client.get("/api/ping", headers={"X-Auth-Token": "owner"}).status_code == 200
    # A verified platform user who is not the owner: 403 (identity fine, access refused), not 401.
    assert client.get("/api/ping", headers={"Authorization": "Bearer other"}).status_code == 403


def test_platform_session_sets_httponly_cookie(client, monkeypatch):
    monkeypatch.setattr(pa, "verify_platform_token", lambda t: INFO if t == "owner" else None)
    monkeypatch.setattr(pa, "is_allowed", lambda email, sub='', claim=False: True)
    assert client.post("/api/auth/platform-session", json={"token": "garbage"}).status_code == 401
    r = client.post("/api/auth/platform-session", json={"token": "owner"})
    assert r.status_code == 200 and r.json()["user"]["email"] == INFO["email"]
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{pa.COOKIE}=owner") and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
    assert client.get("/api/ping").status_code == 200  # the cookie now authenticates plain requests


def test_non_owner_gets_403(client, monkeypatch):
    monkeypatch.setattr(pa, "verify_platform_token", lambda t: INFO)
    monkeypatch.setattr(pa, "is_allowed", lambda email, sub='', claim=False: False)
    r = client.post("/api/auth/platform-session", json={"token": "someone"})
    assert r.status_code == 403 and "private" in r.json()["detail"]
    assert client.get("/api/ping", headers={"X-Auth-Token": "someone"}).status_code == 403


SECRET, AUD = "s3cret-for-tests-only-32-bytes-long", "app:ai-financial-research"


def _wfh(sub="42", email="owner@example.com", key=SECRET, aud=AUD, iss="workflowhub", exp_in=300):
    claims = {"sub": sub, "email": email, "name": "Owner", "aud": aud, "iss": iss, "exp": int(time.time()) + exp_in}
    return jwt.encode(claims, key, algorithm="HS256")


@pytest.fixture
def wfh(client, monkeypatch):
    monkeypatch.setattr(pa, "API_SECRET", SECRET)
    monkeypatch.setattr(pa, "API_AUDIENCE", AUD)
    monkeypatch.setattr(pa, "is_allowed", lambda email, sub="", claim=False: sub == "42" and not claim)
    return client


def test_x_wfh_user_owner_is_let_in(wfh):
    r = wfh.get("/api/ping", headers={"X-Wfh-User": _wfh()})
    assert r.status_code == 200 and r.json() == {"ok": True}
    me = wfh.get("/api/auth/me", headers={"X-Wfh-User": _wfh()}).json()
    assert me["user"]["email"] == "owner@example.com"


def test_x_wfh_user_other_person_gets_403(wfh):
    r = wfh.get("/api/ping", headers={"X-Wfh-User": _wfh(sub="7", email="someone@example.com")})
    assert r.status_code == 403 and "private" in r.json()["detail"]


@pytest.mark.parametrize("bad", [
    dict(key="wrong-secret-wrong-secret-wrong-secret"),
    dict(aud="app:some-other-app"),
    dict(iss="evil"),
    dict(exp_in=-60),
])
def test_x_wfh_user_bad_signature_or_claims_401(wfh, bad):
    assert wfh.get("/api/ping", headers={"X-Wfh-User": _wfh(**bad)}).status_code == 401


def test_x_wfh_user_garbage_and_unsigned_401(wfh):
    assert wfh.get("/api/ping", headers={"X-Wfh-User": "not-a-jwt"}).status_code == 401
    unsigned = jwt.encode({"sub": "42", "aud": AUD, "iss": "workflowhub"}, key="", algorithm="none")
    assert wfh.get("/api/ping", headers={"X-Wfh-User": unsigned}).status_code == 401


def test_x_wfh_user_refused_when_app_api_not_enabled(client, monkeypatch):
    monkeypatch.setattr(pa, "API_SECRET", "")
    monkeypatch.setattr(pa, "is_allowed", lambda email, sub="", claim=False: True)
    assert client.get("/api/ping", headers={"X-Wfh-User": _wfh()}).status_code == 401


def test_bad_x_wfh_user_never_falls_back_to_other_credentials(wfh, monkeypatch):
    monkeypatch.setattr(pa, "verify_platform_token", lambda t: INFO)
    r = wfh.get("/api/ping", headers={"X-Wfh-User": _wfh(key="wrong-secret-wrong-secret-wrong-secret"),
                                      "Authorization": "Bearer owner"})
    assert r.status_code == 401


class _FakeDB:
    def __init__(self):
        self.rows = {}

    def get(self, model, key):
        return self.rows.get(key)

    def add(self, obj):
        self.rows[obj.key] = obj


@pytest.fixture
def fake_db(monkeypatch):
    db = _FakeDB()

    @contextmanager
    def scope():
        yield db

    monkeypatch.setattr(pa, "session_scope", scope)
    monkeypatch.setattr(pa, "ALLOWED_EMAILS", set())
    return db


def test_owner_claimed_on_first_interactive_sign_in_only(fake_db):
    assert not pa.is_allowed("owner@example.com", "42")  # an agent call cannot claim the app
    assert pa.is_allowed("Owner@Example.com", "42", claim=True)  # first interactive sign-in claims it
    assert fake_db.rows[pa.ACCESS_KEY].value == {"owner_email": "owner@example.com", "owner_sub": "42"}
    assert pa.is_allowed("owner@example.com")  # by email
    assert pa.is_allowed("", "42")  # by platform user id alone (agent claims without email)
    assert not pa.is_allowed("intruder@example.com", "7", claim=True)  # a later sign-in never re-claims
    assert not pa.is_allowed("", "")


def test_allowed_emails_list(monkeypatch):
    monkeypatch.setattr(pa, "ALLOWED_EMAILS", {"owner@example.com"})
    assert pa.is_allowed("owner@example.com", claim=True)
    assert not pa.is_allowed("intruder@example.com", claim=True)
    assert not pa.is_allowed("", "42", claim=True)  # a fixed list is matched by email only


def test_disabled_mode_is_open(client, monkeypatch):
    monkeypatch.setattr(pa, "AUTH_MODE", "none")
    assert client.get("/api/ping").status_code == 200
    assert client.get("/api/auth/platform-config").json()["sso_enabled"] is False
    assert client.post("/api/auth/platform-session", json={"token": "x"}).status_code == 404
