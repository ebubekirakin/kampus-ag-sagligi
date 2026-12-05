"""Geçici SQLite dosyasında büyük tablo ve WAL okuma davranışını ölçer."""

import tempfile
import time
import tracemalloc
from pathlib import Path
import contextlib
import gc
import io
import json
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storage.sqlite_store import INSERT_COLUMNS, SQLiteMeasurementStore


def make_values(index: int) -> tuple:
    """Tekrarlanabilir, gizli olmayan test satırı üretir."""
    record = {
        "device_hash": f"qa-hash-{index}",
        "source": "desktop",
        "ssid": None,
        "bssid": None,
        "rssi_dbm": -60.0,
        "rtt_ms": 25.0 + index % 10,
        "loss_pct": 0.0,
        "down_mbps": 40.0,
        "up_mbps": 10.0,
        "building": "Test Binası",
        "floor": "1. Kat",
        "zone": "Test Bölgesi",
        "campus_confidence": 1.0,
        "is_verified": 1,
        "is_simulated": 1,
        "timestamp": "2026-11-20T10:00:00+00:00",
    }
    return tuple(record[name] for name in INSERT_COLUMNS)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="netnabiz-qa-storage-") as temporary:
        store = SQLiteMeasurementStore(Path(temporary) / "scale.db")
        store.init_schema()
        sql = (
            f"INSERT INTO measurements ({', '.join(INSERT_COLUMNS)}) "
            f"VALUES ({', '.join(['?'] * len(INSERT_COLUMNS))})"
        )
        started = time.perf_counter()
        with store._write_connection() as connection:
            connection.executemany(sql, (make_values(i) for i in range(50_000)))
        insert_seconds = time.perf_counter() - started

        tracemalloc.start()
        started = time.perf_counter()
        frame = store.load_dataframe(data_kind="all", verified_only=False)
        load_seconds = time.perf_counter() - started
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        frame_bytes = int(frame.memory_usage(index=True, deep=True).sum())
        print(
            f"50k rows: rows={len(frame)}, columns={len(frame.columns)}, "
            f"insert={insert_seconds:.2f}s, load_dataframe={load_seconds:.2f}s, "
            f"python_peak={peak_bytes / 1024 / 1024:.1f}MiB, "
            f"dataframe={frame_bytes / 1024 / 1024:.1f}MiB"
        )
        del frame
        gc.collect()

        # Analiz boru hattını da aynı geçici DB ile çalıştır; özet çıktısını
        # geçici klasöre yönlendirerek gerçek data/ dosyalarını koru.
        project_root = Path(__file__).resolve().parents[2]
        config_text = (project_root / "config.example.toml").read_text(encoding="utf-8")
        config_text = config_text.replace(
            'database_path = "data/netnabiz.db"',
            f'database_path = "{(Path(temporary) / "scale.db").as_posix()}"',
        )
        config_path = Path(temporary) / "scale-config.toml"
        config_path.write_text(config_text, encoding="utf-8")
        os.environ["NETNABIZ_CONFIG"] = str(config_path)
        from backend.config import load_config
        load_config.cache_clear()
        import analytics.run as analysis_runner

        def save_temp_summary(summary, alias_map):
            summary_path = Path(temporary) / "analysis_summary.json"
            summary_path.write_text(json.dumps(summary), encoding="utf-8")
            return summary_path, Path(temporary) / "ap_alias_map.json"

        analysis_runner.save_summary_files = save_temp_summary
        started = time.perf_counter()
        with contextlib.redirect_stdout(io.StringIO()):
            analysis_status = analysis_runner.run_pipeline("all", verified_only=False)
        print(
            f"50k satırlık analytics.run: status={analysis_status}; "
            f"elapsed={time.perf_counter() - started:.2f}s; DB=temp"
        )

        # AppTest panel betiğini de çalıştırır; tarayıcı veya dış servis gerekmez.
        try:
            from streamlit.testing.v1 import AppTest

            started = time.perf_counter()
            app_test = AppTest.from_file(str(project_root / "dashboard" / "app.py"))
            app_test.run(timeout=90)
            elapsed = time.perf_counter() - started
            print(
                f"50k satırlı panel AppTest: elapsed={elapsed:.2f}s; "
                f"exceptions={len(app_test.exception)}; DB=temp"
            )
            if app_test.exception:
                raise RuntimeError("Panel AppTest Streamlit exception üretti.")
        except Exception as error:
            print(f"50k satırlı panel AppTest: doğrulanamadı ({type(error).__name__}: {error})")
            raise

        # WAL'da yazılmamış işlem varken okuma son commit edilmiş görünümü alır.
        with store._write_connection() as writer:
            writer.execute(
                "INSERT INTO measurements (device_hash, zone, timestamp) VALUES (?, ?, ?)",
                ("qa-uncommitted", "Test Bölgesi", "2026-11-20T10:01:00Z"),
            )
            reader = store._get_ro_connection()
            try:
                visible = reader.execute("SELECT COUNT(*) FROM measurements").fetchone()[0]
                print(f"WAL sırasında salt okunur SELECT: başarılı; görünen={visible}")
            finally:
                reader.close()

        # Ayrı geçici DB'de iki eşzamanlı yazıcının busy_timeout davranışını sınar.
        lock_store = SQLiteMeasurementStore(
            Path(temporary) / "lock.db", busy_timeout_ms=200, wal_mode=True
        )
        lock_store.init_schema()
        with lock_store._write_connection() as writer:
            writer.execute(
                "INSERT INTO measurements (device_hash, zone, timestamp) VALUES (?, ?, ?)",
                ("qa-lock-owner", "Test Bölgesi", "2026-11-20T10:00:00Z"),
            )
            started = time.perf_counter()
            try:
                lock_store.insert_measurement({
                    "device_hash": "qa-lock-contender",
                    "zone": "Test Bölgesi",
                    "timestamp": "2026-11-20T10:01:00Z",
                })
                print("Eşzamanlı yazıcı: işlem tamamlandı")
            except Exception as error:
                print(
                    f"Eşzamanlı yazıcı: {type(error).__name__}; "
                    f"bekleme={time.perf_counter() - started:.2f}s"
                )
        load_config.cache_clear()
        del analysis_runner, lock_store, store
        gc.collect()


if __name__ == "__main__":
    main()
