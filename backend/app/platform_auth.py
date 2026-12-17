"""WorkflowHub platform sign-in (SSO).

How it works on WorkflowHub (see docs: "Building an Application for WorkflowHub"):
  1. The platform's gate stands in front of the app and hands the page a platform token
     (window.__wfhSso / #sso_token).
  2. The frontend POSTs it to /api/auth/platform-session. We ask the platform's auth service
     who owns it (GET {WFH_AUTH_SERVICE_URL}/tokens/details). The browser never asserts an
     identity: only the auth service's answer counts.
  3. On success we keep the token in an HttpOnly cookie, so plain links (PDF downloads, chart
     images) are authenticated too, and every /api request is checked by the middleware below.

  4. Calls from other apps and AI agents (the shared `api:` in node.yaml) arrive with WorkflowHub's
     X-Wfh-User header: a JWT (HS256, WFH_APP_API_SECRET, audience WFH_APP_API_AUDIENCE, issuer
     "workflowhub") naming the person on whose behalf the call is made.

This is a single-user app (one portfolio, one watchlist), so access is limited to its owner: the first
platform user to sign in interactively becomes the owner (stored by email and platform user id), and only
that person is let in, in the browser or through an agent. An optional ALLOWED_EMAILS environment value
(comma-separated) replaces the owner rule with a fixed list.

AUTH_MODE=none (the default for a local `docker compose up`) switches all of this off. On the
platform AUTH_MODE=platform is set in the upload's docker-compose.yml; as a safety net, the
presence of WFH_AUTH_SERVICE_URL (injected by WorkflowHub) also turns it on.

Every failure path fails CLOSED: a bad token, a refused token or a bad signature is a 401, and an
auth service that cannot be reached is a 503. None of them ever yields a session.
"""
from __future__ import annotations

import logging
import os
import threading
import time

import httpx
import jwt
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.db.models import AppSetting
from app.db.session import session_scope

log = logging.getLogger("asi.sso")

# Set by WorkflowHub when the app starts. Never point this at another server: a platform token is only known to
# the auth service that issued it. The default is for local runs.
AUTH_URL = os.getenv("WFH_AUTH_SERVICE_URL", "http://localhost:5001/api").rstrip("/")
AUTH_MODE = (os.getenv("AUTH_MODE") or ("platform" if os.getenv("WFH_AUTH_SERVICE_URL") else "none")).lower()
ALLOWED_EMAILS = {e.strip().lower() for e in os.getenv("ALLOWED_EMAILS", "").split(",") if e.strip()}
# Set by WorkflowHub when the app starts: the key and audience of the signed X-Wfh-User header it adds to
# calls from other apps and AI agents (the app's shared `api:` in node.yaml).
API_SECRET = os.getenv("WFH_APP_API_SECRET", "")
API_AUDIENCE = os.getenv("WFH_APP_API_AUDIENCE", "")
COOKIE = "asi_session"
COOKIE_MAX_AGE = 12 * 3600
ACCESS_KEY = "access"  # app_settings row holding {"owner_email": ..., "owner_sub": ...}
PUBLIC_PREFIXES = ("/api/auth/",)

router = APIRouter(prefix="/auth", tags=["auth"])

_cache: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()


def enabled() -> bool:
    return AUTH_MODE == "platform"


# ----------------------------------------------------------------------------- identity

class AuthUnavailable(Exception):
    """The auth service could not be asked. Not the same as a refused token: signing in again will not help."""


UNAVAILABLE = "Auth service unavailable"


def verify_platform_token(token: str) -> dict | None:
    """Who owns this platform token, per the auth service (cached 60 s). None = not signed in."""
    now = time.monotonic()
    with _lock:
        hit = _cache.get(token)
        if hit and hit[0] > now:
            return hit[1]
    try:
        r = httpx.get(f"{AUTH_URL}/tokens/details", headers={"X-Auth-Token": token}, timeout=8)
    except httpx.HTTPError as e:
        log.warning("[SSO] Auth service unavailable at %s: %s", AUTH_URL, type(e).__name__)
        raise AuthUnavailable from e
    if r.status_code >= 500:
        log.warning("[SSO] Auth service unavailable at %s: status %s", AUTH_URL, r.status_code)
        raise AuthUnavailable
    if r.status_code != 200:
        # The body tells an expired token apart from one minted by another auth service.
        log.warning("[SSO] token rejected by auth service (%s): %s", r.status_code, (r.text or "")[:200])
        return None
    try:
        info = r.json() or {}
    except ValueError:
        return None
    email = (info.get("email") or "").strip().lower()
    if not (info.get("sub") or email):
        return None
    info = {"sub": str(info.get("sub") or ""), "email": email,
            "name": info.get("full_name") or info.get("name") or (email.split("@")[0] if email else "")}
    with _lock:
        if len(_cache) > 1000:
            _cache.clear()
        _cache[token] = (now + 60, info)
    return info


def is_allowed(email: str, sub: str = "", claim: bool = False) -> bool:
    """Single-user app: only the allowed emails, or the owner (claimed by the first interactive sign-in).

    The owner is matched by email or by platform user id (`sub`), because a call from an AI agent may carry
    only one of them."""
    email, sub = (email or "").strip().lower(), str(sub or "")
    if not (email or sub):
        return False
    if ALLOWED_EMAILS:
        return bool(email) and email in ALLOWED_EMAILS
    with session_scope() as db:
        row = db.get(AppSetting, ACCESS_KEY)
        val = (row.value or {}) if row else {}
        owner_email, owner_sub = val.get("owner_email"), val.get("owner_sub")
        if owner_email or owner_sub:
            ok = bool(email and email == owner_email) or bool(sub and sub == owner_sub)
            if ok and sub and not owner_sub:
                row.value = {**val, "owner_sub": sub}  # owners claimed before ids were stored
            return ok
        if not claim or not email:
            return False
        value = {"owner_email": email, "owner_sub": sub or None}
        if row is None:
            db.add(AppSetting(key=ACCESS_KEY, value=value))
        else:
            row.value = {**val, **value}
        log.info("[SSO] app owner set on first sign-in")
        return True


def verify_wfh_user(value: str) -> dict | None:
    """The person on whose behalf WorkflowHub forwards an app / AI-agent call: a JWT signed with
    WFH_APP_API_SECRET. None if the app API is not enabled or the header does not verify (fail closed)."""
    if not API_SECRET:
        log.warning("[SSO] X-Wfh-User refused: app API is not enabled (no WFH_APP_API_SECRET)")
        return None
    try:
        claims = jwt.decode(value, API_SECRET, algorithms=["HS256"], audience=API_AUDIENCE or None,
                            issuer="workflowhub", options={"require": ["sub", "iss"]})
    except jwt.PyJWTError as e:
        log.warning("[SSO] X-Wfh-User refused: %s", type(e).__name__)
        return None
    email = (claims.get("email") or "").strip().lower()
    return {"sub": str(claims["sub"]), "email": email,
            "name": claims.get("name") or claims.get("full_name") or (email.split("@")[0] if email else ""),
            "via": "workflowhub-api"}


def _token_from(request: Request) -> str | None:
    auth = request.headers.get("authorization") or ""
    scheme, _, tok = auth.partition(" ")
    if scheme.lower() == "bearer" and tok.strip():
        return tok.strip()
    return request.headers.get("x-auth-token") or request.cookies.get(COOKIE)


def _identify(wfh_user: str | None, token: str | None) -> tuple[dict | None, int]:
    if wfh_user:  # a call forwarded by WorkflowHub (another app or an AI agent): never fall back to other credentials
        info = verify_wfh_user(wfh_user)
    elif token:
        try:
            info = verify_platform_token(token)
        except AuthUnavailable:
            return None, 503
    else:
        info = None
    if info is None:
        return None, 401
    if not is_allowed(info["email"], info["sub"]):
        return info, 403
    return info, 200


def _caller(request: Request) -> tuple[dict | None, int]:
    return _identify(request.headers.get("x-wfh-user"), _token_from(request))


FORBIDDEN = "This app is private to its owner."
REFUSALS = {401: "Not signed in", 403: FORBIDDEN, 503: UNAVAILABLE}


async def auth_middleware(request: Request, call_next):
    """Every /api route except /api/auth/* needs a verified, allowed platform user: a session cookie,
    a platform token (Authorization: Bearer / X-Auth-Token) or WorkflowHub's signed X-Wfh-User header."""
    path = request.url.path
    if not enabled() or not path.startswith("/api/") or path.startswith(PUBLIC_PREFIXES) or request.method == "OPTIONS":
        return await call_next(request)
    info, status = await run_in_threadpool(_caller, request)
    if status != 200:
        return JSONResponse({"detail": REFUSALS[status]}, status_code=status)
    request.state.user = info
    return await call_next(request)


# ----------------------------------------------------------------------------- routes

class TokenIn(BaseModel):
    token: str


class LoginIn(BaseModel):
    email: str
    password: str


def _set_cookie(request: Request, response: Response, token: str) -> None:
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie(COOKIE, token, max_age=COOKIE_MAX_AGE, httponly=True, samesite="lax", secure=https, path="/")


@router.get("/platform-config")
def platform_config():
    """Public. {"sso_enabled": true} tells WorkflowHub to put its sign-in gate in front of the app."""
    return {"sso_enabled": enabled(), "auth_mode": AUTH_MODE}


def _session(token: str, request: Request, response: Response) -> dict:
    if not enabled():
        raise HTTPException(404, "Platform sign-in is not enabled")
    try:
        info = verify_platform_token(token)
    except AuthUnavailable:
        raise HTTPException(503, UNAVAILABLE)
    if not info:
        raise HTTPException(401, "Invalid or expired platform session")
    if not is_allowed(info["email"], info["sub"], claim=True):
        raise HTTPException(403, FORBIDDEN)
    _set_cookie(request, response, token)
    log.info("[SSO] session issued")
    return {"user": {"email": info["email"], "name": info["name"]}}


@router.post("/platform-session")
def platform_session(body: TokenIn, request: Request, response: Response):
    """Password-less sign-in: exchange the platform token the gate handed the page."""
    return _session(body.token, request, response)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response):
    """Fallback form (opened outside the gate): the user's PLATFORM email and password."""
    if not enabled():
        raise HTTPException(404, "Platform sign-in is not enabled")
    try:
        r = httpx.post(f"{AUTH_URL}/users/login", json={"email": body.email, "password": body.password}, timeout=10)
    except httpx.HTTPError as e:
        log.warning("[SSO] Auth service unavailable at %s: %s", AUTH_URL, type(e).__name__)
        raise HTTPException(503, UNAVAILABLE)
    try:
        data = r.json() or {}
    except ValueError:
        data = {}
    if r.status_code != 200 or not data.get("access_token"):
        raise HTTPException(401, str(data.get("detail") or "Wrong email or password"))
    return _session(data["access_token"], request, response)


@router.get("/me")
def me(request: Request):
    if not enabled():
        return {"user": None, "auth_mode": AUTH_MODE}
    info, status = _caller(request)
    if status != 200:
        raise HTTPException(status, REFUSALS[status])
    return {"user": {"email": info["email"], "name": info["name"]}, "auth_mode": AUTH_MODE}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}
