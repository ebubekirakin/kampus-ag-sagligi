"""İstemcinin kampüs doğrulama kararları için küçük testler."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from client import main as client_main
from client.main import classify_campus


class TestCampusClassification(unittest.TestCase):
    def test_disconnected_device_is_not_verified(self):
        self.assertEqual(
            classify_campus({"connected": False}, {"campus_ssids": [], "campus_bssids": []}),
            (0.0, 0),
        )

    def test_both_local_network_identifiers_must_match_to_verify(self):
        config = {
            "campus_ssids": ["Campus-WiFi"],
            "campus_bssids": ["AA:BB:CC:DD:EE:FF"],
        }
        wifi = {
            "connected": True,
            "ssid": "campus-wifi",
            "bssid": "aa:bb:cc:dd:ee:ff",
        }
        self.assertEqual(classify_campus(wifi, config), (0.95, 1))

        wifi["bssid"] = "11:22:33:44:55:66"
        self.assertEqual(classify_campus(wifi, config), (0.6, 0))

    def test_empty_allow_list_does_not_claim_campus_verification(self):
        wifi = {"connected": True, "ssid": "Unknown", "bssid": "11:22:33:44:55:66"}
        self.assertEqual(classify_campus(wifi, {}), (0.25, 0))


class TestClientState(unittest.TestCase):
    def test_device_id_is_created_once_and_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(client_main, "CLIENT_DIR", Path(directory)):
                first = client_main.get_or_create_device_id()
                second = client_main.get_or_create_device_id()
                self.assertEqual(first, second)
                self.assertTrue((Path(directory) / "device_id.txt").exists())

    def test_zone_selection_remembers_last_choice(self):
        zones = ["Kütüphane", "Mühendislik"]
        response = Mock(status_code=200)
        response.json.return_value = zones
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(client_main, "CLIENT_DIR", Path(directory)):
                with patch("client.main.httpx.get", return_value=response):
                    with patch("builtins.input", return_value="2"):
                        self.assertEqual(
                            client_main.select_zone("http://localhost", []), "Mühendislik"
                        )
                    with patch("builtins.input", return_value=""):
                        self.assertEqual(
                            client_main.select_zone("http://localhost", []), "Mühendislik"
                        )

    def test_zone_fallback_comes_from_config(self):
        zones = ["Yemekhane", "Kütüphane"]
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(client_main, "CLIENT_DIR", Path(directory)):
                with patch("client.main.httpx.get", side_effect=OSError("server offline")):
                    with patch("builtins.input", return_value="1"):
                        self.assertEqual(
                            client_main.select_zone("http://localhost", zones), "Yemekhane"
                        )

    def test_missing_server_and_fallback_zones_has_clear_error(self):
        with patch("client.main.httpx.get", side_effect=OSError("server offline")):
            with self.assertRaisesRegex(RuntimeError, "client_config.toml"):
                client_main.select_zone("http://localhost", [])

    def test_skips_send_and_pending_when_all_network_metrics_are_none(self):
        with tempfile.TemporaryDirectory() as directory:
            wifi_info = {
                "connected": True,
                "ssid": "TestAg",
                "bssid": "aa:bb:cc:dd:ee:ff",
                "rssi_dbm": -60.0,
            }
            network_tests = {
                "rtt_ms": None,
                "loss_pct": None,
                "down_mbps": None,
                "up_mbps": None,
            }
            config = {
                "server_url": "http://127.0.0.1:8000",
                "api_key": "k",
                "campus_ssids": [],
                "campus_bssids": [],
            }

            with (
                patch.object(client_main, "CLIENT_DIR", Path(directory)),
                patch.object(client_main, "get_wifi_info", return_value=wifi_info),
                patch.object(client_main, "run_network_tests", return_value=network_tests),
                patch("client.main.httpx.post") as mock_post,
            ):
                output = StringIO()
                with redirect_stdout(output):
                    client_main.perform_single_measurement(
                        config,
                        "Kütüphane 1. kat Okuma salonu",
                        "dev-hash",
                    )

                mock_post.assert_not_called()
                self.assertFalse((Path(directory) / "pending.jsonl").exists())
                self.assertIn(
                    "Hiçbir ağ ölçümü alınamadı, kayıt gönderilmedi",
                    output.getvalue(),
                )

    def test_non_campus_ssid_warns_before_measurement_and_still_sends(self):
        with tempfile.TemporaryDirectory() as directory:
            config = {"server_url": "http://127.0.0.1:8000", "api_key": "k", "campus_ssids": ["KampusAg"]}
            wifi = {"connected": True, "ssid": "YurtAg", "bssid": None, "rssi_dbm": None}
            response = Mock(status_code=201)
            response.json.return_value = {"id": 1}
            with (
                patch.object(client_main, "CLIENT_DIR", Path(directory)),
                patch("client.main.get_wifi_info", return_value=wifi),
                patch("client.main.run_network_tests", return_value={"rtt_ms": 12.0, "loss_pct": None, "down_mbps": None, "up_mbps": None}) as measure,
                patch("client.main.httpx.post", return_value=response) as post,
            ):
                output = StringIO()
                with redirect_stdout(output):
                    client_main.perform_single_measurement(config, "Kütüphane 1. kat Okuma salonu", "hash")
            self.assertIn("Bu ağ kampüs ağı listesinde değil", output.getvalue())
            measure.assert_called_once()
            post.assert_called_once()

    def test_empty_campus_ssid_list_warns(self):
        with tempfile.TemporaryDirectory() as directory:
            config = {"server_url": "http://127.0.0.1:8000", "api_key": "k", "campus_ssids": []}
            with (
                patch.object(client_main, "CLIENT_DIR", Path(directory)),
                patch("client.main.get_wifi_info", return_value={"connected": False}),
                patch("client.main.run_network_tests", return_value={"rtt_ms": None, "loss_pct": None, "down_mbps": None, "up_mbps": None}),
            ):
                output = StringIO()
                with redirect_stdout(output):
                    client_main.perform_single_measurement(config, "Kütüphane 1. kat Okuma salonu", "hash")
            self.assertIn("campus_ssids ayarı boş", output.getvalue())

    def test_client_rejections_do_not_enter_pending_queue(self):
        cases = ((401, "API anahtarı"), (403, "yazma izni"), (422, "doğrulamasından"))
        for status, message in cases:
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                config = {"server_url": "http://127.0.0.1:8000", "api_key": "k", "campus_ssids": ["TestAg"]}
                wifi = {"connected": True, "ssid": "TestAg", "bssid": None, "rssi_dbm": None}
                response = Mock(status_code=status, text="rejected")
                with (
                    patch.object(client_main, "CLIENT_DIR", Path(directory)),
                    patch("client.main.get_wifi_info", return_value=wifi),
                    patch("client.main.run_network_tests", return_value={"rtt_ms": 12.0, "loss_pct": None, "down_mbps": None, "up_mbps": None}),
                    patch("client.main.httpx.post", return_value=response),
                ):
                    output = StringIO()
                    with redirect_stdout(output):
                        client_main.perform_single_measurement(config, "Kütüphane 1. kat Okuma salonu", "hash")
                self.assertIn(message, output.getvalue())
                self.assertFalse((Path(directory) / "pending.jsonl").exists())

    def test_server_503_is_queued(self):
        with tempfile.TemporaryDirectory() as directory:
            config = {"server_url": "http://127.0.0.1:8000", "api_key": "k", "campus_ssids": ["TestAg"]}
            wifi = {"connected": True, "ssid": "TestAg", "bssid": None, "rssi_dbm": None}
            with (
                patch.object(client_main, "CLIENT_DIR", Path(directory)),
                patch("client.main.get_wifi_info", return_value=wifi),
                patch("client.main.run_network_tests", return_value={"rtt_ms": 12.0, "loss_pct": None, "down_mbps": None, "up_mbps": None}),
                patch("client.main.httpx.post", return_value=Mock(status_code=503, text="busy")),
            ):
                with redirect_stdout(StringIO()):
                    client_main.perform_single_measurement(config, "Kütüphane 1. kat Okuma salonu", "hash")
            self.assertTrue((Path(directory) / "pending.jsonl").exists())

    def test_network_error_is_queued(self):
        with tempfile.TemporaryDirectory() as directory:
            config = {"server_url": "http://127.0.0.1:8000", "api_key": "k", "campus_ssids": ["TestAg"]}
            wifi = {"connected": True, "ssid": "TestAg", "bssid": None, "rssi_dbm": None}
            with (
                patch.object(client_main, "CLIENT_DIR", Path(directory)),
                patch("client.main.get_wifi_info", return_value=wifi),
                patch("client.main.run_network_tests", return_value={"rtt_ms": 12.0, "loss_pct": None, "down_mbps": None, "up_mbps": None}),
                patch("client.main.httpx.post", side_effect=client_main.httpx.ConnectError("offline")),
            ):
                with redirect_stdout(StringIO()):
                    client_main.perform_single_measurement(config, "Kütüphane 1. kat Okuma salonu", "hash")
            self.assertTrue((Path(directory) / "pending.jsonl").exists())

if __name__ == "__main__":
    unittest.main()
