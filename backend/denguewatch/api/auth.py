"""One admin role: hashed password (scrypt, Python standard library) and a signed session cookie.

The password hash and the session secret come from .env, never from Git.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time

from fastapi import HTTPException, Request

COOKIE = "dw_admin"
MAX_AGE = 8 * 3600


def _load_env() -> None:
    from ..config import project_root

    env = project_root() / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_env()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_b64, digest_b64 = stored.split("$")
        salt, digest = base64.b64decode(salt_b64), base64.b64decode(digest_b64)
    except ValueError:
        return False
    test = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return hmac.compare_digest(test, digest)


def _secret() -> bytes:
    s = os.environ.get("DENGUEWATCH_SESSION_SECRET", "")
    if not s or s.startswith("change-me"):
        # No secret configured: generate one per process (sessions end on restart). Safe default.
        s = os.environ.setdefault("_DW_EPHEMERAL_SECRET", secrets.token_hex(32))
    return s.encode()


def make_token(user: str) -> str:
    payload = f"{user}|{int(time.time())}"
    sig = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}|{sig}".encode()).decode()


def check_token(token: str | None) -> str | None:
    if not token:
        return None
    try:
        user, ts, sig = base64.urlsafe_b64decode(token.encode()).decode().split("|")
    except (ValueError, UnicodeDecodeError):
        return None
    expected = hmac.new(_secret(), f"{user}|{ts}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected) or time.time() - int(ts) > MAX_AGE:
        return None
    return user


def login(username: str, password: str) -> str | None:
    want_user = os.environ.get("DENGUEWATCH_ADMIN_USER", "admin")
    stored = os.environ.get("DENGUEWATCH_ADMIN_PASSWORD_HASH", "")
    if not stored or username != want_user or not verify_password(password, stored):
        return None
    return make_token(username)


def require_admin(request: Request) -> str:
    user = check_token(request.cookies.get(COOKIE))
    if user is None:
        raise HTTPException(status_code=401, detail="admin login required")
    return user
