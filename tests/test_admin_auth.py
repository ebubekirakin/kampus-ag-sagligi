"""Yönetici girişi, oturum, CSRF, kaba kuvvet koruması ve create_admin testleri."""

import json
from pathlib import Path
import re

from fastapi import HTTPException
import pytest
from starlette.requests import Request
from starlette.responses import Response

from backend import auth as auth_module
from backend.config import BASE_DIR, load_config
from backend.main import (
    add_security_headers,
    admin_login,
    admin_logout,
    admin_me,
    admin_ping,
)
from tools import create_admin


def _run_coro(coro):
    try:
        coro.send(None)
    except StopIteration as completed:
        return completed.value
    raise AssertionError("Korutin beklenmedik biçimde askıda kaldı.")


def _make_request(
    method: str,
    path: str,
    *,
    body: bytes = b"",
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
    client_host: str = "127.0.0.1",
) -> Request:
    raw_headers = [(b"host", b"testserver")]
    for k, v in (headers or {}).items():
        raw_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))
    if cookies:
        cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())
        raw_headers.append((b"cookie", cookie_str.encode("latin-1")))

    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "headers": raw_headers,
        "query_string": b"",
        "server": ("testserver", 80),
        "scheme": "http",
        "client": (client_host, 12345),
        "root_path": "",
    }
    return Request(scope, receive=receive)


def _with_security_headers(path: str) -> Response:
    async def next_response(_request):
        return Response("ok", status_code=200)

    return _run_coro(add_security_headers(_make_request("GET", path), next_response))


def _extract_cookie_value(set_cookie_header: str, name: str) -> str:
    match = re.search(rf"{re.escape(name)}=([^;]+)", set_cookie_header)
    assert match, f"{name} çerezi bulunamadı: {set_cookie_header}"
    return match.group(1)


def _setup_admin_env(
    tmp_path: Path,
    monkeypatch,
    *,
    secure_cookies: bool = False,
    session_hours: float = 8.0,
) -> Path:
    auth_module.session_store.clear()
    auth_module.login_rate_limiter.clear()
    monkeypatch.setattr(create_admin, "PBKDF2_ITERATIONS", 1000)
    monkeypatch.setattr(auth_module, "PBKDF2_ITERATIONS", 1000)
    monkeypatch.setattr(auth_module, "LOGIN_FAILURE_DELAY_SECONDS", 0.0)

    admin_file = tmp_path / "admin_users.json"
    create_admin.save_admin_user(admin_file, "yonetici1", "Gecici-Test-Sifre-1234!")

    raw = (BASE_DIR / "config.example.toml").read_text(encoding="utf-8")
    raw = raw.replace('database_path = "data/netnabiz.db"', f'database_path = "{(tmp_path / "db.sqlite").as_posix()}"')
    raw = raw.replace('admin_users_file = "data/admin_users.json"', f'admin_users_file = "{admin_file.as_posix()}"')
    raw = raw.replace("secure_cookies = false", f"secure_cookies = {'true' if secure_cookies else 'false'}")
    raw = raw.replace("session_hours = 8", f"session_hours = {session_hours}")
    config_path = tmp_path / "config.toml"
    config_path.write_text(raw, encoding="utf-8")
    monkeypatch.setenv("NETNABIZ_CONFIG", str(config_path))
    load_config.cache_clear()
    return admin_file


def test_production_pbkdf2_iterations_at_least_600000():
    assert create_admin.PBKDF2_ITERATIONS >= 600_000
    assert auth_module.PBKDF2_ITERATIONS >= 600_000


def test_unauthenticated_admin_endpoints_return_401_and_no_store(tmp_path, monkeypatch):
    _setup_admin_env(tmp_path, monkeypatch)

    with pytest.raises(HTTPException) as me_err:
        auth_module.require_admin_session(_make_request("GET", "/api/admin/me"))
    assert me_err.value.status_code == 401

    with pytest.raises(HTTPException) as ping_err:
        auth_module.require_admin_session(_make_request("GET", "/api/admin/ping"))
    assert ping_err.value.status_code == 401

    assert "no-store" in _with_security_headers("/api/admin/me").headers.get("cache-control", "")
    assert "no-store" in _with_security_headers("/api/admin/ping").headers.get("cache-control", "")
    assert "no-store" in _with_security_headers("/api/admin/login").headers.get("cache-control", "")


def test_wrong_password_generic_message_same_for_missing_user(tmp_path, monkeypatch):
    _setup_admin_env(tmp_path, monkeypatch)

    req_existing = _make_request(
        "POST",
        "/api/admin/login",
        body=json.dumps({"username": "yonetici1", "password": "yanlis-sifre-uzun"}).encode("utf-8"),
    )
    req_missing = _make_request(
        "POST",
        "/api/admin/login",
        body=json.dumps({"username": "olmayan_kullanici", "password": "yanlis-sifre-uzun"}).encode("utf-8"),
    )

    with pytest.raises(HTTPException) as err_existing:
        _run_coro(admin_login(req_existing))
    with pytest.raises(HTTPException) as err_missing:
        _run_coro(admin_login(req_missing))

    assert err_existing.value.status_code == 401
    assert err_missing.value.status_code == 401
    assert err_existing.value.detail == err_missing.value.detail == "Kullanıcı adı veya şifre hatalı."


@pytest.mark.parametrize("secure_flag", [False, True])
def test_login_cookie_flags_and_csrf_token(tmp_path, monkeypatch, secure_flag):
    _setup_admin_env(tmp_path, monkeypatch, secure_cookies=secure_flag)

    req = _make_request(
        "POST",
        "/api/admin/login",
        body=json.dumps({"username": "yonetici1", "password": "Gecici-Test-Sifre-1234!"}).encode("utf-8"),
    )
    resp = _run_coro(admin_login(req))
    assert resp.status_code == 200

    body = json.loads(resp.body.decode("utf-8"))
    assert body["username"] == "yonetici1"
    assert len(body["csrf_token"]) >= 20

    set_cookie = resp.headers.get("set-cookie", "")
    low = set_cookie.casefold()
    assert "nn_oturum=" in set_cookie
    assert "httponly" in low
    assert "samesite=strict" in low
    assert "path=/" in low
    assert ("secure" in low) is secure_flag

    cookie_val = _extract_cookie_value(set_cookie, auth_module.SESSION_COOKIE_NAME)
    session = auth_module.require_admin_session(
        _make_request("GET", "/api/admin/me", cookies={auth_module.SESSION_COOKIE_NAME: cookie_val})
    )
    me_body = admin_me(session)
    ping_body = admin_ping(session)
    assert me_body["username"] == "yonetici1"
    assert me_body["csrf_token"] == body["csrf_token"]
    assert ping_body["status"] == "ok"


def test_bruteforce_lockout_does_not_affect_other_user(tmp_path, monkeypatch):
    admin_file = _setup_admin_env(tmp_path, monkeypatch)
    create_admin.save_admin_user(admin_file, "yonetici2", "Ikinci-Test-Sifre-5678!")

    for _ in range(5):
        req = _make_request(
            "POST",
            "/api/admin/login",
            body=json.dumps({"username": "yonetici1", "password": "yanlis-sifre-uzun"}).encode("utf-8"),
        )
        with pytest.raises(HTTPException) as fail:
            _run_coro(admin_login(req))
        assert fail.value.status_code == 401

    locked_req = _make_request(
        "POST",
        "/api/admin/login",
        body=json.dumps({"username": "yonetici1", "password": "Gecici-Test-Sifre-1234!"}).encode("utf-8"),
    )
    locked_resp = _run_coro(admin_login(locked_req))
    assert locked_resp.status_code == 429
    assert int(locked_resp.headers.get("retry-after", "0")) > 0

    other_req = _make_request(
        "POST",
        "/api/admin/login",
        body=json.dumps({"username": "yonetici2", "password": "Ikinci-Test-Sifre-5678!"}).encode("utf-8"),
    )
    other_resp = _run_coro(admin_login(other_req))
    assert other_resp.status_code == 200


def test_csrf_and_origin_enforcement_and_logout_invalidation(tmp_path, monkeypatch):
    _setup_admin_env(tmp_path, monkeypatch)

    login_req = _make_request(
        "POST",
        "/api/admin/login",
        body=json.dumps({"username": "yonetici1", "password": "Gecici-Test-Sifre-1234!"}).encode("utf-8"),
    )
    login_resp = _run_coro(admin_login(login_req))
    csrf = json.loads(login_resp.body.decode("utf-8"))["csrf_token"]
    cookie_val = _extract_cookie_value(login_resp.headers["set-cookie"], auth_module.SESSION_COOKIE_NAME)

    session = auth_module.require_admin_session(
        _make_request("POST", "/api/admin/logout", cookies={auth_module.SESSION_COOKIE_NAME: cookie_val})
    )

    with pytest.raises(HTTPException) as no_csrf_err:
        auth_module.require_admin_csrf(_make_request("POST", "/api/admin/logout"), session)
    assert no_csrf_err.value.status_code == 403

    with pytest.raises(HTTPException) as bad_origin_err:
        auth_module.require_admin_csrf(
            _make_request(
                "POST",
                "/api/admin/logout",
                headers={"X-CSRF-Token": csrf, "Origin": "https://attacker.example"},
            ),
            session,
        )
    assert bad_origin_err.value.status_code == 403

    ok_session = auth_module.require_admin_csrf(
        _make_request(
            "POST",
            "/api/admin/logout",
            headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"},
        ),
        session,
    )
    logout_resp = admin_logout(ok_session)
    assert logout_resp.status_code == 200

    with pytest.raises(HTTPException) as after_logout:
        auth_module.require_admin_session(
            _make_request("GET", "/api/admin/me", cookies={auth_module.SESSION_COOKIE_NAME: cookie_val})
        )
    assert after_logout.value.status_code == 401


def test_expired_session_returns_401(tmp_path, monkeypatch):
    _setup_admin_env(tmp_path, monkeypatch, session_hours=0.0)

    login_req = _make_request(
        "POST",
        "/api/admin/login",
        body=json.dumps({"username": "yonetici1", "password": "Gecici-Test-Sifre-1234!"}).encode("utf-8"),
    )
    login_resp = _run_coro(admin_login(login_req))
    cookie_val = _extract_cookie_value(login_resp.headers["set-cookie"], auth_module.SESSION_COOKIE_NAME)

    with pytest.raises(HTTPException) as expired_err:
        auth_module.require_admin_session(
            _make_request("GET", "/api/admin/me", cookies={auth_module.SESSION_COOKIE_NAME: cookie_val})
        )
    assert expired_err.value.status_code == 401


def test_login_input_limits_and_body_size_limit(tmp_path, monkeypatch):
    _setup_admin_env(tmp_path, monkeypatch)

    long_user_req = _make_request(
        "POST",
        "/api/admin/login",
        body=json.dumps({"username": "a" * 65, "password": "Gecici-Test-Sifre-1234!"}).encode("utf-8"),
    )
    long_pass_req = _make_request(
        "POST",
        "/api/admin/login",
        body=json.dumps({"username": "yonetici1", "password": "x" * 257}).encode("utf-8"),
    )
    big_body_req = _make_request(
        "POST",
        "/api/admin/login",
        body=json.dumps({"username": "yonetici1", "password": "y" * 2500}).encode("utf-8"),
    )

    with pytest.raises(HTTPException) as e1:
        _run_coro(admin_login(long_user_req))
    with pytest.raises(HTTPException) as e2:
        _run_coro(admin_login(long_pass_req))
    with pytest.raises(HTTPException) as e3:
        _run_coro(admin_login(big_body_req))

    assert e1.value.status_code == 422
    assert e2.value.status_code == 422
    assert e3.value.status_code == 413


def test_create_admin_validation_no_plaintext_and_overwrite_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(create_admin, "PBKDF2_ITERATIONS", 1000)
    admin_file = tmp_path / "admins.json"

    with pytest.raises(ValueError):
        create_admin.save_admin_user(admin_file, "admin1", "kisa")
    with pytest.raises(ValueError):
        create_admin.save_admin_user(admin_file, "admin12345", "admin12345")

    secret_pw = "Cok-Gizli-Test-Parolasi-99!"
    assert create_admin.save_admin_user(admin_file, "admin1", secret_pw) is True
    raw = admin_file.read_text(encoding="utf-8")
    assert secret_pw not in raw
    record = json.loads(raw)["users"]["admin1"]
    assert record["iterations"] == 1000
    assert len(bytes.fromhex(record["salt_hex"])) == 16

    assert create_admin.save_admin_user(admin_file, "admin1", "Baska-Parola-12345!", confirm_overwrite=lambda _u: "hayır") is False
    assert create_admin.save_admin_user(admin_file, "admin1", "Baska-Parola-12345!", confirm_overwrite=lambda _u: "evet") is True


def test_admin_web_page_has_no_inline_script_or_local_storage():
    html_text = (BASE_DIR / "web" / "yonetim" / "index.html").read_text(encoding="utf-8")
    js_text = (BASE_DIR / "web" / "assets" / "yonetim.js").read_text(encoding="utf-8")

    inline_scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", html_text, flags=re.IGNORECASE)
    assert not inline_scripts
    assert "<style" not in html_text.lower()
    assert "style=" not in html_text.lower()
    assert "localStorage" not in js_text
    assert "innerHTML" not in js_text


def test_preflight_reports_admin_count_as_info_only(tmp_path, monkeypatch, capsys):
    from tools import preflight

    real_cfg = tmp_path / "config.real.toml"
    client_cfg = tmp_path / "client" / "client_config.toml"
    client_cfg.parent.mkdir(parents=True)
    admin_file = tmp_path / "admin_users.json"
    monkeypatch.setattr(create_admin, "PBKDF2_ITERATIONS", 1000)
    create_admin.save_admin_user(admin_file, "gizli_yonetici_adi", "Test-Admin-Parola-999!")

    real_cfg.write_text(
        'database_path = "data/real.db"\n'
        'verification_mode = "ssid"\n'
        'campus_ssids = ["KampusAg"]\n'
        'hash_salt = "ozel-tuz-degeri-123456"\n'
        'api_key = "ozel-api-anahtari-123456"\n'
        'dev_mode = false\n'
        'admin_users_file = "admin_users.json"\n'
        'zones = ["Bina 1. kat Salon"]\n',
        encoding="utf-8",
    )
    client_cfg.write_text(
        'api_key = "ozel-api-anahtari-123456"\n'
        'campus_ssids = ["KampusAg"]\n'
        'server_url = "http://127.0.0.1:8000"\n',
        encoding="utf-8",
    )

    code = preflight.run_preflight(root=tmp_path, check_git=False)
    out = capsys.readouterr().out
    assert code == 0
    assert "(j)" in out
    assert "tanımlı yönetici sayısı: 1" in out
    assert "gizli_yonetici_adi" not in out
