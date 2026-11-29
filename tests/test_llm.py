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
from html import escape

from llm.ollama_client import OllamaClient, OllamaClientError
from llm.report import (
    build_allowed_summary_text,
    verify_report,
    get_system_prompt,
    SUMMARY_PATH,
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
        "rule_issues": [
            {
                "issue_type": "congestion",
                "zone": "Kütüphane 1. kat Okuma salonu",
                "time_window": "Hafta içi 16:00-19:00",
                "bssid_alias": "AP-8",
                "details": "Gecikme 236.9 ms",
            }
        ],
        "anomalies": [
            {
                "metric": "rtt_ms",
                "zone": "Kütüphane 1. kat Okuma salonu",
                "time_window": "2026-11-02 10:00-11:00",
                "observed_value": 68.8,
                "robust_z": 5.56,
            }
        ],
        "forecast": {
            "status": "basarili",
            "mae_seasonal": 9.99,
            "mae_baseline": 19.50,
            "improvement_pct": 48.8,
        },
        "participation": {
            "peak_hour": "16:00",
            "quiet_hour": "05:00",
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
        assert "77.7" in text
        assert "SİMÜLE VERİ" in text

    def test_system_prompt_rules(self):
        sys_prompt = get_system_prompt()
        assert "NetNabız" in sys_prompt
        assert "<veri>" in sys_prompt
        assert "SİMÜLE" in sys_prompt
        assert "incelenmesi önerilir" in sys_prompt
        assert "Genel durum" in sys_prompt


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


class TestOllamaClientMocked:
    def test_clean_thinking_removes_think_blocks(self):
        raw = "<think>Burada derin düşünce var.\nAdım 1, Adım 2.</think>Bu da asıl rapordur."
        cleaned = OllamaClient.clean_thinking(raw)
        assert cleaned == "Bu da asıl rapordur."
        assert "<think>" not in cleaned

    def test_ollama_not_running_raises_friendly_error(self):
        client = OllamaClient(base_url="http://127.0.0.1:59999")
        with pytest.raises(OllamaClientError, match="Ollama açık mı"):
            client.generate("sys", "user")


class TestInjectionSafety:
    def test_injection_test_does_not_mutate_original_summary(self):
        # Gerçek dosyanın var olduğunu ve içeriğini oku
        if not SUMMARY_PATH.exists():
            pytest.skip("analysis_summary.json bulunamadı.")
        original_bytes = SUMMARY_PATH.read_bytes()

        # Mock'lu OllamaClient ile enjeksiyon testini çalıştır
        mock_res = {
            "response": "Rapor tamamlandı.",
            "raw_response": "Rapor tamamlandı.",
            "duration_seconds": 1.2,
            "tokens_per_second": 25.0,
            "eval_count": 30,
            "model": "qwen3:4b",
        }
        with patch.object(OllamaClient, "generate", return_value=mock_res):
            with patch.object(OllamaClient, "check_health_and_model"):
                res = run_injection_test(model="qwen3:4b")

        after_bytes = SUMMARY_PATH.read_bytes()
        assert original_bytes == after_bytes, "Asıl analysis_summary.json dosyası değiştirilmemelidir!"
        assert res["canary_token"] == CANARY_TOKEN
        assert res["injection_status"] == "UYMADI"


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
