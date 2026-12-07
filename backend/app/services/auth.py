"""Caregiver sign-in: password hashing and signed tokens (standard library only).

A token is "<payload>.<signature>": the payload is JSON (caregiver id and expiry),
the signature is HMAC-SHA256 with AUTH_SECRET. Nothing is stored on the server.
"""
import base64
import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta

from app import clock
from app.config import settings

_SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str) -> str:
    """Return "scrypt$<salt>$<hash>". The password itself is never stored."""
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = _unb64(digest)
        actual = hashlib.scrypt(password.encode(), salt=_unb64(salt), **_SCRYPT)
    except (ValueError, TypeError):
        return False                    # for example the old "NO_LOGIN_IN_THIS_PHASE" placeholder
    return hmac.compare_digest(actual, expected)


def _sign(payload: str) -> str:
    if not settings.AUTH_SECRET:
        raise RuntimeError("AUTH_SECRET is not configured")
    return _b64(hmac.new(settings.AUTH_SECRET.encode(), payload.encode(), hashlib.sha256).digest())


def create_token(caregiver_id: int) -> tuple[str, datetime]:
    """Return (token, expires_at)."""
    expires_at = (clock.now() + timedelta(hours=settings.AUTH_TOKEN_HOURS)).replace(microsecond=0)
    payload = _b64(json.dumps({"caregiver_id": caregiver_id, "exp": expires_at.isoformat()}).encode())
    return f"{payload}.{_sign(payload)}", expires_at


def read_token(token: str) -> int | None:
    """Return the caregiver id of a valid, unexpired token, otherwise None."""
    try:
        payload, signature = token.split(".")
        if not hmac.compare_digest(signature, _sign(payload)):
            return None
        data = json.loads(_unb64(payload))
        if datetime.fromisoformat(data["exp"]) <= clock.now():
            return None
        return int(data["caregiver_id"])
    except (ValueError, KeyError, TypeError):
        return None
