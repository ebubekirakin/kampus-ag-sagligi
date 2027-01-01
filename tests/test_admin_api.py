"""Oturum zorunlu yönetici veri uçları ve sorun durumu kaydı testleri."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

from fastapi import HTTPException
import pytest
from starlette.requests import Request

from analytics.summary import build_ap_alias_map, generate_ap_aliases
from backend import admin_api
from backend import auth as auth_module
from backend.config import BASE_DIR, load_config
from backend.main import add_security_headers
from data.generate_simulated import generate_measurements
from storage.sqlite_store import SQLiteMeasurementStore
from tools import create_admin


def _make_request(
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
) -> Request:
    raw_headers = [(b"host", b"testserver")]
    for k, v in (headers or {}).items():
        raw_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))
    if cookies:
        raw_headers.append((b"cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()).encode("latin-1")))
    return Request({
        "type": "http",
        "method": method,
        "path": path,
        "headers": raw_headers,
        "query_string": b"",
        "server": ("testserver", 80),
        "scheme": "http",
        "client": ("127.0.0.1", 12345),
        "root_path": "",
    })


@pytest.fixture
def admin_data_env(tmp_path: Path, monkeypatch):
    auth_module.session_store.clear()
    auth_module.login_rate_limiter.clear()
    admin_api.clear_admin_memory()
    monkeypatch.setattr(create_admin, "PBKDF2_ITERATIONS", 1000)
    monkeypatch.setattr(auth_module, "PBKDF2_ITERATIONS", 1000)

    db_path = tmp_path / "admin_test.db"
    admin_file = tmp_path / "admin_users.json"
    create_admin.save_admin_user(admin_file, "admin1", "Gecici-Admin-Sifre-1234!")

    raw = (BASE_DIR / "config.example.toml").read_text(encoding="utf-8")
    raw = raw.replace('database_path = "data/netnabiz.db"', f'database_path = "{db_path.as_posix()}"')
    raw = raw.replace('admin_users_file = "data/admin_users.json"', f'admin_users_file = "{admin_file.as_posix()}"')
    # public_data farklı olsa bile yönetici ucu ortamdaki DB'yi kullanmalı
    raw = raw.replace('public_data = "simulated"', 'public_data = "real"')
    config_path = tmp_path / "config.toml"
    config_path.write_text(raw, encoding="utf-8")
    monkeypatch.setenv("NETNABIZ_CONFIG", str(config_path))
    load_config.cache_clear()

    store = SQLiteMeasurementStore(db_path)
    store.init_schema()
    zone = "Kütüphane 1. kat Okuma salonu"
    base = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
    for i in range(30):
        dt = base + timedelta(hours=i % 6, days=i // 6)
        bssid = "aa:bb:cc:dd:ee:01" if i % 2 == 0 else "aa:bb:cc:dd:ee:02"
        loss = 18.0 if bssid == "aa:bb:cc:dd:ee:02" else 0.5
        store.insert_measurement({
            "device_hash": f"dev-{i}",
            "ssid": "GizliKampusAg",
            "bssid": bssid,
            "rssi_dbm": -62.0,
            "rtt_ms": 22.0 + (i % 5),
            "loss_pct": loss,
            "down_mbps": 45.0,
            "up_mbps": 15.0,
            "zone": zone,
            "campus_confidence": 1.0,
            "is_verified": 1,
            "is_simulated": 1,
            "timestamp": dt.isoformat(),
        })

    yield config_path, store, load_config()
    admin_api.clear_admin_memory()
    monkeypatch.delenv("NETNABIZ_CONFIG", raising=False)
    load_config.cache_clear()


def test_admin_endpoints_require_session():
    unauth = _make_request("GET", "/api/admin/overview")
    for path in (
        "/api/admin/overview",
        "/api/admin/issues",
        "/api/admin/trends",
        "/api/admin/aps",
        "/api/admin/data-quality",
        "/api/admin/llm-report",
    ):
        with pytest.raises(HTTPException) as err:
            auth_module.require_admin_session(_make_request("GET", path))
        assert err.value.status_code == 401
    with pytest.raises(HTTPException) as patch_err:
        auth_module.require_admin_session(unauth)
    assert patch_err.value.status_code == 401


def test_admin_responses_have_no_private_identifiers(admin_data_env):
    _cfg_path, _store, config = admin_data_env
    session = {"username": "admin1", "csrf_token": "tok"}
    overview = admin_api.admin_overview(session)
    issues = admin_api.admin_issues(None, session)
    aps = admin_api.admin_aps(session)
    dq = admin_api.admin_data_quality(session)
    trends = admin_api.admin_trends(zone=overview["bolge_saat_tablosu"][0]["slug"], metric="latency", days=14, _session=session)

    combined = json.dumps([overview, issues, aps, dq, trends], ensure_ascii=False)
    assert "GizliKampusAg" not in combined
    assert "aa:bb:cc:dd:ee:01" not in combined
    assert "aa:bb:cc:dd:ee:02" not in combined
    assert '"device_hash"' not in combined.casefold()
    assert not re.search(r"(?i)(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}", combined)
    assert all(re.fullmatch(r"AP-\d+", ap["ap_takma_adi"]) for ap in aps["erisim_noktalari"])
    assert overview["veri_turu"] == "simulated"
    assert all(len(row["saatlik_medyan_gecikme_ms"]) == 24 for row in overview["bolge_saat_tablosu"])
    assert overview["kpi"]["acik_sorun_sayisi"] == sum(1 for item in issues["sorunlar"] if item["durum"] == "acik" and item["onem"] in ("yuksek", "orta"))
    assert overview["kpi"]["istatistiksel_sapma_sayisi"] == sum(1 for item in issues["sorunlar"] if item["durum"] == "acik" and item["onem"] == "dusuk")


def test_faulty_ap_is_high_severity_and_uses_red_badge(admin_data_env):
    _cfg_path, _store, _config = admin_data_env
    issues = admin_api.admin_issues(None, {"username": "admin1", "csrf_token": "tok"})["sorunlar"]
    faulty_ap = next(item for item in issues if item["tur"] == "Arızalı erişim noktası")
    assert faulty_ap["onem"] == "yuksek"

    source = (BASE_DIR / "web" / "assets" / "yonetim-sorunlar.js").read_text(encoding="utf-8")
    assert 'yuksek: "zayif"' in source
    assert 'yuksek: "Yüksek"' in source


def test_admin_data_type_badge_uses_readable_labels():
    source = (BASE_DIR / "web" / "assets" / "yonetim.js").read_text(encoding="utf-8")
    assert 'data.veri_turu === "simulated" ? "Simüle veri"' in source
    assert 'data.veri_turu === "real" ? "Gerçek veri"' in source


def test_admin_navigation_has_dark_surface_active_state_and_focus():
    css = (BASE_DIR / "web" / "assets" / "app.css").read_text(encoding="utf-8")
    assert ".tema-yonetim .admin-nav" in css and "background: #0f172a" in css
    assert '.admin-nav a[aria-current="page"] { background: #312e81' in css
    assert ".tema-yonetim .admin-nav a:focus-visible" in css
    assert "overflow-x: auto" in css
    assert "text-decoration: none" in css


def test_issue_status_persists_across_cache_refresh_and_filters(admin_data_env):
    _cfg_path, _store, _config = admin_data_env
    session = {"username": "admin1", "csrf_token": "tok"}

    with pytest.raises(HTTPException) as no_csrf:
        auth_module.require_admin_csrf(_make_request("PATCH", "/api/admin/issues/abc"), session)
    assert no_csrf.value.status_code == 403

    with pytest.raises(HTTPException) as not_found:
        admin_api.admin_update_issue_status("000000000000", admin_api.IssueStatusUpdate(status="inceleniyor", note="x"), session)
    assert not_found.value.status_code == 404

    with pytest.raises(Exception):
        admin_api.IssueStatusUpdate(status="yanlis", note="ok")
    with pytest.raises(Exception):
        admin_api.IssueStatusUpdate(status="acik", note="n" * 301)

    issues_before = admin_api.admin_issues(None, session)["sorunlar"]
    target_id = issues_before[0]["issue_id"]

    updated = admin_api.admin_update_issue_status(
        target_id,
        admin_api.IssueStatusUpdate(status="inceleniyor", note="İnceleme\x00 başlatıldı  "),
        session,
    )
    assert updated["status"] == "inceleniyor"
    assert updated["note"] == "İnceleme başlatıldı"

    # Önbellek temizlense bile aynı issue_id ve durum korunmalı
    admin_api.clear_admin_memory()
    filtered = admin_api.admin_issues("inceleniyor", session)["sorunlar"]
    assert any(item["issue_id"] == target_id and item["not"] == "İnceleme başlatıldı" for item in filtered)


def test_trends_validation(admin_data_env):
    session = {"username": "admin1"}
    with pytest.raises(HTTPException) as err:
        admin_api.admin_trends(zone="olmayan-bolge", metric="latency", days=14, _session=session)
    assert err.value.status_code == 404


def test_trends_forecast_shape_and_non_latency_is_null(admin_data_env):
    _config_path, _store, config = admin_data_env
    session = {"username": "admin1"}
    slug = admin_api._get_snapshot(config)["slugs"][config["zones"][0]]
    latency = admin_api.admin_trends(zone=slug, metric="latency", days=14, _session=session)
    assert latency["tahmin"] is not None
    assert len(latency["tahmin"]["gercek"]) == 24
    assert len(latency["tahmin"]["tahmin"]) == 24
    assert "mae" in latency["tahmin"]
    loss = admin_api.admin_trends(zone=slug, metric="loss", days=14, _session=session)
    assert loss["tahmin"] is None


def test_data_quality_exact_counts(tmp_path: Path, monkeypatch):
    admin_api.clear_admin_memory()
    db_path = tmp_path / "dq.db"
    raw = (BASE_DIR / "config.example.toml").read_text(encoding="utf-8")
    raw = raw.replace('database_path = "data/netnabiz.db"', f'database_path = "{db_path.as_posix()}"')
    raw = raw.replace('verification_mode = "ip"', 'verification_mode = "ssid"')
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(raw, encoding="utf-8")
    monkeypatch.setenv("NETNABIZ_CONFIG", str(cfg_path))
    load_config.cache_clear()

    store = SQLiteMeasurementStore(db_path)
    store.init_schema()
    zone = "Kütüphane 1. kat Okuma salonu"
    base = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
    # 2 sunucu doğrulamalı, 1 elle doğrulamalı, 1 doğrulanmamış gerçek kayıt
    store.insert_measurement({"device_hash": "d1", "zone": zone, "rtt_ms": 20.0, "is_verified": 1, "is_simulated": 0, "verification_method": "server", "timestamp": base.isoformat()})
    store.insert_measurement({"device_hash": "d2", "zone": zone, "rtt_ms": 22.0, "is_verified": 1, "is_simulated": 0, "verification_method": "server", "timestamp": (base + timedelta(days=1)).isoformat()})
    store.insert_measurement({"device_hash": "d3", "zone": zone, "rtt_ms": 25.0, "is_verified": 1, "is_simulated": 0, "verification_method": "manual", "verification_note": "onay", "timestamp": (base + timedelta(days=2)).isoformat()})
    store.insert_measurement({"device_hash": "d4", "zone": zone, "rtt_ms": 30.0, "is_verified": 0, "is_simulated": 0, "verification_method": "server", "timestamp": (base + timedelta(days=3)).isoformat()})

    dq = admin_api.admin_data_quality({"username": "admin1"})
    assert dq["sayilar"] == {
        "toplam": 4,
        "simule": 0,
        "gercek": 4,
        "sunucu_dogrulamasi": 3,
        "elle_dogrulama": 1,
        "dogrulanmamis": 1,
    }
    monkeypatch.delenv("NETNABIZ_CONFIG", raising=False)
    load_config.cache_clear()


def test_llm_report_skips_mocked_and_handles_missing(tmp_path: Path):
    empty_dir = tmp_path / "empty_llm"
    empty_dir.mkdir()
    assert admin_api.admin_llm_report({"username": "admin1"}, reports_dir=empty_dir) == {"var": False}

    (empty_dir / "mock.json").write_text(json.dumps({"model": "m1", "mocked": True, "report_text": "sahte"}), encoding="utf-8")
    assert admin_api.admin_llm_report({"username": "admin1"}, reports_dir=empty_dir) == {"var": False}

    (empty_dir / "real.json").write_text(json.dumps({
        "model": "qwen3:4b-instruct-2507-q4_K_M",
        "mocked": False,
        "data_type": "simulated",
        "duration_seconds": 12.3,
        "created_at": "2026-12-29T10:00:00+00:00",
        "report_text": "Gerçek özet <script>alert(1)</script>",
        "validation": {"numbers": {"status": "GEÇTİ"}},
    }), encoding="utf-8")
    res = admin_api.admin_llm_report({"username": "admin1"}, reports_dir=empty_dir)
    assert res["var"] is True
    assert res["model"] == "qwen3:4b-instruct-2507-q4_K_M"
    assert "<script>" in res["rapor_metni"]


def test_pure_ap_alias_does_not_write_file_and_matches_existing_map(tmp_path: Path, monkeypatch):
    import pandas as pd

    monkeypatch.chdir(tmp_path)
    df = pd.DataFrame({"bssid": ["bb:bb:bb:bb:bb:bb", "aa:aa:aa:aa:aa:aa", None]})
    aliases = build_ap_alias_map(df)
    assert aliases == generate_ap_aliases(["aa:aa:aa:aa:aa:aa", "bb:bb:bb:bb:bb:bb"])
    assert not (tmp_path / "ap_alias_map.json").exists()
    assert not (tmp_path / "data" / "ap_alias_map.json").exists()

    existing_map_path = BASE_DIR / "data" / "ap_alias_map.json"
    if existing_map_path.exists():
        existing_map = json.loads(existing_map_path.read_text(encoding="utf-8"))
        recomputed = generate_ap_aliases(list(existing_map.keys()))
        assert recomputed == existing_map
