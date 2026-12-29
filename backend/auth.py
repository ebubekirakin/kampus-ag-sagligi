"""Yönetici kimlik doğrulama, oturum, CSRF ve kaba kuvvet koruması."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
import secrets
import time
from typing import Optional
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request

from backend.config import BASE_DIR, load_config

PBKDF2_ITERATIONS = 600_000
SESSION_COOKIE_NAME = "nn_oturum"
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60
LOGIN_FAILURE_DELAY_SECONDS = 0.3

# Kullanıcı bulunamadığında da aynı sürede özet hesaplamak için sabit sahte tuz ve özet
_DUMMY_SALT = b"netnabiz-dummy-salt-16"
_DUMMY_HASH = b"\x00" * 32


def resolve_admin_users_file(config: dict) -> Path:
    """Yapılandırmadaki yönetici dosyasının yolunu çözer."""
    raw = config.get("admin_users_file") or "data/admin_users.json"
    path = Path(str(raw))
    if not path.is_absolute():
        path = BASE_DIR / path
    return path


def _load_admin_users(config: dict) -> dict[str, dict]:
    """Yönetici kullanıcı kayıtlarını okur; dosya yoksa boş sözlük döner."""
    path = resolve_admin_users_file(config)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    users = data.get("users") if isinstance(data, dict) else None
    return users if isinstance(users, dict) else {}


def verify_admin_credentials(username: str, password: str, config: dict) -> bool:
    """PBKDF2-HMAC-SHA256 özetini sabit zamanlı karşılaştırır."""
    users = _load_admin_users(config)
    record = users.get(username)
    if not isinstance(record, dict):
        # Kullanıcı yokken de sahte özet hesaplayarak zaman farkını azalt
        computed = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), _DUMMY_SALT, PBKDF2_ITERATIONS
        )
        hmac.compare_digest(computed, _DUMMY_HASH)
        return False

    try:
        salt = bytes.fromhex(str(record["salt_hex"]))
        expected = bytes.fromhex(str(record["hash_hex"]))
        iterations = int(record["iterations"])
        if iterations < 1:
            return False
    except (KeyError, TypeError, ValueError):
        return False

    computed = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(computed, expected)


class SessionStore:
    """Bellek içi yönetici oturum deposu (oturum kimlikleri asla loglanmaz)."""

    def __init__(self) -> None:
        self._sessions: dict[str, dict] = {}

    def cleanup_expired(self, now: Optional[float] = None) -> None:
        current = time.time() if now is None else now
        expired = [sid for sid, item in self._sessions.items() if item["expires_at"] <= current]
        for sid in expired:
            self._sessions.pop(sid, None)

    def create_session(
        self, username: str, session_hours: float, now: Optional[float] = None
    ) -> tuple[str, str]:
        current = time.time() if now is None else now
        self.cleanup_expired(current)
        session_id = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        ttl_seconds = max(0.0, float(session_hours)) * 3600.0
        self._sessions[session_id] = {
            "username": username,
            "csrf_token": csrf_token,
            "expires_at": current + ttl_seconds,
        }
        return session_id, csrf_token

    def get_session(self, session_id: Optional[str], now: Optional[float] = None) -> Optional[dict]:
        current = time.time() if now is None else now
        self.cleanup_expired(current)
        if not session_id:
            return None
        record = self._sessions.get(session_id)
        if record is None or record["expires_at"] <= current:
            self._sessions.pop(session_id, None)
            return None
        return {"session_id": session_id, **record}

    def delete_session(self, session_id: Optional[str]) -> None:
        if session_id:
            self._sessions.pop(session_id, None)

    def clear(self) -> None:
        self._sessions.clear()


class LoginRateLimiter:
    """Kullanıcı adı + doğrudan istemci adresi başına kaba kuvvet koruması."""

    def __init__(
        self,
        max_attempts: int = MAX_FAILED_ATTEMPTS,
        lockout_seconds: int = LOCKOUT_SECONDS,
    ) -> None:
        self.max_attempts = max_attempts
        self.lockout_seconds = lockout_seconds
        self._records: dict[tuple[str, str], dict] = {}

    def check_locked(
        self, username: str, client_ip: str, now: Optional[float] = None
    ) -> tuple[bool, int]:
        current = time.time() if now is None else now
        key = (username, client_ip)
        entry = self._records.get(key)
        if not entry:
            return False, 0
        locked_until = entry.get("locked_until", 0.0)
        if locked_until > current:
            remaining = max(1, int(locked_until - current + 0.999))
            return True, remaining
        if locked_until and locked_until <= current:
            self._records.pop(key, None)
        return False, 0

    def record_failure(self, username: str, client_ip: str, now: Optional[float] = None) -> None:
        current = time.time() if now is None else now
        key = (username, client_ip)
        entry = self._records.setdefault(key, {"count": 0, "locked_until": 0.0})
        entry["count"] += 1
        if entry["count"] >= self.max_attempts:
            entry["locked_until"] = current + self.lockout_seconds

    def reset(self, username: str, client_ip: str) -> None:
        self._records.pop((username, client_ip), None)

    def clear(self) -> None:
        self._records.clear()


session_store = SessionStore()
login_rate_limiter = LoginRateLimiter()


def get_direct_client_ip(request: Request) -> str:
    """Doğrudan TCP bağlantı adresini döner; X-Forwarded-For dikkate alınmaz."""
    return request.client.host if request.client and request.client.host else "unknown"


def require_admin_session(request: Request) -> dict:
    """Geçerli yönetici oturum çerezini zorunlu kılar."""
    session_id = request.cookies.get(SESSION_COOKIE_NAME)
    session = session_store.get_session(session_id)
    if not session:
        raise HTTPException(status_code=401, detail="Yönetici oturumu gerekli.")
    return session


def require_admin_csrf(
    request: Request,
    session: dict = Depends(require_admin_session),
) -> dict:
    """Durum değiştiren yönetici isteklerinde CSRF belirteci ve Origin eşleşmesini doğrular."""
    origin = request.headers.get("origin")
    if origin:
        host = request.headers.get("host", "")
        origin_host = urlparse(origin).netloc
        if not host or origin_host.casefold() != host.casefold():
            raise HTTPException(status_code=403, detail="Origin başlığı Host ile eşleşmiyor.")

    supplied_csrf = request.headers.get("x-csrf-token") or ""
    expected_csrf = session.get("csrf_token") or ""
    if not supplied_csrf or not hmac.compare_digest(
        supplied_csrf.encode("utf-8"), expected_csrf.encode("utf-8")
    ):
        raise HTTPException(status_code=403, detail="Geçersiz veya eksik CSRF belirteci.")
    return session
