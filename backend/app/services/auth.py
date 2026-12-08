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


def password_fingerprint(password_hash: str) -> str:
    """A short mark of the stored hash, put in tokens so a password change ends old tokens."""
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]


def create_token(caregiver_id: int, password_hash: str | None = None) -> tuple[str, datetime]:
    """Return (token, expires_at)."""
    # Real hours are added, so the lifetime is the same on the nights the clock changes
    expires = clock.to_instant(clock.now().replace(microsecond=0)) + timedelta(hours=settings.AUTH_TOKEN_HOURS)
    expires_at = clock.from_instant(expires)
    data = {"caregiver_id": caregiver_id, "exp": expires.isoformat()}
    if password_hash is not None:
        data["pw"] = password_fingerprint(password_hash)
    payload = _b64(json.dumps(data).encode())
    return f"{payload}.{_sign(payload)}", expires_at


def read_token_data(token: str) -> dict | None:
    """Return the payload of a valid, unexpired token, otherwise None."""
    try:
        payload, signature = token.split(".")
        if not hmac.compare_digest(signature, _sign(payload)):
            return None
        data = json.loads(_unb64(payload))
        # Compared as real moments, so the two clock changes a year do not shift the expiry
        if clock.to_instant(datetime.fromisoformat(data["exp"])) <= clock.to_instant(clock.now()):
            return None
        data["caregiver_id"] = int(data["caregiver_id"])
        return data
    except (ValueError, KeyError, TypeError):
        return None


def read_token(token: str) -> int | None:
    """Return the caregiver id of a valid, unexpired token, otherwise None."""
    data = read_token_data(token)
    return data["caregiver_id"] if data else None
