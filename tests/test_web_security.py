"""F1a ayarları ve web güvenliği testleri; veritabanı yazımları geçicidir."""

from pathlib import Path
import subprocess
import tomllib

import pytest
from starlette.requests import Request
from starlette.responses import Response

from backend.config import BASE_DIR, load_config
from backend.main import (
    SECURITY_CSP,
    add_security_headers,
    admin_page,
    health_check,
    list_zones,
    local_docs_page,
    local_openapi,
    local_redoc_page,
    student_page,
    validate_public_data,
)


def _set_config(tmp_path: Path, monkeypatch, *, enable_docs=False, public_data="simulated"):
    raw = (BASE_DIR / "config.example.toml").read_text(encoding="utf-8")
    raw = raw.replace('database_path = "data/netnabiz.db"', f'database_path = "{(tmp_path / "web.db").as_posix()}"')
    raw = raw.replace('public_data = "simulated"', f'public_data = "{public_data}"')
    raw = raw.replace("enable_docs = false", f"enable_docs = {'true' if enable_docs else 'false'}")
    config_path = tmp_path / "config.toml"
    config_path.write_text(raw, encoding="utf-8")
    monkeypatch.setenv("NETNABIZ_CONFIG", str(config_path))
    load_config.cache_clear()
    return raw


def _request(path: str) -> Request:
    return Request({"type": "http", "method": "GET", "path": path, "headers": [], "query_string": b"", "server": ("test", 80), "scheme": "http", "client": ("127.0.0.1", 1), "root_path": ""})


def _with_headers(path: str, *, enable_docs=False) -> Response:
    async def next_response(_request):
        return Response("ok", status_code=200)
    pending = add_security_headers(_request(path), next_response)
    try:
        pending.send(None)
    except StopIteration as completed:
        return completed.value
    raise AssertionError("Başlık middleware'i beklenmedik biçimde askıda kaldı.")


def test_config_keys_are_root_level_and_values_are_valid(tmp_path, monkeypatch):
    expected = {"public_data": "simulated", "enable_docs": False, "session_hours": 8,
                "secure_cookies": False, "admin_users_file": "data/admin_users.json"}
    for filename in ("config.example.toml", "config.real.example.toml"):
        raw = (BASE_DIR / filename).read_text(encoding="utf-8")
        config = tomllib.loads(raw)
        first_table = next(i for i, line in enumerate(raw.splitlines()) if line.strip().startswith("["))
        root = tomllib.loads("\n".join(raw.splitlines()[:first_table]))
        assert all(root[key] == config[key] == value for key, value in expected.items())
    _set_config(tmp_path, monkeypatch)
    assert validate_public_data(load_config()) == "simulated"
    _set_config(tmp_path, monkeypatch, public_data="real")
    assert validate_public_data(load_config()) == "real"
    _set_config(tmp_path, monkeypatch, public_data="bad")
    with pytest.raises(RuntimeError, match="public_data geçersiz"):
        validate_public_data(load_config())
    monkeypatch.delenv("NETNABIZ_CONFIG", raising=False)
    load_config.cache_clear()


def test_headers_are_added_for_all_paths_and_admin_is_not_cached(tmp_path, monkeypatch):
    _set_config(tmp_path, monkeypatch)
    for path in ("/", "/health", "/zones", "/measurements", "/missing", "/assets/app.css"):
        response = _with_headers(path)
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["Referrer-Policy"] == "no-referrer"
        assert response.headers["Content-Security-Policy"] == SECURITY_CSP
    for path in ("/yonetim", "/yonetim/", "/api/admin", "/api/admin/users"):
        assert _with_headers(path).headers["Cache-Control"] == "no-store"
    monkeypatch.delenv("NETNABIZ_CONFIG", raising=False)
    load_config.cache_clear()


def test_docs_are_disabled_by_default_and_csp_exempt_only_when_enabled(tmp_path, monkeypatch):
    _set_config(tmp_path, monkeypatch, enable_docs=False)
    for handler in (local_docs_page, local_redoc_page, local_openapi):
        with pytest.raises(Exception) as error:
            handler()
        assert getattr(error.value, "status_code", None) == 404
    _set_config(tmp_path, monkeypatch, enable_docs=True)
    assert local_docs_page().status_code == 200
    assert local_redoc_page().status_code == 200
    assert local_openapi().status_code == 200
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert "Content-Security-Policy" not in _with_headers(path).headers
    assert _with_headers("/health").headers["Content-Security-Policy"] == SECURITY_CSP
    monkeypatch.delenv("NETNABIZ_CONFIG", raising=False)
    load_config.cache_clear()


def test_existing_health_and_zones_handlers_remain_unchanged(tmp_path, monkeypatch):
    _set_config(tmp_path, monkeypatch)
    assert health_check() == {"status": "ok"}
    assert isinstance(list_zones(), list) and list_zones()
    monkeypatch.delenv("NETNABIZ_CONFIG", raising=False)
    load_config.cache_clear()


def test_static_pages_assets_and_safe_paths():
    student = student_page()
    admin = admin_page()
    assert student.path == BASE_DIR / "web" / "index.html"
    assert admin.path == BASE_DIR / "web" / "yonetim" / "index.html"
    for filename in ("web/index.html", "web/yonetim/index.html"):
        html = (BASE_DIR / filename).read_text(encoding="utf-8")
        assert '<html lang="tr">' in html
        assert 'charset="utf-8"' in html and 'name="viewport"' in html
        assert "<style" not in html.lower() and "<script>" not in html.lower()
        assert "http://" not in html and "https://" not in html
        assert 'src="/assets/' in html and 'href="/assets/' in html
    assets = next(route.app for route in __import__("backend.main", fromlist=["app"]).app.routes if getattr(route, "name", None) == "web-assets")
    assert assets.html is False
    full_path, _ = assets.lookup_path("../../config.real.example.toml")
    assert not full_path
    assert (BASE_DIR / "web/assets/app.css").is_file()
    assert (BASE_DIR / "web/assets/ogrenci.js").is_file()
    assert (BASE_DIR / "web/assets/yonetim.js").is_file()


def test_admin_users_file_is_ignored_and_not_tracked():
    env = {key: value for key, value in __import__("os").environ.items() if not key.startswith("GIT_CONFIG_")}
    ignored = subprocess.run(["git", "check-ignore", "-q", "data/admin_users.json"], cwd=BASE_DIR, check=False, env=env)
    tracked = subprocess.run(["git", "ls-files", "--", "data/admin_users.json"], cwd=BASE_DIR, capture_output=True, text=True, check=False, env=env)
    assert ignored.returncode == 0 and not tracked.stdout.strip()
