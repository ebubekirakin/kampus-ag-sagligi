"""Elle doğrulama ve Wi-Fi hazırlığı için geçici veritabanlı testler."""

from pathlib import Path

import pytest

from storage.sqlite_store import SQLiteMeasurementStore
from tools.check_db_consistency import find_inconsistencies


def _record(**changes):
    return {
        "device_hash": "test-hash", "zone": "Test alanı", "timestamp": "2026-12-25T10:00:00Z",
        "is_simulated": 0, "is_verified": 0, "campus_confidence": 0.0, "ssid": None,
        **changes,
    }


def test_migration_adds_manual_columns_and_defaults_old_rows(tmp_path: Path):
    store = SQLiteMeasurementStore(tmp_path / "migration.db")
    store.init_schema()
    store.insert_measurement(_record())
    row = store.fetch_measurements()[0]
    assert row["verification_method"] == "server"
    assert row["verification_note"] is None


def test_existing_schema_migrates_old_rows_to_server_method(tmp_path: Path):
    from storage.sqlite_store import CREATE_TABLE_SQL

    store = SQLiteMeasurementStore(tmp_path / "old-schema.db")
    old_schema = CREATE_TABLE_SQL.replace(
        "    verification_method TEXT NOT NULL DEFAULT 'server' CHECK (verification_method IN ('server', 'manual')),\n", ""
    ).replace("    verification_note TEXT\n", "").replace("    timestamp TEXT NOT NULL,\n);", "    timestamp TEXT NOT NULL\n);")
    with store._write_connection() as conn:
        conn.executescript(old_schema)
        conn.execute(
            "INSERT INTO measurements (device_hash, zone, timestamp) VALUES (?, ?, ?)",
            ("old-hash", "Test alanı", "2026-12-25T10:00:00Z"),
        )
    store.init_schema()
    row = store.fetch_measurements()[0]
    assert row["verification_method"] == "server"
    assert row["verification_note"] is None


def test_manual_verification_dry_run_and_scope(tmp_path: Path):
    store = SQLiteMeasurementStore(tmp_path / "manual.db")
    store.init_schema()
    store.insert_measurement(_record())
    store.insert_measurement(_record(is_simulated=1))
    store.insert_measurement(_record(is_verified=1))
    before = store.fetch_measurements(limit=20)
    assert sum(row["is_verified"] == 0 and row["is_simulated"] == 0 for row in before) == 1
    changed = store.manual_verify_measurements(reason="test", note="test", zone="Test alanı")
    assert changed == 1
    rows = sorted(store.fetch_measurements(limit=20), key=lambda row: row["id"])
    assert rows[0]["verification_method"] == "manual"
    assert rows[0]["verification_note"] == "test"
    assert rows[1]["verification_method"] == "server"
    assert rows[2]["verification_method"] == "server"


def test_manual_verify_cli_dry_run_and_apply_requirements(tmp_path, monkeypatch, capsys):
    from tools import manual_verify

    store = SQLiteMeasurementStore(tmp_path / "cli.db")
    store.init_schema()
    store.insert_measurement(_record())
    monkeypatch.setattr(manual_verify, "load_config", lambda: {"database_path": str(store.db_path)})
    monkeypatch.setattr(manual_verify, "get_store", lambda config: store)
    monkeypatch.setattr("sys.argv", ["manual_verify.py"])
    assert manual_verify.main() == 0
    assert "Kuru çalıştırma" in capsys.readouterr().out
    assert store.fetch_measurements()[0]["is_verified"] == 0
    monkeypatch.setattr("sys.argv", ["manual_verify.py", "--apply"])
    with pytest.raises(SystemExit) as error:
        manual_verify.main()
    assert error.value.code == 2
    assert store.fetch_measurements()[0]["is_verified"] == 0


def test_consistency_checker_flags_bad_manual_note(tmp_path: Path):
    store = SQLiteMeasurementStore(tmp_path / "consistency.db")
    store.init_schema()
    store.insert_measurement(_record(verification_method="manual", verification_note=" ", is_verified=1))
    assert find_inconsistencies({"database_path": str(store.db_path), "verification_mode": "ssid"})


def test_post_model_rejects_verification_method():
    from backend.main import MeasurementCreate

    with pytest.raises(Exception):
        MeasurementCreate(device_hash="x", zone="Test", verification_method="manual")


def test_manual_verify_skips_backup_when_no_rows_match(tmp_path, monkeypatch, capsys):
    from tools import manual_verify

    store = SQLiteMeasurementStore(tmp_path / "empty.db")
    store.init_schema()
    monkeypatch.setattr(manual_verify, "load_config", lambda: {"database_path": str(store.db_path)})
    monkeypatch.setattr(manual_verify, "get_store", lambda config: store)
    monkeypatch.setattr(
        "sys.argv",
        ["manual_verify.py", "--apply", "--reason", "test", "--confirm-on-campus"],
    )
    assert manual_verify.main() == 0
    assert "yedek alınmadı" in capsys.readouterr().out
    assert not store.db_path.with_suffix(".manual-verify.bak").exists()
