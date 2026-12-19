"""Sonuç paketi üreticisinin güvenli çıktı ve hesaplama bağlantısı testleri."""

import csv
import json
import xml.etree.ElementTree as ET

import pandas as pd

import tools.make_results as pack
from analytics.forecast import evaluate_forecast
from analytics.rules import calculate_zone_scores


def _sample_frame() -> pd.DataFrame:
    rows = []
    for index in range(72):
        dt = pd.Timestamp("2026-01-01T00:00:00Z") + pd.Timedelta(hours=index)
        rows.append({
            "id": index + 1, "device_hash": "device-private-marker", "source": "desktop",
            "ssid": "SSID_PRIVATE_MARKER", "bssid": "aa:bb:cc:dd:ee:ff", "rssi_dbm": -60,
            "rtt_ms": 20 + index % 9, "loss_pct": 0.2, "down_mbps": 60,
            "up_mbps": 10, "building": "Örnek", "floor": "1. kat", "zone": "Örnek 1. kat Alan",
            "campus_confidence": 1.0, "is_verified": 1, "is_simulated": 1,
            "timestamp": dt.isoformat(), "dt_utc": dt, "dt": dt,
            "hour": dt.hour, "is_weekend": dt.day_of_week >= 5, "day_str": dt.strftime("%Y-%m-%d"),
        })
    return pd.DataFrame(rows)


class _FakeStore:
    def count_summary(self, data_kind="all"):
        return {"total": 72, "verified": 72, "unverified": 0, "simulated": 72, "real": 0}


def _patch_pipeline(monkeypatch, frame: pd.DataFrame, data_type="simulated"):
    config = {"zones": ["Örnek 1. kat Alan"], "analytics": {"min_samples": 20, "forecast_test_days": 1}}
    monkeypatch.setattr(pack, "load_config", lambda: config)
    monkeypatch.setattr(pack, "get_store", lambda _config: _FakeStore())
    monkeypatch.setattr(pack, "load_measurements", lambda **_kwargs: (frame.copy(), {
        "total_records": len(frame), "data_type": data_type, "verified_only": True,
        "utc_offset_hours": 0, "min_time": frame.dt.min() if not frame.empty else None,
        "max_time": frame.dt.max() if not frame.empty else None,
    }))
    monkeypatch.setattr(pack, "evaluate_detection", lambda **_kwargs: {
        "results": [], "related_findings": [], "false_positives": [],
    })
    return config


def test_pack_tables_match_analytics_and_svg_is_valid(tmp_path, monkeypatch):
    frame = _sample_frame()
    config = _patch_pipeline(monkeypatch, frame)
    expected_scores = calculate_zone_scores(frame, config)
    expected_forecast = evaluate_forecast(frame, config)
    output_dir = tmp_path / "pack"
    output_dir.mkdir()
    (output_dir / "yuk_testi.svg").write_text("old load graph", encoding="utf-8")
    (output_dir / "yuk_testi_grafik.md").write_text("old figure caption", encoding="utf-8")

    files = pack.build_pack("simulated", output_dir)
    with (tmp_path / "pack" / "bolge_skorlari.csv").open(encoding="utf-8-sig") as file:
        score_rows = list(csv.DictReader(file))
    with (tmp_path / "pack" / "tahmin.csv").open(encoding="utf-8-sig") as file:
        forecast_rows = list(csv.DictReader(file))
    assert score_rows[0]["Skor"] == f"{expected_scores[0]['score']:.1f}"
    if expected_forecast["zone_comparison"]:
        assert float(forecast_rows[0]["Mevsimsel MAE (ms)"]) == expected_forecast["zone_comparison"][0]["mae_seasonal"]
    svg_paths = [path for path in files if path.suffix == ".svg"]
    assert len(svg_paths) == 4
    for path in svg_paths:
        ET.parse(path)
    combined = "\n".join(path.read_text(encoding="utf-8") for path in files)
    assert "simulated" in combined
    assert "SSID_PRIVATE_MARKER" not in combined
    assert "aa:bb:cc:dd:ee:ff" not in combined
    assert "device-private-marker" not in combined
    assert not pack.privacy_scan(files, ["SSID_PRIVATE_MARKER"])
    assert "# Bölge skorları" in (tmp_path / "pack" / "bolge_skorlari.md").read_text(encoding="utf-8")
    assert "Şekil 1:" in (tmp_path / "pack" / "bolge_skorlari_grafik.md").read_text(encoding="utf-8")
    assert "| simulated | Veri yok |" in (output_dir / "yuk_testi.md").read_text(encoding="utf-8")
    assert not (output_dir / "yuk_testi.svg").exists()
    assert not (output_dir / "yuk_testi_grafik.md").exists()


def test_load_chart_scales_proportionally_and_rounds(tmp_path):
    pack._chart_load(tmp_path, "simulated", [
        {"wal": True, "rps": 271.28},
        {"wal": False, "rps": 135.64},
    ])
    svg = (tmp_path / "yuk_testi.svg").read_text(encoding="utf-8")
    assert 'width="500.0"' in svg
    assert 'width="250.0"' in svg
    assert "271.3 istek/sn" in svg
    assert "135.6 istek/sn" in svg
    assert "Şekil 5:" in (tmp_path / "yuk_testi_grafik.md").read_text(encoding="utf-8")


def test_empty_real_data_creates_informative_pack(tmp_path, monkeypatch):
    frame = pd.DataFrame(columns=_sample_frame().columns)
    _patch_pipeline(monkeypatch, frame, "real")
    pack.build_pack("real", tmp_path / "empty-real")
    text = (tmp_path / "empty-real" / "tez_rakamlari.md").read_text(encoding="utf-8")
    assert "Henüz doğrulanmış gerçek veri yok" in text
    assert "Veri türü: real" in (tmp_path / "empty-real" / "manifest.md").read_text(encoding="utf-8")
    assert not (tmp_path / "empty-real" / "bolge_skorlari.csv").exists()


def test_mocked_llm_record_is_excluded(tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "fake.json").write_text(json.dumps({"model": "test-model", "mocked": True, "report_text": "DO_NOT_COPY"}), encoding="utf-8")
    (reports / "real.json").write_text(json.dumps({"model": "test-model", "mocked": False, "data_type": "simulated", "duration_seconds": 2, "tokens_per_second": 3, "validation": {}}), encoding="utf-8")
    rows, warnings = pack._load_llm(tmp_path, "simulated", reports)
    assert len(rows) == 1
    assert rows[0]["mocked"] is False
    assert "mocked=true" in " ".join(warnings)
    assert "DO_NOT_COPY" not in json.dumps(rows)


def test_output_title_and_privacy_patterns(tmp_path):
    pack._write_table(tmp_path, "sample", "Örnek", ["Alan"], [{"Alan": "değer"}], "all", "test", "sınırlılık")
    assert "Veri türü: all" in (tmp_path / "sample.md").read_text(encoding="utf-8")
    (tmp_path / "unsafe.txt").write_text("aa:bb:cc:dd:ee:ff 192.168.0.1 " + "a" * 40, encoding="utf-8")
    assert pack.privacy_scan([tmp_path / "unsafe.txt"])
