"""İstemci ağ ölçümlerini ve çevrimdışı kuyruğu localhost'ta sınar."""

import builtins
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import socket
import threading
import time
import tempfile
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from client import main as client_main
from client.network_tests import (
    measure_download_speed,
    measure_tcp_latency_and_loss,
    measure_upload_speed,
)


ZONE = "Kütüphane 1. kat Okuma salonu"
received: list[dict] = []
received_lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    """Ölçüm istemcisine yanıt veren yerel sahte HTTP sunucusu."""

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        if self.path == "/zones":
            body = json.dumps([ZONE]).encode("utf-8")
        elif self.path == "/download":
            body = b"D" * 262_144
        elif self.path == "/slow":
            time.sleep(0.5)
            body = b"slow"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        if self.path == "/upload":
            with received_lock:
                received.append({"upload_bytes": len(body)})
            self.send_response(204)
            self.end_headers()
            return
        if self.path == "/measurements":
            with received_lock:
                received.append(json.loads(body))
            response = b'{"status":"created","id":1}'
            self.send_response(201)
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)
            return
        self.send_error(404)


class LocalHTTPServer(ThreadingHTTPServer):
    """Zaman aşımı sırasında istemci bağlantıyı kapatınca test sunucusu susar."""

    def handle_error(self, request, client_address):
        pass


def check(name: str, condition: bool, detail: str) -> None:
    print(f"{'GEÇTİ' if condition else 'KALDI'} | {name} | {detail}")
    if not condition:
        raise AssertionError(name)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> None:
    os.environ["NO_PROXY"] = "127.0.0.1,localhost"
    os.environ["no_proxy"] = "127.0.0.1,localhost"
    server = LocalHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        rtt, loss = measure_tcp_latency_and_loss(f"127.0.0.1:{server.server_port}", attempts=3, timeout=1)
        check("Yerel TCP ölçümü", rtt is not None and loss == 0.0, f"rtt={rtt}; loss={loss}")

        # İki bağlantıdan sonra listener'ı kapatıp kısmi TCP kaybını üret.
        partial_listener = socket.socket()
        partial_listener.bind(("127.0.0.1", 0))
        partial_listener.listen()
        partial_target = f"127.0.0.1:{partial_listener.getsockname()[1]}"

        def accept_two_then_close():
            for _ in range(2):
                connection, _ = partial_listener.accept()
                connection.close()
            partial_listener.close()

        partial_thread = threading.Thread(target=accept_two_then_close, daemon=True)
        partial_thread.start()
        partial_rtt, partial_loss = measure_tcp_latency_and_loss(
            partial_target, attempts=4, timeout=1
        )
        partial_thread.join(timeout=2)
        check("Kısmi TCP kaybı", partial_rtt is not None and partial_loss == 50.0,
              f"rtt={partial_rtt}; loss={partial_loss}")

        down = measure_download_speed(f"{base_url}/download", max_duration=2)
        check("Yerel HTTP indirme", down is not None and down > 0, f"Mbps={down}")
        up = measure_upload_speed(f"{base_url}/upload", payload_size_mb=0.002, max_duration=2)
        check("Yerel HTTP yükleme", up is not None and up > 0, f"Mbps={up}")
        check("Yükleme sunucuya ulaştı", any("upload_bytes" in row for row in received), "yerel sunucu gövde aldı")
        timed_out = measure_download_speed(f"{base_url}/slow", max_duration=0.05)
        check("Yavaş sunucu zaman aşımı", timed_out is None, f"sonuç={timed_out}")

        closed_port = free_port()
        closed_rtt, closed_loss = measure_tcp_latency_and_loss(
            f"127.0.0.1:{closed_port}", attempts=2, timeout=0.2
        )
        check("Kapalı TCP hedefi", closed_rtt is None and closed_loss == 100.0,
              f"rtt={closed_rtt}; loss={closed_loss}")

        with tempfile.TemporaryDirectory(prefix="netnabiz-qa-client-") as temporary:
            client_dir = Path(temporary)
            with patch.object(client_main, "CLIENT_DIR", client_dir):
                first_id = client_main.get_or_create_device_id()
                second_id = client_main.get_or_create_device_id()
                check("Cihaz kimliği kalıcılığı", first_id == second_id and (client_dir / "device_id.txt").exists(), "ikinci çağrı aynı yerel UUID'yi okudu")

                with patch.object(builtins, "input", return_value="1"):
                    selected = client_main.select_zone(base_url, [])
                with patch.object(builtins, "input", return_value=""):
                    selected_again = client_main.select_zone(base_url, [])
                check("Bölge tercihi kalıcılığı", selected == selected_again == ZONE, "son seçim Enter ile tekrar kullanıldı")

                payload = {"device_hash": "qa-only-hash", "zone": ZONE, "is_simulated": 0}
                client_main.save_pending_measurement(payload)
                pending = client_dir / "pending.jsonl"
                pending.write_text("{bozuk satır}\n" + pending.read_text(encoding="utf-8"), encoding="utf-8")
                client_main.send_pending_measurements(base_url, "qa-only-key")
                remaining = pending.read_text(encoding="utf-8").splitlines()
                check("Bekleyen kuyruk gönderimi", len(remaining) == 1 and remaining[0] == "{bozuk satır}", "geçerli satır gönderildi, bozuk satır korundu")

                # Wi-Fi bilgisi yokken istemcinin yine de ölçüm gönderdiğini sınar.
                empty_wifi = {
                    "connected": False, "ssid": None, "bssid": None,
                    "rssi_dbm": None, "signal_pct": None,
                }
                empty_network = {
                    "rtt_ms": None, "loss_pct": None,
                    "down_mbps": None, "up_mbps": None,
                }
                with patch.object(client_main, "get_wifi_info", return_value=empty_wifi), \
                     patch.object(client_main, "run_network_tests", return_value=empty_network):
                    client_main.perform_single_measurement(
                        {"server_url": base_url, "api_key": "qa-only-key"},
                        ZONE,
                        "qa-wifi-unavailable-hash",
                    )
                sent_without_wifi = next(
                    (row for row in received if row.get("device_hash") == "qa-wifi-unavailable-hash"),
                    None,
                )
                check(
                    "Wi-Fi bilgisi yokken ölçüm gönderimi",
                    sent_without_wifi is not None,
                    "istemci isteği yerel HTTP sunucusuna gönderdi",
                )
                check(
                    "Wi-Fi yok alanları ve istemci doğrulaması",
                    sent_without_wifi is not None
                    and all(sent_without_wifi.get(key) is None for key in (
                        "ssid", "bssid", "rssi_dbm", "rtt_ms", "loss_pct",
                        "down_mbps", "up_mbps",
                    ))
                    and sent_without_wifi.get("is_verified") == 0
                    and sent_without_wifi.get("campus_confidence") == 0.0,
                    "Wi-Fi/ağ ölçümleri boş; istemcinin yerel güveni 0",
                )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


if __name__ == "__main__":
    main()
