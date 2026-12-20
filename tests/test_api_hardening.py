"""Bölüm 8.0 sertleştirme testleri: config, sayısal/metin sınırları, simülatör anahtarı ve API sözleşmesi."""

import json
import math
from pathlib import Path
import shutil
import tomllib
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
import pytest

from backend.config import BASE_DIR, load_config
from backend.database import init_db
from backend.main import (
    MeasurementCreate,
    create_measurement,
    list_measurements,
    list_zones,
    validation_error_handler,
)
from data.generate_simulated import generate_measurements, send_to_api
from storage import get_store
from storage.sqlite_store import SQLiteMeasurementStore


def _fake_request(host="127.0.0.1"):
    return SimpleNamespace(client=SimpleNamespace(host=host), headers={})


class TestConfigExampleStructure:
    def test_root_keys_and_zones_in_config_example(self):
        cfg_path = BASE_DIR / "config.example.toml"
        cfg = tomllib.loads(cfg_path.read_text(encoding="utf-8"))

        expected_root_keys = {
            "database_path", "hash_salt", "api_key", "simulator_api_key",
            "campus_ip_ranges", "dev_mode", "zones",
        }
        assert expected_root_keys.issubset(cfg.keys())
        assert isinstance(cfg["zones"], list) and len(cfg["zones"]) > 0
        assert "zones" not in cfg.get("storage", {})
        assert "zones" not in cfg.get("analytics", {})

    def test_app_zones_endpoint_with_config_example_copy(self, tmp_path, monkeypatch):
        cfg_copy = tmp_path / "config.toml"
        shutil.copy2(BASE_DIR / "config.example.toml", cfg_copy)
        monkeypatch.setenv("NETNABIZ_CONFIG", str(cfg_copy))
        load_config.cache_clear()
        try:
            zones = list_zones()
            assert isinstance(zones, list) and len(zones) > 0
        finally:
            monkeypatch.delenv("NETNABIZ_CONFIG", raising=False)
            load_config.cache_clear()


class TestValidationAndSanitization:
    @pytest.fixture
    def isolated_app(self, tmp_path, monkeypatch):
        db_path = tmp_path / "api_test.db"
        cfg_copy = tmp_path / "config.toml"
        text = (BASE_DIR / "config.example.toml").read_text(encoding="utf-8")
        text = text.replace("BU_DEGERI_KENDI_CONFIG_DOSYANDA_DEGISTIR", "test-hmac-secret-key")
        text = text.replace('database_path = "data/netnabiz.db"', f'database_path = "{db_path.as_posix()}"')
        cfg_copy.write_text(text, encoding="utf-8")

        monkeypatch.setenv("NETNABIZ_CONFIG", str(cfg_copy))
        load_config.cache_clear()
        store = SQLiteMeasurementStore(db_path=db_path)
        store.init_schema()
        cfg = load_config()
        yield cfg, store, db_path
        monkeypatch.delenv("NETNABIZ_CONFIG", raising=False)
        load_config.cache_clear()

    def test_invalid_numbers_and_long_strings_rejected_and_get_stays_safe(self, isolated_app):
        cfg, store, _ = isolated_app
        zone = cfg["zones"][0]

        # NaN, Infinity, -Infinity JSON metni olarak (Pydantic allow_inf_nan=False -> 422 / ValidationError)
        for bad_json in (
            json.dumps({"device_hash": "h1", "zone": zone})[:-1] + ', "rtt_ms": NaN}',
            json.dumps({"device_hash": "h1", "zone": zone})[:-1] + ', "rtt_ms": Infinity}',
            json.dumps({"device_hash": "h1", "zone": zone})[:-1] + ', "down_mbps": -Infinity}',
        ):
            with pytest.raises(ValidationError):
                MeasurementCreate.model_validate_json(bad_json)

        # Aşırı büyük sayı ve çok uzun metin -> ValidationError (FastAPI'de 422)
        for payload in (
            {"device_hash": "h1", "zone": zone, "rtt_ms": 1e100},
            {"device_hash": "h1", "zone": zone, "loss_pct": 101.0},
            {"device_hash": "h1", "zone": zone, "rssi_dbm": 5.0},
            {"device_hash": "x" * 129, "zone": zone},
            {"device_hash": "h1", "zone": "z" * 201},
            {"device_hash": "h1", "zone": zone, "ssid": "s" * 65},
            {"device_hash": "h1", "zone": zone, "bssid": "b" * 65},
            {"device_hash": "h1", "zone": zone, "building": "b" * 101},
            {"device_hash": "h1", "zone": zone, "floor": "f" * 51},
        ):
            with pytest.raises(ValidationError):
                MeasurementCreate(**payload)

        # DB'ye doğrudan NaN/Inf yazılmış olsa bile list_measurements güvenli dönmeli
        with store._write_connection() as conn:
            conn.execute(
                "INSERT INTO measurements (device_hash, zone, rtt_ms, timestamp) VALUES (?, ?, ?, ?)",
                ("h-corrupt", zone, float("nan"), "2026-11-20T10:00:00+00:00"),
            )
        rows = list_measurements(limit=100, offset=0, is_simulated=None, zone=None, x_api_key=cfg["api_key"])
        assert rows[0]["rtt_ms"] is None
        # JSON serileştirme hatası vermediğini doğrula (allow_nan=False ile)
        json.dumps(rows, allow_nan=False)

    def test_storage_rejects_non_finite_insert(self, isolated_app):
        _, store, _ = isolated_app
        with pytest.raises(ValueError, match="sonlu"):
            store.insert_measurement({
                "device_hash": "h1", "zone": "Z", "rtt_ms": math.nan, "timestamp": "2026-11-20T10:00:00Z"
            })

    def test_non_finite_validation_error_is_json_safe_422(self):
        from fastapi.exceptions import RequestValidationError

        error = RequestValidationError([
            {"type": "finite_number", "loc": ("body", "rtt_ms"),
             "msg": "Input should be a finite number", "input": float("nan"),
             "ctx": {"error": ValueError("finite olmalı")}}
        ])
        response = validation_error_handler(None, error)
        content = response.body.decode("utf-8")
        assert response.status_code == 422
        assert '"nan"' in content
        json.loads(content, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))

    def test_database_lock_returns_retryable_service_unavailable(self, isolated_app):
        cfg, _, _ = isolated_app
        model = MeasurementCreate(device_hash="lock-test", zone=cfg["zones"][0], rtt_ms=15.0)
        database_busy = type("OperationalError", (Exception,), {})
        locked_store = SimpleNamespace(
            insert_measurement=lambda record: (_ for _ in ()).throw(
                database_busy("database is locked")
            )
        )
        with patch("backend.main.get_store", return_value=locked_store):
            with pytest.raises(HTTPException) as error:
                create_measurement(model, _fake_request(), cfg["api_key"])
        assert error.value.status_code == 503
        assert error.value.headers == {"Retry-After": "1"}
        assert "yeniden deneyin" in error.value.detail

    def test_unknown_extra_field_rejected(self, isolated_app):
        cfg, _, _ = isolated_app
        with pytest.raises(ValidationError):
            MeasurementCreate(device_hash="h1", zone=cfg["zones"][0], rtt_ms=20.0, unexpected_extra=123)

    def test_empty_network_metrics_rejected_and_partial_accepted(self, isolated_app):
        cfg, _, _ = isolated_app
        zone = cfg["zones"][0]
        # Dört ağ ölçümü de boşken reddedilir (422)
        with pytest.raises(ValidationError, match="En az bir ağ ölçümü"):
            MeasurementCreate(device_hash="h1", zone=zone)
        with pytest.raises(ValidationError, match="En az bir ağ ölçümü"):
            MeasurementCreate(device_hash="h1", zone=zone, is_simulated=1)

        # Yalnızca biri doluysa kabul edilir ve kaydedilir (201)
        partial = MeasurementCreate(device_hash="h1", zone=zone, down_mbps=12.5)
        res = create_measurement(partial, _fake_request(), cfg["api_key"])
        assert res["status"] == "created"



class TestSimulatorWriteAuthorization:
    @pytest.fixture
    def sim_app(self, tmp_path, monkeypatch):
        db_path = tmp_path / "sim_auth.db"
        cfg_copy = tmp_path / "config.toml"
        text = (BASE_DIR / "config.example.toml").read_text(encoding="utf-8")
        text = text.replace("BU_DEGERI_KENDI_CONFIG_DOSYANDA_DEGISTIR", "test-hmac-secret-key")
        text = text.replace('database_path = "data/netnabiz.db"', f'database_path = "{db_path.as_posix()}"')
        cfg_copy.write_text(text, encoding="utf-8")

        monkeypatch.setenv("NETNABIZ_CONFIG", str(cfg_copy))
        load_config.cache_clear()
        SQLiteMeasurementStore(db_path=db_path).init_schema()
        yield load_config(), cfg_copy
        monkeypatch.delenv("NETNABIZ_CONFIG", raising=False)
        load_config.cache_clear()

    def test_simulator_key_authorization_rules(self, sim_app):
        cfg, cfg_copy = sim_app
        zone = cfg["zones"][0]
        sim_model = MeasurementCreate(device_hash="h1", zone=zone, rtt_ms=20.0, is_simulated=1)
        real_model = MeasurementCreate(device_hash="h1", zone=zone, rtt_ms=20.0, is_simulated=0)

        # Normal api_key ile is_simulated=1 -> 403
        with pytest.raises(HTTPException) as exc1:
            create_measurement(sim_model, _fake_request(), cfg["api_key"])
        assert exc1.value.status_code == 403

        # simulator_api_key ile is_simulated=1 -> başarılı
        res2 = create_measurement(sim_model, _fake_request(), cfg["simulator_api_key"])
        assert res2["status"] == "created"

        # Normal api_key ile is_simulated=0 -> başarılı
        res3 = create_measurement(real_model, _fake_request(), cfg["api_key"])
        assert res3["status"] == "created"

        # simulator_api_key tanımlı değilse -> 403 (kapalı)
        cfg_no_sim = cfg_copy.read_text(encoding="utf-8").replace(
            f'simulator_api_key = "{cfg["simulator_api_key"]}"', 'simulator_api_key = ""'
        )
        cfg_copy.write_text(cfg_no_sim, encoding="utf-8")
        load_config.cache_clear()
        with pytest.raises(HTTPException) as exc4:
            create_measurement(sim_model, _fake_request(), cfg["api_key"])
        assert exc4.value.status_code == 403

    def test_generate_simulated_requires_simulator_api_key(self):
        with patch("data.generate_simulated.load_config", return_value={"api_key": "x", "simulator_api_key": ""}):
            with pytest.raises(ValueError, match="simulator_api_key"):
                send_to_api([{"zone": "Z"}], "http://127.0.0.1:8000/measurements")


class TestContractAlignment:
    def test_simulator_and_client_fields_match_model(self):
        model_fields = set(MeasurementCreate.model_fields.keys())
        measurements, _ = generate_measurements(days=1, seed=42)
        assert measurements
        assert set(measurements[0].keys()).issubset(model_fields)

        # client/main.py içindeki build_measurement_payload alanları
        client_fields = {
            "device_hash", "source", "ssid", "bssid", "rssi_dbm",
            "rtt_ms", "loss_pct", "down_mbps", "up_mbps",
            "building", "floor", "zone", "is_simulated", "timestamp",
        }
        assert client_fields.issubset(model_fields)


class TestConftestIsolation:
    def test_netnabiz_config_is_cleared_by_conftest(self):
        import os
        # conftest.py her test başlamadan önce NETNABIZ_CONFIG'i temizler
        assert "NETNABIZ_CONFIG" not in os.environ
        cfg = load_config()
        assert isinstance(cfg.get("zones"), list) and len(cfg["zones"]) > 0


class TestZoneNormalization:
    def test_whitespace_in_config_and_payload_matches_and_stores_normalized(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        db_file = tmp_path / "zones.db"
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(
            f'''
database_path = "{db_file.as_posix()}"
hash_salt = "zone-test-salt"
api_key = "zone-test-key"
dev_mode = true
zones = ["  Kütüphane   Zemin Kat  "]
'''.strip(),
            encoding="utf-8",
        )
        monkeypatch.setenv("NETNABIZ_CONFIG", str(cfg_file))
        load_config.cache_clear()
        init_db()

        cfg = load_config()
        assert cfg["zones"] == ["Kütüphane Zemin Kat"]

        payload = MeasurementCreate(
            device_hash="dev-zone-1",
            zone="  Kütüphane   Zemin   Kat ",
            rtt_ms=25.0,
            is_simulated=0,
        )
        res = create_measurement(payload, _fake_request(), "zone-test-key")
        assert res["status"] == "created"

        saved = get_store().fetch_measurements(limit=10)
        assert len(saved) == 1
        assert saved[0]["zone"] == "Kütüphane Zemin Kat"

        bad_payload = MeasurementCreate(
            device_hash="dev-zone-2",
            zone="Listede Olmayan Bölge",
            rtt_ms=25.0,
            is_simulated=0,
        )
        with pytest.raises(HTTPException) as exc:
            create_measurement(bad_payload, _fake_request(), "zone-test-key")
        assert exc.value.status_code == 422

