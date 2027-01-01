"""Web ölçüm uçlarının geçici config ve veritabanıyla doğrulanması."""

import json

from fastapi import HTTPException
from pydantic import ValidationError
import pytest
from starlette.requests import Request

from backend.config import BASE_DIR, load_config
from backend.main import (
    WebMeasureSubmit,
    _web_measure_rate,
    _web_measure_lock,
    _web_measure_enabled,
    _check_measure_origin,
    _check_measure_upload_length,
    add_security_headers,
    web_measure_down,
    web_measure_ping,
    web_measure_submit,
    web_measure_up,
)
from storage.sqlite_store import SQLiteMeasurementStore


def _setup(tmp_path, monkeypatch, *, enabled=True, campus_ranges=None):
    db_path = tmp_path / "web-measure.db"
    raw = (BASE_DIR / "config.example.toml").read_text(encoding="utf-8")
    raw = raw.replace('database_path = "data/netnabiz.db"', f'database_path = "{db_path.as_posix()}"')
    raw = raw.replace("BU_DEGERI_KENDI_CONFIG_DOSYANDA_DEGISTIR", "isolated-test-hmac")
    raw = raw.replace("web_measure_enabled = true", f"web_measure_enabled = {'true' if enabled else 'false'}")
    raw = raw.replace("campus_ip_ranges = []", f"campus_ip_ranges = {json.dumps(campus_ranges or [])}")
    raw = raw.replace("dev_mode = true", "dev_mode = false")
    cfg = tmp_path / "config.toml"
    cfg.write_text(raw, encoding="utf-8")
    monkeypatch.setenv("NETNABIZ_CONFIG", str(cfg))
    load_config.cache_clear()
    SQLiteMeasurementStore(db_path).init_schema()
    with _web_measure_lock:
        _web_measure_rate.clear()
    return db_path


def _request(*, host="127.0.0.1", headers=None, body=b"", path="/api/public/measure/submit", method="POST"):
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.request", "body": b"", "more_body": False}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    raw_headers = [(key.lower().encode(), value.encode()) for key, value in (headers or {}).items()]
    return Request({"type": "http", "method": method, "path": path,
                    "headers": raw_headers, "query_string": b"", "server": ("testserver", 80),
                    "scheme": "http", "client": (host, 12345), "root_path": ""}, receive)


def _payload(zone, **changes):
    data = {"zone": zone, "rtt_ms": 21.5, "loss_pct": 0, "down_mbps": 15, "up_mbps": 4, "consent": True}
    data.update(changes)
    return WebMeasureSubmit.model_validate(data)


def _slug(zone):
    from backend.public_api import _make_slugs
    return _make_slugs([zone])[zone]


def test_disabled_measure_endpoints_return_404(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, enabled=False)
    request = _request()
    for endpoint in (web_measure_ping, web_measure_down, web_measure_submit):
        with pytest.raises(HTTPException) as error:
            if endpoint is web_measure_down:
                endpoint(request)
            elif endpoint is web_measure_submit:
                endpoint(WebMeasureSubmit.model_construct(), request)
            else:
                endpoint(request)
        assert error.value.status_code == 404
    with pytest.raises(HTTPException) as error:
        _web_measure_enabled()
    assert error.value.status_code == 404
    async def next_response(_request):
        from starlette.responses import Response
        return Response("should not be reached", status_code=200)
    pending = add_security_headers(_request(path="/api/public/measure/up"), next_response)
    with pytest.raises(StopIteration) as completed:
        pending.send(None)
    assert completed.value.value.status_code == 404


def test_submit_validation_and_verified_storage(tmp_path, monkeypatch):
    db_path = _setup(tmp_path, monkeypatch, campus_ranges=["127.0.0.1/32"])
    zone = load_config()["zones"][0]
    base = {"zone": _slug(zone), "rtt_ms": 21.5, "loss_pct": 0, "down_mbps": 15, "up_mbps": 4, "consent": True}
    for changes in ({"rtt_ms": None, "loss_pct": None, "down_mbps": None, "up_mbps": None},
                    {"extra": 1}, {"zone": "unknown-zone"}):
        if changes.get("zone") == "unknown-zone":
            with pytest.raises(HTTPException) as error:
                web_measure_submit(WebMeasureSubmit.model_validate({**base, **changes}), _request())
            assert error.value.status_code == 422
        else:
            with pytest.raises(ValidationError):
                WebMeasureSubmit.model_validate({**base, **changes})
    with pytest.raises(HTTPException) as error:
        web_measure_submit(WebMeasureSubmit.model_validate({**base, "consent": False}), _request())
    assert error.value.status_code == 422
    for invalid in ("NaN", "Infinity"):
        with pytest.raises(ValidationError):
            WebMeasureSubmit.model_validate_json(
                '{"zone":"' + base["zone"] + '","rtt_ms":' + invalid + ',"consent":true}'
            )
    assert web_measure_submit(_payload(_slug(zone)), _request()) == {"kaydedildi": True, "dogrulandi": True}
    row = SQLiteMeasurementStore(db_path).fetch_measurements(limit=1)[0]
    assert row["source"] == "web" and row["is_verified"] == 1 and row["is_simulated"] == 0
    assert row["ssid"] is None and row["bssid"] is None and row["rssi_dbm"] is None
    assert len(bytes.fromhex(row["device_hash"])) == 32
    assert "127.0.0.1" not in repr(dict(row))


def test_outside_ip_not_saved_and_forwarded_header_ignored(tmp_path, monkeypatch):
    db_path = _setup(tmp_path, monkeypatch, campus_ranges=["10.0.0.0/8"])
    zone = load_config()["zones"][0]
    req = _request(headers={"X-Forwarded-For": "10.2.3.4"})
    assert web_measure_submit(_payload(_slug(zone)), req) == {"kaydedildi": False, "dogrulandi": False}
    assert SQLiteMeasurementStore(db_path).fetch_measurements(limit=10) == []


def test_origin_rate_limits_and_transfer_bounds(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    request = _request(headers={"Origin": "https://evil.test", "Host": "testserver"})
    with pytest.raises(HTTPException) as error:
        _check_measure_origin(request)
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        web_measure_down(_request(), kb=2049)
    assert error.value.status_code == 422
    with _web_measure_lock:
        _web_measure_rate.clear()
    for _ in range(60):
        web_measure_ping(_request())
    with pytest.raises(HTTPException) as error:
        web_measure_ping(_request())
    assert error.value.status_code == 429 and "Retry-After" in error.value.headers
    with _web_measure_lock:
        _web_measure_rate.clear()
    with pytest.raises(HTTPException) as error:
        _check_measure_upload_length(str(1024 * 1024 + 1))
    assert error.value.status_code == 413
    with _web_measure_lock:
        _web_measure_rate.clear()
    zone = _slug(load_config()["zones"][0])
    payload = _payload(zone)
    for _ in range(5):
        assert web_measure_submit(payload, _request()) == {"kaydedildi": False, "dogrulandi": False}
    with pytest.raises(HTTPException) as error:
        web_measure_submit(payload, _request())
    assert error.value.status_code == 429 and "Retry-After" in error.value.headers


def test_all_measure_responses_are_no_store(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, campus_ranges=["127.0.0.1/32"])
    async def next_response(_request):
        from starlette.responses import Response
        return Response("ok", status_code=200)
    for path in ("/api/public/measure/ping", "/api/public/measure/down", "/api/public/measure/up", "/api/public/measure/submit"):
        pending = add_security_headers(_request(path=path), next_response)
        with pytest.raises(StopIteration) as completed:
            pending.send(None)
        response = completed.value.value
        assert response.headers["Cache-Control"] == "no-store"
        assert "Access-Control-Allow-Origin" not in response.headers
