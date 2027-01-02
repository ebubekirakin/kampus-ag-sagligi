"""Öğrenci API sözleşmesi; bütün yazmalar pytest geçici DB'sindedir."""

from datetime import datetime, timedelta, timezone
import re

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from backend.config import BASE_DIR, load_config
from backend.public_api import (
    clear_public_memory,
    public_best_spot,
    public_campus_map,
    public_summary,
    public_zone_detail,
    public_zones,
)
from storage import get_store
from storage.sqlite_store import SQLiteMeasurementStore


@pytest.fixture
def public_env(tmp_path, monkeypatch):
    config_path = tmp_path / "config.toml"
    raw = (BASE_DIR / "config.example.toml").read_text(encoding="utf-8")
    raw = raw.replace('database_path = "data/netnabiz.db"', f'database_path = "{(tmp_path / "public.db").as_posix()}"')
    config_path.write_text(raw, encoding="utf-8")
    monkeypatch.setenv("NETNABIZ_CONFIG", str(config_path))
    load_config.cache_clear()
    store = SQLiteMeasurementStore(tmp_path / "public.db")
    store.init_schema()
    clear_public_memory()
    yield config_path, store
    clear_public_memory()
    monkeypatch.delenv("NETNABIZ_CONFIG", raising=False)
    load_config.cache_clear()


def request_from(host="192.0.2.10", headers=None):
    return Request({"type": "http", "method": "GET", "path": "/api/public", "headers": headers or [],
                    "query_string": b"", "server": ("test", 80), "scheme": "http",
                    "client": (host, 1234), "root_path": ""})


def add_measurements(store, zone, count, *, simulated=1, start="2026-12-01T10:00:00+00:00"):
    base = datetime.fromisoformat(start)
    for index in range(count):
        stamp = base + timedelta(hours=(index % 8))
        store.insert_measurement({
            "device_hash": f"test-{index}", "zone": zone, "timestamp": stamp.isoformat(),
            "is_simulated": simulated, "is_verified": 1, "campus_confidence": 1.0,
            "rtt_ms": 20.0 + index, "loss_pct": 0.0, "down_mbps": 40.0,
            "up_mbps": 10.0, "rssi_dbm": -60.0,
        })


def test_two_collectors_contribute_to_public_and_admin_views(public_env):
    from backend.admin_api import _build_admin_snapshot

    config_path, store = public_env
    config_path.write_text(
        config_path.read_text(encoding="utf-8").replace('public_data = "simulated"', 'public_data = "real"'),
        encoding="utf-8",
    )
    load_config.cache_clear()
    config = load_config()
    zone = config["zones"][0]
    for collector, latency in (("test-a", 30.0), ("test-b", 70.0)):
        for _ in range(12):
            store.insert_measurement({
                "device_hash": collector, "source": "web", "zone": zone,
                "timestamp": "2026-12-01T09:00:00+00:00", "is_simulated": 0,
                "is_verified": 1, "rtt_ms": latency, "loss_pct": 0.0,
                "down_mbps": 40.0, "up_mbps": 10.0,
            })
    clear_public_memory()
    public_zone = next(item for item in public_zones(request_from()) if item["ad"] == zone)
    admin = _build_admin_snapshot(config)
    admin_zone = next(item for item in admin["zone_hour_table"] if item["ad"] == zone)
    assert public_zone["medyan_gecikme_ms"] == 50.0
    assert public_zone["veri_turu"] == "real"
    assert admin["counts"]["real"] == 24
    assert admin_zone["saatlik_medyan_gecikme_ms"][12] == 50.0


def test_public_payloads_allowlisted_and_privacy_filtered(public_env):
    _config_path, store = public_env
    config = load_config()
    add_measurements(store, config["zones"][0], 22)
    summary = public_summary(request_from())
    zones = public_zones(request_from())
    detail = public_zone_detail(zones[0]["slug"], request_from())
    campus_map = public_campus_map(request_from())
    allowed_summary = {"kampus_skoru", "kampus_durum", "kampus_etiket", "en_iyi_bolge", "one_cikanlar", "veri_turu", "son_guncelleme", "web_olcum_acik"}
    allowed_zone = {"slug", "ad", "bina", "kat", "alan", "skor", "durum", "etiket",
                    "medyan_gecikme_ms", "medyan_indirme_mbps", "medyan_sinyal_dbm", "olcum_kovasi", "veri_turu"}
    assert set(summary) == allowed_summary
    assert isinstance(summary["web_olcum_acik"], bool)
    assert all(set(zone) == allowed_zone for zone in zones)
    assert len(summary["one_cikanlar"]) in (3, 4)
    assert summary["kampus_durum"] == "iyi"
    assert summary["kampus_etiket"] == "İyi"
    assert set(detail["saatlik_medyan_gecikme_ms"]) == {"hafta_ici", "hafta_sonu"}
    assert len(detail["saatlik_medyan_gecikme_ms"]["hafta_ici"]) == 24
    assert detail["saatlik_medyan_gecikme_ms"]["hafta_ici"][10] is not None
    assert detail["saatlik_medyan_gecikme_ms"]["hafta_ici"][17] is None
    assert set(public_api_snapshot_frame_columns()) == {"zone", "rtt_ms", "hour", "is_weekend"}
    assert "binalar" in campus_map
    serialized = repr((summary, zones, detail, campus_map)).casefold()
    assert not any(term in serialized for term in ("ssid", "bssid", "device_hash", "verification_method", "manual_verified", "server_verified", "ap-"))
    assert not re.search(r"(?i)(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", serialized)
    assert not re.search(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", serialized)
    assert not re.search(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", serialized)


def public_api_snapshot_frame_columns():
    """Önbelleğe alınan genel seri özel sütunları içermez."""
    from backend.public_api import _snapshot

    return _snapshot()["_frame"].columns


def test_k_anonymity_hour_minimum_and_empty_data(public_env):
    _config_path, store = public_env
    config = load_config()
    add_measurements(store, config["zones"][0], 19)
    zones = public_zones(request_from())
    small = zones[0]
    assert small["durum"] == "veri-yok" and small["etiket"] == "Veri yetersiz"
    assert all(small[field] is None for field in ("skor", "medyan_gecikme_ms", "medyan_indirme_mbps", "medyan_sinyal_dbm"))
    detail = public_zone_detail(small["slug"], request_from())
    assert all(value is None for group in detail["saatlik_medyan_gecikme_ms"].values() for value in group)
    assert detail["en_sakin_saat_araligi"] is None and detail["en_yogun_saat_araligi"] is None
    clear_public_memory()
    empty_store = SQLiteMeasurementStore(store.db_path.parent / "empty.db")
    empty_store.init_schema()
    config_path = _config_path
    config_path.write_text(config_path.read_text(encoding="utf-8").replace(
        f'database_path = "{store.db_path.as_posix()}"', f'database_path = "{empty_store.db_path.as_posix()}"'), encoding="utf-8")
    load_config.cache_clear()
    empty_summary = public_summary(request_from())
    assert empty_summary["kampus_skoru"] is None
    assert empty_summary["kampus_durum"] == "veri-yok"
    assert empty_summary["kampus_etiket"] == "Veri yok"
    assert all(zone["durum"] == "veri-yok" for zone in public_zones(request_from()))


def test_slug_is_stable_unique_unknown_slug_404_and_best_spot_validation(public_env):
    _config_path, store = public_env
    config = load_config()
    add_measurements(store, config["zones"][0], 22)
    first = public_zones(request_from())
    clear_public_memory()
    second = public_zones(request_from())
    assert [zone["slug"] for zone in first] == [zone["slug"] for zone in second]
    assert len({zone["slug"] for zone in first}) == len(first)
    with pytest.raises(HTTPException) as error:
        public_zone_detail("not-a-known-zone", request_from())
    assert error.value.status_code == 404
    for day, hour in (("invalid", 4), ("weekday", -1), ("weekend", 24)):
        with pytest.raises(HTTPException) as error:
            public_best_spot(day, hour, request_from())
        assert error.value.status_code == 422
    spot = public_best_spot("weekday", 12, request_from())
    assert spot is not None
    assert spot["durum"] == "iyi" and spot["etiket"] == "İyi"


def test_area_name_uses_shared_floor_markers():
    from backend.public_api import _area_name
    from project_utils import parse_building_floor

    for marker in ("5.", "Bodrum", "Asma"):
        zone = f"Teknoloji B Blok {marker} Kat Çalışma salonu"
        building, floor = parse_building_floor(zone)
        assert building == "Teknoloji B Blok"
        assert _area_name(zone, building, floor) == "Çalışma salonu"


def test_campus_map_includes_status_labels(public_env):
    _config_path, store = public_env
    config = load_config()
    add_measurements(store, config["zones"][0], 22)
    clear_public_memory()
    zones = {zone["slug"]: zone for zone in public_zones(request_from())}
    campus_map = public_campus_map(request_from())
    for building in campus_map["binalar"]:
        for floor in building["katlar"]:
            for zone in floor["bolgeler"]:
                assert zone["etiket"] == zones[zone["slug"]]["etiket"]


def test_public_score_status_uses_analytics_badge_mapping(public_env):
    from backend.public_api import _status

    config = load_config()
    assert _status(81.0, config) == ("iyi", "İyi")
    assert _status(94.2, config) == ("iyi", "İyi")


def test_rate_limit_is_memory_only_and_read_connection_is_read_only(public_env):
    _config_path, store = public_env
    request = request_from("198.51.100.8", headers=[(b"x-forwarded-for", b"203.0.113.7")])
    for _ in range(60):
        public_summary(request)
    with pytest.raises(HTTPException) as error:
        public_summary(request)
    assert error.value.status_code == 429
    assert "Retry-After" in error.value.headers
    connection = store._get_ro_connection()
    try:
        with pytest.raises(Exception):
            connection.execute("INSERT INTO measurements (device_hash, zone, timestamp) VALUES (?, ?, ?)", ("x", "y", "z"))
    finally:
        connection.close()


def test_public_data_selects_only_requested_dataset(public_env):
    config_path, store = public_env
    config = load_config()
    zone = config["zones"][0]
    add_measurements(store, zone, 22, simulated=1)
    add_measurements(store, zone, 21, simulated=0, start="2026-12-02T10:00:00+00:00")
    simulated_summary = public_summary(request_from())
    assert simulated_summary["veri_turu"] == "simulated"
    raw = config_path.read_text(encoding="utf-8").replace('public_data = "simulated"', 'public_data = "real"')
    config_path.write_text(raw, encoding="utf-8")
    load_config.cache_clear()
    real_summary = public_summary(request_from())
    assert real_summary["veri_turu"] == "real"
    assert simulated_summary["son_guncelleme"] != real_summary["son_guncelleme"]


def test_public_routes_match_contract():
    from backend.main import app

    routes = {}
    for route in app.routes:
        if route.path.startswith("/api/public/"):
            routes.setdefault(route.path, set()).update(route.methods)
    assert routes == {
        "/api/public/summary": {"GET"},
        "/api/public/zones": {"GET"},
        "/api/public/zones/{slug}": {"GET"},
        "/api/public/campus-map": {"GET"},
        "/api/public/best-spot": {"GET"},
        "/api/public/measure/ping": {"GET"},
        "/api/public/measure/down": {"GET"},
        "/api/public/measure/up": {"POST"},
        "/api/public/measure/submit": {"POST"},
        "/api/public/measure/live-preview": {"GET", "POST"},
    }
