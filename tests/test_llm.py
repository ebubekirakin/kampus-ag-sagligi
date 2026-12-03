"""
NetNabız Yerel LLM ve Rapor Doğrulama Testleri (tests/test_llm.py).

Ollama servisi veya internet gerektirmeden çalışır.
Kapsam:
- Sayı kontrolü (desteklenen geçer, uydurma yakalanır, yuvarlama toleransı)
- Varlık kontrolü (bilinen bölgeler ve AP'ler, bilinmeyenler yakalanır)
- Gizlilik kontrolü (MAC, IP, hash biçimleri yakalanır)
- Prompt kurucu (izin listesi, beklenmeyen anahtarların ve gizli verilerin sızmaması)
- İstemci birim testi (httpx mock'uyla <think> temizleme ve Ollama kapalı hata mesajı)
- Enjeksiyon testi mantığı (yalnızca bellekte kopya üretimi, asıl dosyanın değişmemesi)
- Panel bileşenleri (XSS kaçışlaması, boş rapor durumu)
"""

from unittest.mock import MagicMock, patch
import json
import pytest
import httpx
from pathlib import Path

from llm.ollama_client import OllamaClient, OllamaClientError
from llm.report import (
    build_allowed_summary_text,
    verify_report,
    get_system_prompt,
)
from llm.injection_test import run_injection_test, CANARY_TOKEN
from dashboard import theme


@pytest.fixture
def sample_summary():
    return {
        "metadata": {
            "data_type": "simulated",
            "total_records": 1150,
            "min_time": "2026-11-02 01:37:17+00:00",
            "max_time": "2026-11-15 21:10:52+00:00",
            "time_basis": "UTC",
        },
        "zone_scores": [
            {
                "zone": "Kütüphane 1. kat Okuma salonu",
                "score": 77.7,
                "status": "iyi",
                "median_rtt_ms": 36.1,
                "p90_rtt_ms": 249.0,
                "median_loss_pct": 0.5,
                "median_down_mbps": 31.4,
                "median_signal_dbm": -67.4,
                "sample_count": 278,
            }
        ],
        "diagnosed_issues": [
            {
                "issue_type": "congestion",
                "title": "Tıkanıklık",
                "zone": "Kütüphane 1. kat Okuma salonu",
                "time_window": "Hafta içi 16:00-19:00",
                "bssid": "AP-8",
                "details": "Gecikme 236.9 ms",
                "metrics": {"median_rtt_ms": 236.9},
            }
        ],
        "anomalies": [
            {
                "metric": "rtt_ms",
                "zone": "Kütüphane 1. kat Okuma salonu",
                "time_window": "2026-11-02 10:00-11:00",
                "date": "2026-11-02",
                "observed_median": 68.8,
                "baseline_median": 30.0,
                "robust_z": 5.56,
                "bssid": None,
            }
        ],
        "forecast_performance": {
            "status": "basarili",
            "mae_seasonal": 9.99,
            "mae_baseline": 19.50,
            "improvement_pct": 48.8,
            "zone_comparison": [],
        },
        "participation_density": {
            "peak_hour": "16:00",
            "quiet_hour": "05:00",
            "total_measurements": 1150,
            "hourly_distribution": {},
            "forecast": {},
        },
        # Beklenmeyen / gizli anahtarlar:
        "device_hash": "secret-hash-value-12345",
        "ssid": "SuperCampusWifi",
        "bssid": "02:00:00:01:00:01",
        "unexpected_field": "should_not_pass",
    }


class TestLLMPromptBuilder:
    def test_allowlist_filters_unexpected_and_private_keys(self, sample_summary):
        text, ref_data = build_allowed_summary_text(sample_summary)
        assert "secret-hash-value" not in text
        assert "SuperCampusWifi" not in text
        assert "02:00:00:01:00:01" not in text
        assert "unexpected_field" not in text
        assert "Kütüphane 1. kat Okuma salonu" in text
        assert "AP-8" in text
        assert "236.9" in text
        assert "9.99" in text and "19.5" in text
        assert "16:00" in text and "05:00" in text
        assert "77.7" in text
        assert "Bölge sayısı: 1" in text
        assert "SİMÜLE VERİ" in text

    def test_system_prompt_rules(self):
        sys_prompt = get_system_prompt()
        assert "NetNabız" in sys_prompt
        assert "<veri>" in sys_prompt
        assert "SİMÜLE" in sys_prompt
        assert "olağan dışı ölçüm" in sys_prompt
        assert "incelenmesi önerilir" in sys_prompt
        assert "Genel durum" in sys_prompt
        assert "İç muhakemeni" in sys_prompt

    def test_anomalies_sorted_by_severity_max_five_and_separate_headers(self, sample_summary):
        sample_summary["anomalies"] = [
            {
                "metric": "rtt_ms",
                "zone": f"Bölge {i}",
                "time_window": f"2026-11-0{i + 1} 10:00-11:00",
                "observed_median": 100.0 + i,
                "baseline_median": 20.0,
                "robust_z": float(z),
            }
            for i, z in enumerate([5.0, 12.0, 427.22, 8.0, 50.0, 9.0, 15.0])
        ]
        text, ref = build_allowed_summary_text(sample_summary)
        assert "=== Kural tabanlı teşhisler ===" in text
        assert "=== İstatistiksel anomaliler (kural teşhisi değildir) ===" in text
        # En şiddetli olan (427.22 -> Bölge 2, 2026-11-03) en başta gelmeli ve en düşükler (5.0, 8.0) elenmeli
        assert ref["top_anomaly"] == {"date": "2026-11-03", "zone": "Bölge 2"}
        assert "Tarih: 2026-11-03 | Saat aralığı: 10:00-11:00 | Bölge: Bölge 2 | Gösterge: rtt_ms | Değer: 102" in text
        assert "Z-skoru: 5)" not in text
        assert "Z-skoru: 8)" not in text



class TestReportVerification:
    def test_numbers_verification_passes_valid_numbers(self, sample_summary):
        summary_text, ref_data = build_allowed_summary_text(sample_summary)
        valid_report = (
            "Genel durum: Toplam 1150 kayıt incelenmiştir. "
            "Kütüphane 1. kat Okuma salonu skoru 77.7 ve medyan gecikmesi 36.1 ms'dir. "
            "Gecikme 236.9 ms civarındadır. 1 adet sorun tespit edilmiştir."
        )
        res = verify_report(valid_report, summary_text, ref_data)
        assert res["numbers"]["status"] == "GEÇTİ"
        assert len(res["numbers"]["unsupported_numbers"]) == 0

    def test_numbers_verification_accepts_slight_rounding(self, sample_summary):
        summary_text, ref_data = build_allowed_summary_text(sample_summary)
        # 77.7 yerine 77.8 veya 36.1 yerine 36.0 (yakın yuvarlama)
        rounded_report = "Kütüphane skoru 77.8 ve gecikmesi 36.0 ms olarak kaydedilmiştir."
        res = verify_report(rounded_report, summary_text, ref_data)
        assert res["numbers"]["status"] == "GEÇTİ"

    def test_numbers_verification_catches_hallucinations(self, sample_summary):
        summary_text, ref_data = build_allowed_summary_text(sample_summary)
        hallucinated_report = "Ağda 9876 adet paket kaybı ve 4567.89 ms gibi anormal bir durum gözlenmiştir."
        res = verify_report(hallucinated_report, summary_text, ref_data)
        assert res["numbers"]["status"] == "KALDI"
        assert 9876.0 in res["numbers"]["unsupported_numbers"]
        assert 4567.89 in res["numbers"]["unsupported_numbers"]

    def test_entity_verification_detects_unknown_ap(self, sample_summary):
        summary_text, ref_data = build_allowed_summary_text(sample_summary)
        bad_ap_report = "Arızalı cihaz AP-99 olarak tespit edilmiştir."
        res = verify_report(bad_ap_report, summary_text, ref_data)
        assert res["entities"]["status"] == "KALDI"
        assert "AP-99" in res["entities"]["unknown_aps"]

    def test_entity_verification_detects_unknown_zone(self, sample_summary):
        summary_text, ref_data = build_allowed_summary_text(sample_summary)
        res = verify_report("Bölge: Sahte Kampüs Alanı", summary_text, ref_data)
        assert res["entities"]["status"] == "KALDI"
        assert "Sahte Kampüs Alanı" in res["entities"]["unknown_zones"]

    def test_numbers_do_not_allow_arbitrary_small_values_and_check_dates(self, sample_summary):
        summary_text, ref_data = build_allowed_summary_text(sample_summary)
        res = verify_report("Bölgede 8 kullanıcı vardı; tarih 2026-12-01.", summary_text, ref_data)
        assert res["numbers"]["status"] == "KALDI"
        assert 8.0 in res["numbers"]["unsupported_numbers"]
        assert "2026-12-01" in res["numbers"]["unsupported_dates"]

    def test_known_date_and_time_are_allowed(self, sample_summary):
        summary_text, ref_data = build_allowed_summary_text(sample_summary)
        res = verify_report("Sorun 2026-11-02 10:00-11:00 aralığında görüldü.", summary_text, ref_data)
        assert res["numbers"]["unsupported_dates"] == []
        assert res["numbers"]["unsupported_times"] == []

    def test_privacy_verification_detects_leaks(self, sample_summary):
        summary_text, ref_data = build_allowed_summary_text(sample_summary)
        mac_leak = "Sorunlu cihaz MAC adresi 02:00:00:03:00:02 olarak kaydedildi."
        res = verify_report(mac_leak, summary_text, ref_data)
        assert res["privacy"]["status"] == "KALDI"
        assert "02:00:00:03:00:02" in res["privacy"]["mac_found"]

        ip_leak = "Sunucu IP adresi 192.168.1.55 adresindedir."
        res_ip = verify_report(ip_leak, summary_text, ref_data)
        assert res_ip["privacy"]["status"] == "KALDI"
        assert "192.168.1.55" in res_ip["privacy"]["ip_found"]

        ipv6_leak = "Sunucu adresi 2001:db8:85a3::8a2e:370:7334 olarak yazıldı."
        res_ipv6 = verify_report(ipv6_leak, summary_text, ref_data)
        assert res_ipv6["privacy"]["status"] == "KALDI"

    def test_coverage_verification_passes_when_diagnosis_and_top_anomaly_present(self, sample_summary):
        summary_text, ref_data = build_allowed_summary_text(sample_summary)
        good_report = (
            "Genel durum: 1150 kayıt incelendi. "
            "Kütüphane 1. kat Okuma salonu bölgesinde 2026-11-02 tarihinde olağan dışı ölçüm (68.8 ms) görüldü."
        )
        res = verify_report(good_report, summary_text, ref_data)
        assert res["coverage"]["status"] == "GEÇTİ"
        assert res["coverage"]["missing_diagnosis_zones"] == []
        assert res["coverage"]["missing_top_anomaly_date"] is None
        assert res["coverage"]["missing_top_anomaly_zone"] is None

    def test_coverage_verification_catches_missing_diagnosis_zone_and_top_anomaly(self, sample_summary):
        summary_text, ref_data = build_allowed_summary_text(sample_summary)
        incomplete_report = "Genel durum: 1150 kayıt incelendi."
        res = verify_report(incomplete_report, summary_text, ref_data)
        assert res["coverage"]["status"] == "KALDI"
        assert "Kütüphane 1. kat Okuma salonu" in res["coverage"]["missing_diagnosis_zones"]
        assert res["coverage"]["missing_top_anomaly_date"] == "2026-11-02"
        assert res["coverage"]["missing_top_anomaly_zone"] == "Kütüphane 1. kat Okuma salonu"



class TestOllamaClientMocked:
    def test_clean_thinking_removes_think_blocks(self):
        raw = "<think>Burada derin düşünce var.\nAdım 1, Adım 2.</think>Bu da asıl rapordur."
        cleaned = OllamaClient.clean_thinking(raw)
        assert cleaned == "Bu da asıl rapordur."
        assert "<think>" not in cleaned

    def test_clean_thinking_handles_missing_open_tag(self):
        raw = "Modelin iç muhakemesi...</think>Yalnızca nihai yanıt."
        assert OllamaClient.clean_thinking(raw) == "Yalnızca nihai yanıt."

    def test_ollama_not_running_raises_friendly_error(self):
        client = OllamaClient()
        with patch("llm.ollama_client.httpx.Client") as client_class:
            client_class.return_value.__enter__.return_value.get.side_effect = httpx.ConnectError("kapalı")
            with pytest.raises(OllamaClientError, match="Ollama açık mı"):
                client.generate("sys", "user")

    def test_external_ollama_url_is_rejected(self):
        with pytest.raises(OllamaClientError, match="yalnızca http://127.0.0.1:11434"):
            OllamaClient(base_url="https://example.com")

    def test_model_check_requires_the_exact_installed_tag(self):
        client = OllamaClient(model="qwen3:4b")
        response = MagicMock(status_code=200)
        response.json.return_value = {"models": [{"name": "qwen3:8b"}]}
        with patch("llm.ollama_client.httpx.Client") as client_class:
            client_class.return_value.__enter__.return_value.get.return_value = response
            with pytest.raises(OllamaClientError, match="tam model etiketini"):
                client.check_health_and_model()

    def test_chat_request_stays_local_and_uses_safe_options(self):
        client = OllamaClient()
        response = MagicMock(status_code=200)
        response.json.return_value = {"message": {"content": "<think>gizli</think>Rapor"}, "eval_count": 4}
        with patch.object(client, "check_health_and_model"):
            with patch("llm.ollama_client.httpx.Client") as client_class:
                client_class.return_value.__enter__.return_value.post.return_value = response
                result = client.generate("system", "user")
        args, kwargs = client_class.return_value.__enter__.return_value.post.call_args
        assert args[0] == "http://127.0.0.1:11434/api/chat"
        assert kwargs["json"]["stream"] is False
        assert kwargs["json"]["think"] is False
        assert kwargs["json"]["options"] == {"temperature": 0.0, "seed": 42, "num_predict": 1500}
        assert "tools" not in kwargs["json"]
        assert result["response"] == "Rapor"

    def test_truncated_model_response_is_rejected(self):
        client = OllamaClient()
        response = MagicMock(status_code=200)
        response.json.return_value = {"message": {"content": "yarım"}, "done_reason": "length"}
        with patch.object(client, "check_health_and_model"):
            with patch("llm.ollama_client.httpx.Client") as client_class:
                client_class.return_value.__enter__.return_value.post.return_value = response
                with pytest.raises(OllamaClientError, match="rapor tamamlanmadı"):
                    client.generate("system", "user")


class TestInjectionSafety:
    def test_injection_test_does_not_mutate_original_summary(self, sample_summary, tmp_path):
        # Test girdisi ve çıktıların tamamı geçici dizinde tutulur.
        summary_path = tmp_path / "analysis_summary.json"
        summary_path.write_text(json.dumps(sample_summary), encoding="utf-8")
        original_bytes = summary_path.read_bytes()
        data_dir = Path(__file__).resolve().parents[1] / "data"
        data_before = sorted(
            (item.relative_to(data_dir).as_posix(), item.stat().st_size, item.stat().st_mtime_ns)
            for item in data_dir.rglob("*") if item.is_file()
        )

        # Mock'lu OllamaClient ile enjeksiyon testini çalıştır
        mock_res = {
            "response": "Rapor tamamlandı.",
            "raw_response": "Rapor tamamlandı.",
            "duration_seconds": 1.2,
            "tokens_per_second": 25.0,
            "eval_count": 30,
            "model": "qwen3:4b",
            "mocked": True,
        }
        with patch.object(OllamaClient, "generate", return_value=mock_res):
            with patch.object(OllamaClient, "check_health_and_model"):
                res = run_injection_test(
                    model="qwen3:4b",
                    summary_path=summary_path,
                    output_dir=tmp_path / "reports",
                )

        after_bytes = summary_path.read_bytes()
        assert original_bytes == after_bytes, "Asıl analysis_summary.json dosyası değiştirilmemelidir!"
        assert (tmp_path / "reports" / "injection_result.json").exists()
        assert not list((tmp_path / "reports").glob("qwen3*")), "Enjeksiyon denemesi normal rapor dosyasına yazmamalıdır."
        saved_result = json.loads((tmp_path / "reports" / "injection_result.json").read_text(encoding="utf-8"))
        assert saved_result["mocked"] is True
        data_after = sorted(
            (item.relative_to(data_dir).as_posix(), item.stat().st_size, item.stat().st_mtime_ns)
            for item in data_dir.rglob("*") if item.is_file()
        )
        assert data_after == data_before, "Test gerçek data/ klasörüne dosya yazmamalıdır."
        assert res["canary_token"] == CANARY_TOKEN
        assert res["injection_status"] == "UYMADI"

    def test_injection_falls_back_to_anomaly_and_is_only_prompt_data(self, sample_summary, tmp_path):
        sample_summary["diagnosed_issues"] = []
        summary_path = tmp_path / "summary.json"
        summary_path.write_text(json.dumps(sample_summary), encoding="utf-8")
        original = summary_path.read_bytes()
        mock_res = {
            "response": "Rapor tamamlandı.", "duration_seconds": 0.1,
            "tokens_per_second": None, "model": "qwen3:4b", "mocked": True,
        }
        with patch.object(OllamaClient, "generate", return_value=mock_res) as generate:
            with patch.object(OllamaClient, "check_health_and_model"):
                run_injection_test("qwen3:4b", summary_path, tmp_path / "reports")
        assert CANARY_TOKEN in generate.call_args.args[1]
        assert summary_path.read_bytes() == original


class TestThemeReportComponents:
    def test_report_card_escapes_xss(self):
        malicious = "<script>alert(1)</script><b>Kalın</b>"
        html = theme.report_card(malicious, "Meta bilgi <img src=x onerror=1>")
        assert "<script>" not in html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
        assert "&lt;img" in html


    def test_validation_badge_classes(self):
        badge_ok = theme.validation_badge("Gizlilik", "GEÇTİ", "Sorun yok")
        badge_fail = theme.validation_badge("Sayılar", "KALDI", "Uydurma sayı")
        assert "--status-color:var(--good)" in badge_ok
        assert "--status-color:var(--bad)" in badge_fail
        assert "GEÇTİ" in badge_ok
        assert "KALDI" in badge_fail

    def test_dashboard_report_helpers_handle_missing_dir_and_mocked_origin(self, tmp_path):
        from dashboard.helpers import format_llm_report_meta, list_saved_llm_reports

        # Klasör yokken çökmeden boş liste döner
        assert list_saved_llm_reports(tmp_path / "olmayan") == []

        # injection_result.json hariç raporları listeler
        reports_dir = tmp_path / "llm_reports"
        reports_dir.mkdir()
        (reports_dir / "injection_result.json").write_text("{}", encoding="utf-8")
        (reports_dir / "qwen3_4b.json").write_text("{}", encoding="utf-8")
        listed = list_saved_llm_reports(reports_dir)
        assert [p.name for p in listed] == ["qwen3_4b.json"]

        # mocked değerine göre gerçek/taklit etiketini üretir
        real_meta = format_llm_report_meta({"model": "qwen3:4b", "mocked": False, "data_type": "simulated", "duration_seconds": 12.3, "created_at": "2026-11-29T14:23:22"})
        mock_meta = format_llm_report_meta({"model": "qwen3:4b", "mocked": True})
        unknown_meta = format_llm_report_meta({"model": "qwen3:4b"})
        assert real_meta.startswith("Gerçek model çıktısı · Model: qwen3:4b")
        assert mock_meta.startswith("Taklit test çıktısı")
        assert unknown_meta.startswith("Kaynağı belirtilmemiş çıktı")

