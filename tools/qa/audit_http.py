"""Geçici kopyada yerel HTTP API denetimleri; gerçek DB'ye dokunmaz."""

from concurrent.futures import ThreadPoolExecutor
import json
import hashlib
import hmac
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time

import httpx


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
API_KEY = "qa-local-api-key-2026"
SIMULATOR_API_KEY = "qa-local-simulator-key-2026"
DEVICE_ID = "qa-device-raw-marker"
FORWARDED_MARKER = "10.1.2.3"
ZONE = "Kütüphane 1. kat Okuma salonu"
AUDIT_RESULTS: list[tuple[str, str]] = []


def result(name: str, expected: str, actual: str, passed: bool | None = None) -> None:
    status = ("BEKLENDİ" if expected == actual else "FARKLI") if passed is None else ("BEKLENDİ" if passed else "BULGU")
    AUDIT_RESULTS.append((name, status))
    print(f"{status} | {name} | beklenen={expected} | gerçekleşen={actual}")


def archive_repository(destination: Path) -> None:
    """Yalnızca Git tarafından izlenen dosyalardan geçici bir kopya çıkarır."""
    archive = subprocess.run(
        ["git", "archive", "--format=tar", "HEAD"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
        timeout=20,
    )
    with tarfile.open(fileobj=__import__("io").BytesIO(archive.stdout)) as bundle:
        bundle.extractall(destination, filter="data")
    # Temiz arşivin üzerine mevcut çalışma ağacındaki izlenen değişiklikleri uygula.
    changed = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=ACM"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    ).stdout.splitlines()
    for relative_path in changed:
        source = ROOT / relative_path
        target = destination / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    # Yeni web iskeleti gibi henüz izlenmeyen, ignore edilmeyen proje dosyalarını da kopyala.
    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    ).stdout.splitlines()
    for relative_path in untracked:
        if relative_path.casefold().endswith(".docx"):
            continue
        source = ROOT / relative_path
        if not source.is_file():
            continue
        target = destination / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def unused_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class LocalServer:
    def __init__(self, root: Path, config_path: Path, log_path: Path):
        self.root = root
        self.config_path = config_path
        self.log_path = log_path
        self.stdout_path = log_path.with_suffix(".stdout.log")
        self.stderr_path = log_path.with_suffix(".stderr.log")
        self.port = unused_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.process = None

    def start(self) -> None:
        env = os.environ.copy()
        env["NETNABIZ_CONFIG"] = str(self.config_path)
        self.stdout_log = self.stdout_path.open("wb")
        self.stderr_log = self.stderr_path.open("wb")
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host",
             "127.0.0.1", "--port", str(self.port), "--no-access-log", "--no-proxy-headers"],
            cwd=self.root,
            env=env,
            stdout=self.stdout_log,
            stderr=self.stderr_log,
        )
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                self.stop()
                raise RuntimeError(
                    "Sunucu erken kapandı. stdout:\n"
                    f"{self.stdout_path.read_text(encoding='utf-8', errors='replace')}\n"
                    "stderr:\n"
                    f"{self.stderr_path.read_text(encoding='utf-8', errors='replace')}"
                )
            try:
                if httpx.get(f"{self.url}/health", timeout=0.5).status_code == 200:
                    return
            except httpx.HTTPError:
                time.sleep(0.1)
        self.stop()
        stdout_text = self.stdout_path.read_text(encoding="utf-8", errors="replace")
        stderr_text = self.stderr_path.read_text(encoding="utf-8", errors="replace")
        raise TimeoutError(
            "Geçici API 30 saniye içinde başlamadı. stdout:\n"
            f"{stdout_text[-3000:]}\nstderr:\n{stderr_text[-3000:]}"
        )

    def stop(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        for handle_name in ("stdout_log", "stderr_log"):
            handle = getattr(self, handle_name, None)
            if handle and not handle.closed:
                handle.close()


def prepare_config(root: Path, dev_mode: bool) -> Path:
    text = (root / "config.example.toml").read_text(encoding="utf-8")
    db_path = root / "data" / f"qa-dev-{str(dev_mode).lower()}.db"
    text = text.replace(
        'database_path = "data/netnabiz.db"',
        f'database_path = "{db_path.as_posix()}"',
    )
    text = text.replace(
        'hash_salt = "BU_DEGERI_KENDI_CONFIG_DOSYANDA_DEGISTIR"',
        'hash_salt = "qa-only-secret-salt-not-for-production"',
    )
    text = text.replace('api_key = "yerel-gelistirme-anahtari"', f'api_key = "{API_KEY}"')
    text = text.replace('simulator_api_key = "yerel-simulator-anahtari"', f'simulator_api_key = "{SIMULATOR_API_KEY}"')
    if not dev_mode:
        text = text.replace("campus_ip_ranges = []", 'campus_ip_ranges = ["10.0.0.0/8"]')
    text = text.replace("dev_mode = true", f"dev_mode = {'true' if dev_mode else 'false'}")
    path = root / "qa-config.toml"
    path.write_text(text, encoding="utf-8")
    return path


def payload(**changes):
    record = {
        "device_hash": DEVICE_ID,
        "source": "desktop",
        "zone": ZONE,
        "rtt_ms": 20.0,
        "loss_pct": 0.0,
        "down_mbps": 25.0,
        "up_mbps": 5.0,
        "campus_confidence": 1.0,
        "is_verified": 1,
        "is_simulated": 0,
    }
    record.update(changes)
    return record


def run_http_audit(root: Path, dev_mode: bool, scratch: Path) -> None:
    config = prepare_config(root, dev_mode)
    import tomllib
    effective_config = tomllib.loads(config.read_text(encoding="utf-8"))
    result("Geçici config değerleri", f"dev_mode={dev_mode}", f"dev_mode={effective_config.get('dev_mode')}; zones={len(effective_config.get('zones', []))}", effective_config.get("dev_mode") is dev_mode and bool(effective_config.get("zones")))
    server = LocalServer(root, config, scratch / f"server-{dev_mode}.log")
    server.start()
    try:
        url = server.url
        auth = {"X-API-Key": API_KEY}
        health_response = httpx.get(f"{url}/health", timeout=3)
        result("GET /health", "200", str(health_response.status_code))
        public_summary_response = httpx.get(f"{url}/api/public/summary", timeout=3)
        public_zones_response = httpx.get(f"{url}/api/public/zones", timeout=3)
        public_map_response = httpx.get(f"{url}/api/public/campus-map", timeout=3)
        public_best_response = httpx.get(f"{url}/api/public/best-spot?day=weekday&hour=12", timeout=3)
        public_headers_ok = public_summary_response.headers.get("Cache-Control") == "public, max-age=60"
        public_payload = " ".join(response.text for response in (
            public_summary_response, public_zones_response, public_map_response, public_best_response
        )).casefold()
        public_private_data = bool(re.search(
            r'"(?:ssid|bssid|device_hash|verification_method|verification_note|id)"|'
            r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}|\bap-[0-9]+\b|'
            r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d|'
            r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d',
            public_payload,
            re.IGNORECASE,
        ))
        result(
            "Öğrenci API genel uçları ve önbellek başlığı",
            "dört uç 200 ve public max-age=60",
            f"{public_summary_response.status_code}/{public_zones_response.status_code}/"
            f"{public_map_response.status_code}/{public_best_response.status_code}; başlık={public_headers_ok}",
            all(response.status_code == 200 for response in (
                public_summary_response, public_zones_response, public_map_response, public_best_response
            )) and public_headers_ok,
        )
        result("Öğrenci API gizlilik alanları", "yasak alan yok", "bulundu" if public_private_data else "yok", not public_private_data)
        public_method_statuses = [
            httpx.post(f"{url}/api/public/summary", json={}, timeout=3).status_code,
            httpx.put(f"{url}/api/public/zones", json={}, timeout=3).status_code,
            httpx.delete(f"{url}/api/public/zones", timeout=3).status_code,
        ]
        result("Öğrenci API yalnızca GET", "405/405/405", "/".join(map(str, public_method_statuses)), public_method_statuses == [405, 405, 405])
        expected_headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
        }
        result("Güvenlik başlıkları", "dört başlık doğru", str(all(health_response.headers.get(k) == v for k, v in expected_headers.items())), all(health_response.headers.get(k) == v for k, v in expected_headers.items()))
        student = httpx.get(f"{url}/", timeout=3)
        admin = httpx.get(f"{url}/yonetim", timeout=3)
        admin_slash = httpx.get(f"{url}/yonetim/", timeout=3)
        css = httpx.get(f"{url}/assets/app.css", timeout=3)
        result("Web öğrenci/yönetici ve asset yolları", "200; yönetici no-store", f"{student.status_code}/{admin.status_code}/{admin_slash.status_code}/{css.status_code}; no-store={'no-store' in admin.headers.get('Cache-Control', '')}", student.status_code == 200 and admin.status_code == 200 and admin_slash.status_code == 200 and css.status_code == 200 and "no-store" in admin.headers.get("Cache-Control", ""))
        missing_asset = httpx.get(f"{url}/assets/missing-file.txt", timeout=3)
        traversal = httpx.get(f"{url}/assets/%2e%2e/%2e%2e/config.real.example.toml", timeout=3)
        result("Olmayan asset ve yol aşma", "404/404", f"{missing_asset.status_code}/{traversal.status_code}", missing_asset.status_code == 404 and traversal.status_code == 404)
        result("Varsayılan API belgeleri", "404/404/404", "/".join(str(httpx.get(f"{url}{path}", timeout=3).status_code) for path in ("/docs", "/redoc", "/openapi.json")), all(httpx.get(f"{url}{path}", timeout=3).status_code == 404 for path in ("/docs", "/redoc", "/openapi.json")))
        zones_response = httpx.get(f"{url}/zones", timeout=3)
        result("GET /zones (test config)", "200 ve dolu liste", f"{zones_response.status_code} ve {bool(zones_response.json())}", zones_response.status_code == 200 and bool(zones_response.json()))

        valid = httpx.post(f"{url}/measurements", json=payload(), headers=auth, timeout=5)
        result("Geçerli gerçek POST", "201", str(valid.status_code))
        spoof_headers = {
            **auth,
            "X-Forwarded-For": "10.1.2.3",
            "Forwarded": "for=10.1.2.3",
            "X-Real-IP": "10.1.2.3",
        }
        spoofed = httpx.post(
            f"{url}/measurements", json=payload(device_hash="spoof-marker"),
            headers=spoof_headers, timeout=5,
        )
        result("Forwarded başlıklarıyla POST", "201", str(spoofed.status_code), spoofed.status_code == 201)

        normal_key_simulated = httpx.post(
            f"{url}/measurements",
            json=payload(device_hash="normal-key-simulated-marker", is_simulated=1),
            headers=auth,
            timeout=5,
        )
        result("Normal anahtarla simüle POST", "403", str(normal_key_simulated.status_code), normal_key_simulated.status_code == 403)

        simulated = httpx.post(
            f"{url}/measurements",
            json=payload(device_hash="simulated-marker", is_simulated=1, campus_confidence=0.15, is_verified=0),
            headers={"X-API-Key": SIMULATOR_API_KEY},
            timeout=5,
        )
        result("Simüle kaydın kendi güven skorunu koruması", "201", str(simulated.status_code))

        wifi_missing = httpx.post(
            f"{url}/measurements",
            json=payload(
                device_hash="wifi-unavailable-marker", ssid=None, bssid=None,
                rssi_dbm=None, rtt_ms=15.0, loss_pct=None,
                down_mbps=None, up_mbps=None,
            ),
            headers=auth,
            timeout=5,
        )
        result(
            "Wi-Fi alanları boş (en az 1 ağ ölçümü dolu) gerçek POST",
            "201; dev_mode=false localhost doğrulanmamış",
            str(wifi_missing.status_code),
            wifi_missing.status_code == 201,
        )

        initial = httpx.get(f"{url}/measurements?limit=100", headers=auth, timeout=5)
        initial_rows = initial.json() if initial.status_code == 200 else []
        client_hash = hmac.new(
            b"qa-only-secret-salt-not-for-production", DEVICE_ID.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        spoof_hash = hmac.new(
            b"qa-only-secret-salt-not-for-production", b"spoof-marker", hashlib.sha256
        ).hexdigest()
        client_row = next((row for row in initial_rows if row.get("device_hash") == client_hash), {})
        spoof_row = next((row for row in initial_rows if row.get("device_hash") == spoof_hash), {})
        wifi_hash = hmac.new(
            b"qa-only-secret-salt-not-for-production", b"wifi-unavailable-marker", hashlib.sha256
        ).hexdigest()
        wifi_row = next((row for row in initial_rows if row.get("device_hash") == wifi_hash), {})
        sim_rows = [row for row in initial_rows if row.get("is_simulated") == 1]
        result("İlk POST sonrası liste", "200 ve en az 3 kayıt", f"{initial.status_code}; {len(initial_rows)} kayıt", initial.status_code == 200 and len(initial_rows) >= 3)
        result("HMAC / ham device ID", "HMAC saklı; ham marker yok", "uygun" if client_row and client_row.get("device_hash") != DEVICE_ID and DEVICE_ID not in str(initial_rows) else "uygunsuz", bool(client_row) and client_row.get("device_hash") != DEVICE_ID and DEVICE_ID not in str(initial_rows))
        result("Yeni POST doğrulama izi", "server ve boş not", f"{client_row.get('verification_method')}/{client_row.get('verification_note')}", client_row.get("verification_method") == "server" and client_row.get("verification_note") is None)
        expected_confidence = 1.0 if dev_mode else 0.0
        result("Localhost gerçek istek güven skoru", f"{expected_confidence} / {int(expected_confidence)}", f"{client_row.get('campus_confidence')}/{client_row.get('is_verified')}", client_row.get("campus_confidence") == expected_confidence and client_row.get("is_verified") == int(expected_confidence))
        result("Sahte Forwarded IP", f"{expected_confidence} / {int(expected_confidence)}", f"{spoof_row.get('campus_confidence')}/{spoof_row.get('is_verified')}", spoof_row.get("campus_confidence") == expected_confidence and spoof_row.get("is_verified") == int(expected_confidence))
        result(
            "Wi-Fi alanları boş sunucu doğrulaması",
            "dev_mode=false -> 0.0 / 0; dev_mode=true -> 1.0 / 1 (localhost politikası)",
            f"{wifi_row.get('campus_confidence')}/{wifi_row.get('is_verified')}; "
            f"wifi_empty={all(wifi_row.get(key) is None for key in ('ssid','bssid','rssi_dbm'))}",
            bool(wifi_row)
            and wifi_row.get("campus_confidence") == expected_confidence
            and wifi_row.get("is_verified") == int(expected_confidence)
            and all(wifi_row.get(key) is None for key in (
                "ssid", "bssid", "rssi_dbm"
            ))
            and wifi_row.get("rtt_ms") == 15.0,
        )
        result("Simüle güven skorunu koruma", "0.15/0", f"{sim_rows[0].get('campus_confidence')}/{sim_rows[0].get('is_verified')}" if sim_rows else "kayıt yok", bool(sim_rows) and sim_rows[0].get("campus_confidence") == 0.15 and sim_rows[0].get("is_verified") == 0)
        result("API anahtarı ve Forwarded IP DB yanıtında yok", "yok", "yok" if API_KEY not in str(initial_rows) and FORWARDED_MARKER not in str(initial_rows) else "SIZDI", API_KEY not in str(initial_rows) and FORWARDED_MARKER not in str(initial_rows))
        db_bytes = Path(effective_config["database_path"]).read_bytes()
        raw_markers = (DEVICE_ID.encode(), FORWARDED_MARKER.encode(), API_KEY.encode(), SIMULATOR_API_KEY.encode())
        result("DB içinde ham cihaz/IP/başlık/anahtar yok", "yok", "yok" if not any(marker in db_bytes for marker in raw_markers) else "SIZDI", not any(marker in db_bytes for marker in raw_markers))

        # Geçerli kayıtlarla yeniden başlatma kalıcılığını sınar; daha sonra
        # gönderilecek Infinity değeri liste cevabını bozabilir.
        server.stop()
        server = LocalServer(root, config, scratch / f"server-restart-{dev_mode}.log")
        server.start()
        url = server.url
        after_restart = httpx.get(f"{server.url}/measurements?limit=100", headers=auth, timeout=5)
        after_rows = after_restart.json() if after_restart.status_code == 200 else []
        result("Sunucu yeniden başlayınca kayıtlar kalıcı", str(len(initial_rows)), f"{after_restart.status_code}; {len(after_rows)}", after_restart.status_code == 200 and len(after_rows) == len(initial_rows))

        for label, headers in (
            ("API anahtarı yok", {}),
            ("API anahtarı yanlış", {"X-API-Key": "wrong"}),
            ("API anahtarı boş", {"X-API-Key": ""}),
            ("API anahtarı çok uzun", {"X-API-Key": "x" * 4_000}),
        ):
            try:
                post_status = str(httpx.post(f"{url}/measurements", json=payload(), headers=headers, timeout=5).status_code)
            except httpx.HTTPError as error:
                post_status = f"bağlantı reddi ({type(error).__name__})"
            try:
                get_status = str(httpx.get(f"{url}/measurements", headers=headers, timeout=5).status_code)
            except httpx.HTTPError as error:
                get_status = f"bağlantı reddi ({type(error).__name__})"
            expected = "401/401" if label != "API anahtarı çok uzun" else "4xx veya daha sıkı ret"
            accepted = post_status == "401" and get_status == "401" if label != "API anahtarı çok uzun" else post_status.startswith(("4", "bağlantı reddi")) and get_status.startswith("4")
            result(label + " POST/GET", expected, f"{post_status}/{get_status}", accepted)

        error_response_leak = False
        for label, changes in (
            ("Geçersiz source", {"source": "smart_tv"}),
            ("Geçersiz zone", {"zone": "' OR 1=1 --"}),
            ("Bozuk timestamp", {"timestamp": "not-a-date"}),
            ("Gelecekte timestamp", {"timestamp": "2099-01-01T00:00:00Z"}),
            ("Negatif RTT", {"rtt_ms": -1}),
            ("Kayıp %101", {"loss_pct": 101}),
            ("Negatif indirme hızı", {"down_mbps": -1}),
            ("Negatif yükleme hızı", {"up_mbps": -1}),
            ("Güven skoru 1 üstü", {"campus_confidence": 1.1}),
            ("Doğrulama bayrağı 2", {"is_verified": 2}),
            ("Simülasyon bayrağı 2", {"is_simulated": 2}),
        ):
            response = httpx.post(f"{url}/measurements", json=payload(**changes), headers=auth, timeout=5)
            result(label, "422", str(response.status_code))
            error_response_leak |= any(
                marker in response.text.casefold()
                for marker in ("traceback", str(root).casefold(), API_KEY.casefold(), SIMULATOR_API_KEY.casefold())
            )
        drop_attempt = httpx.post(
            f"{url}/measurements",
            json=payload(zone="; DROP TABLE measurements; --"),
            headers=auth,
            timeout=5,
        )
        result("SQL DROP TABLE bölgesi", "422", str(drop_attempt.status_code), drop_attempt.status_code == 422)

        for label, stamp in (
            ("Eski tarih", "1900-01-01T00:00:00Z"),
            ("Saat dilimsiz", "2026-01-01T12:00:00"),
            ("Saat dilimli", "2026-01-01T12:00:00+03:00"),
        ):
            response = httpx.post(f"{url}/measurements", json=payload(timestamp=stamp), headers=auth, timeout=5)
            result(label, "201", str(response.status_code))

        for label, field, value, expected in (
            ("NaN RTT", "rtt_ms", float("nan"), "422"),
            ("Infinity RTT", "rtt_ms", float("inf"), "422"),
            ("-Infinity RTT", "rtt_ms", float("-inf"), "422"),
            ("Sayı alanında string", "rtt_ms", "hızlı", "422"),
            ("Boş RTT", "rtt_ms", "", "422"),
            ("Boş/null ölçüm alanı", "rtt_ms", None, "201"),
            ("Sınırsız yüksek RTT", "rtt_ms", 1e100, "422"),
            ("Sınırsız RSSI", "rssi_dbm", 1e100, "422"),
            ("Sınırsız hız", "down_mbps", 1e100, "422"),
        ):
            test_payload = payload(**{field: value})
            if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
                response = httpx.post(
                    f"{url}/measurements", content=json.dumps(test_payload, allow_nan=True),
                    headers={**auth, "Content-Type": "application/json"}, timeout=5,
                )
            else:
                response = httpx.post(f"{url}/measurements", json=test_payload, headers=auth, timeout=5)
            result(label, expected, str(response.status_code), response.status_code == int(expected))

        extra = httpx.post(f"{url}/measurements", json=payload(unexpected="ignored"), headers=auth, timeout=5)
        result("Beklenmeyen JSON alanı", "422", str(extra.status_code), extra.status_code == 422)
        manual_spoof = httpx.post(f"{url}/measurements", json=payload(verification_method="manual"), headers=auth, timeout=5)
        result("POST ile verification_method gönderme", "422", str(manual_spoof.status_code), manual_spoof.status_code == 422)
        all_empty = httpx.post(
            f"{url}/measurements",
            json=payload(rtt_ms=None, loss_pct=None, down_mbps=None, up_mbps=None),
            headers=auth,
            timeout=5,
        )
        empty_simulated = httpx.post(
            f"{url}/measurements",
            json=payload(
                rtt_ms=None, loss_pct=None, down_mbps=None, up_mbps=None,
                is_simulated=1,
            ),
            headers={"X-API-Key": SIMULATOR_API_KEY},
            timeout=5,
        )
        result(
            "Tüm gerçek ağ ölçümleri boş",
            "422",
            str(all_empty.status_code),
            all_empty.status_code == 422,
        )
        result(
            "Tüm simüle ağ ölçümleri boş",
            "422",
            str(empty_simulated.status_code),
            empty_simulated.status_code == 422,
        )
        malformed = httpx.post(f"{url}/measurements", content="{bad", headers={**auth, "Content-Type": "application/json"}, timeout=5)
        result("Bozuk JSON", "422", str(malformed.status_code))
        wrong_type = httpx.post(f"{url}/measurements", content=json.dumps(payload()), headers={**auth, "Content-Type": "text/plain"}, timeout=5)
        result("Yanlış Content-Type", "422", str(wrong_type.status_code))

        huge_zone = httpx.post(f"{url}/measurements", json=payload(zone="Z" * 1_000_000), headers=auth, timeout=10)
        huge_ssid = httpx.post(f"{url}/measurements", json=payload(device_hash="large-ssid", ssid="S" * 1_000_000), headers=auth, timeout=10)
        huge_body = httpx.post(f"{url}/measurements", content=b"{" + b" " * 5_000_000 + b"}", headers={**auth, "Content-Type": "application/json"}, timeout=10)
        result("1 MB zone", "422", str(huge_zone.status_code))
        result("1 MB SSID", "422", str(huge_ssid.status_code))
        result("5 MB gövde", "422 veya 413", str(huge_body.status_code), huge_body.status_code in (413, 422))
        after_large_body = httpx.get(f"{url}/health", timeout=3)
        result("5 MB gövde sonrası sunucu ayakta", "200", str(after_large_body.status_code))

        injection = "' OR 1=1 -- <script>x</script>\nline2"
        inj = httpx.post(
            f"{url}/measurements",
            json=payload(device_hash="injection-marker", ssid=injection, bssid=injection,
                         building=injection, floor=injection),
            headers=auth, timeout=5,
        )
        listing = httpx.get(f"{url}/measurements?limit=1", headers=auth, timeout=5)
        literal_ok = listing.status_code == 200 and listing.json()[0].get("ssid") == injection
        result("SQL/HTML metni ssid/bssid/building/floor içinde", "201 ve GET'te literal saklı", f"POST {inj.status_code}; GET {listing.status_code}; literal={literal_ok}", inj.status_code == 201 and literal_ok)

        listing = httpx.get(f"{url}/measurements", params={"is_simulated": 0, "zone": ZONE, "limit": 1, "offset": 0}, headers=auth, timeout=5)
        filtered_count = len(listing.json()) if listing.status_code == 200 else -1
        result("Filtre ve limit/offset", "200 ve en çok 1 satır", f"{listing.status_code}; {filtered_count} satır", listing.status_code == 200 and filtered_count <= 1)

        def post_one(index: int) -> int:
            response = httpx.post(
                f"{url}/measurements",
                json=payload(device_hash=f"parallel-{index}"), headers=auth, timeout=15,
            )
            return response.status_code

        with ThreadPoolExecutor(max_workers=50) as pool:
            statuses = list(pool.map(post_one, range(50)))
        result("50 eşzamanlı POST", "50 adet 201", f"{statuses.count(201)} adet 201; {len(statuses) - statuses.count(201)} hata", statuses.count(201) == 50)

        full = httpx.get(f"{url}/measurements?limit=1000", headers=auth, timeout=5)
        rows = full.json() if full.status_code == 200 else []
        result("NaN/Infinity sonrasında GET listesi", "200 olmalı", str(full.status_code), full.status_code == 200)

        log_text = "\n".join(
            path.read_text(encoding="utf-8", errors="replace")
            for path in (server.stdout_path, server.stderr_path)
        )
        traceback = "Traceback (most recent call last)" in log_text
        access_record = bool(re.search(r'(?m)^INFO: [0-9.]+:[0-9]+ - "(?:GET|POST) ', log_text))
        exception_lines = [line.strip() for line in log_text.splitlines() if "Error:" in line or "Exception:" in line]
        safe_exception = " | ".join(exception_lines[-3:])
        for secret in (API_KEY, SIMULATOR_API_KEY, "qa-only-secret-salt-not-for-production", DEVICE_ID):
            safe_exception = safe_exception.replace(secret, "[gizlendi]")
        result("--no-access-log / traceback", "anahtar, IP, access satırı ve traceback yok", f"key={API_KEY in log_text}; spoof_ip={FORWARDED_MARKER in log_text}; access={access_record}; traceback={traceback}; errors={safe_exception}", API_KEY not in log_text and FORWARDED_MARKER not in log_text and not access_record and not traceback)
        result("Doğrulama yanıtında iç bilgi yok", "stack trace/yol/anahtar yok", str(error_response_leak), not error_response_leak)
    finally:
        server.stop()


def audit_ssid_verification(root: Path, scratch: Path) -> None:
    """SSID modunda tam eşleşmenin çalıştığını, IP'nin etkisiz kaldığını denetler."""
    config_path = prepare_config(root, False)
    config_text = config_path.read_text(encoding="utf-8")
    config_text = config_text.replace('verification_mode = "ip"', 'verification_mode = "ssid"')
    config_text = config_text.replace('campus_ssids = []', 'campus_ssids = ["KampusAg"]')
    config_path.write_text(config_text, encoding="utf-8")
    server = LocalServer(root, config_path, scratch / "server-ssid.log")
    server.start()
    try:
        auth = {"X-API-Key": API_KEY}
        for label, ssid, expected in (
            ("SSID listed exact match", "KampusAg", (0.7, 1)),
            ("SSID non-listed network", "YurtAg", (0.0, 0)),
            ("SSID absent", None, (0.0, 0)),
        ):
            response = httpx.post(
                f"{server.url}/measurements",
                json=payload(device_hash=f"ssid-audit-{label}", ssid=ssid,
                             campus_confidence=1.0, is_verified=1),
                headers=auth, timeout=5,
            )
            rows_response = httpx.get(f"{server.url}/measurements?limit=1", headers=auth, timeout=5)
            row = rows_response.json()[0] if rows_response.status_code == 200 and rows_response.json() else {}
            actual = (row.get("campus_confidence"), row.get("is_verified"))
            result(label, str(expected), f"HTTP {response.status_code}; {actual}", response.status_code == 201 and actual == expected)
    finally:
        server.stop()


def audit_legacy_schema(root: Path, scratch: Path) -> None:
    """Eski NOT NULL şemayı ayrı geçici kopyada HTTP sunucusuyla geçirir."""
    from storage.sqlite_store import CREATE_TABLE_SQL

    legacy_root = scratch / "legacy-schema-copy"
    legacy_root.mkdir()
    archive_repository(legacy_root)
    config_path = prepare_config(legacy_root, False)
    config = __import__("tomllib").loads(config_path.read_text(encoding="utf-8"))
    db_path = Path(config["database_path"])

    old_schema = CREATE_TABLE_SQL
    old_schema = old_schema.replace("rtt_ms REAL,", "rtt_ms REAL NOT NULL,")
    old_schema = old_schema.replace("loss_pct REAL,", "loss_pct REAL NOT NULL,")
    old_schema = old_schema.replace("down_mbps REAL,", "down_mbps REAL NOT NULL,")
    old_schema = old_schema.replace("up_mbps REAL,", "up_mbps REAL NOT NULL,")
    old_schema = old_schema.replace(
        "    is_simulated INTEGER NOT NULL DEFAULT 0 CHECK (is_simulated IN (0, 1)),\n", ""
    )
    old_schema = old_schema.replace("    verification_method TEXT NOT NULL DEFAULT 'server' CHECK (verification_method IN ('server', 'manual')),\n", "")
    old_schema = old_schema.replace("    verification_note TEXT\n", "")
    old_schema = old_schema.replace("    timestamp TEXT NOT NULL,\n);", "    timestamp TEXT NOT NULL\n);")
    connection = sqlite3.connect(db_path)
    try:
        connection.executescript(old_schema)
        connection.execute(
            """INSERT INTO measurements (
                device_hash, source, ssid, bssid, rssi_dbm, rtt_ms, loss_pct,
                down_mbps, up_mbps, building, floor, zone, campus_confidence,
                is_verified, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ("legacy-test-hash", "desktop", None, None, None, 21, 0, 30, 5,
             "QA", "1", ZONE, 1.0, 1, "2026-11-20T10:00:00+00:00"),
        )
        connection.commit()
    finally:
        connection.close()

    server = LocalServer(legacy_root, config_path, scratch / "legacy-schema.log")
    server.start()
    try:
        connection = sqlite3.connect(f"file:{db_path.resolve().as_posix()}?mode=ro", uri=True)
        try:
            info = {row[1]: row[3] for row in connection.execute("PRAGMA table_info(measurements)")}
            count = connection.execute("SELECT COUNT(*) FROM measurements").fetchone()[0]
            method = connection.execute("SELECT verification_method, verification_note FROM measurements LIMIT 1").fetchone()
        finally:
            connection.close()
        nullable = all(info.get(name) == 0 for name in ("rtt_ms", "loss_pct", "down_mbps", "up_mbps"))
        health_status = httpx.get(server.url + "/health", timeout=3).status_code
        result(
            "Eski şema geçişi",
            "NULL metrikler kabul edilir ve mevcut kayıt korunur",
            f"nullable={nullable}; kayıt_korundu={count == 1}; /health={health_status}",
            nullable and count == 1 and health_status == 200 and method and method[0] == "server" and method[1] is None and "verification_method" in info and "verification_note" in info,
        )
    finally:
        server.stop()


def audit_locked_database(root: Path, scratch: Path) -> None:
    """DB kilitliyken POST davranışını ölçer; tüm kaynaklar geçicidir."""
    locked_root = scratch / "locked-db-copy"
    locked_root.mkdir()
    archive_repository(locked_root)
    config_path = prepare_config(locked_root, False)
    config = __import__("tomllib").loads(config_path.read_text(encoding="utf-8"))
    db_path = Path(config["database_path"])
    server = LocalServer(locked_root, config_path, scratch / "locked-db.log")
    server.start()
    connection = sqlite3.connect(db_path, timeout=1, isolation_level=None)
    try:
        connection.execute("BEGIN IMMEDIATE")
        started = time.perf_counter()
        try:
            response = httpx.post(
                f"{server.url}/measurements",
                json=payload(device_hash="locked-db-audit"),
                headers={"X-API-Key": API_KEY},
                timeout=8,
            )
            status = response.status_code
            body = response.text
        except httpx.HTTPError as error:
            status = type(error).__name__
            body = ""
        elapsed = time.perf_counter() - started
        exposed = any(
            marker in body.casefold()
            for marker in ("traceback", str(locked_root).casefold(), API_KEY.casefold())
        )
        expected_retryable = status == 503 and "yeniden deneyin" in body.casefold()
        result(
            "DB kilitliyken POST",
            "503 anlaşılır yeniden dene yanıtı",
            f"durum={status}; süre={elapsed:.2f}s; yanıtta_iç_bilgi={exposed}",
            expected_retryable and not exposed,
        )
    finally:
        connection.rollback()
        connection.close()
    try:
        health = httpx.get(f"{server.url}/health", timeout=3)
        result("Kilit bırakılınca sunucu sağlığı", "200", str(health.status_code))
    finally:
        server.stop()


def audit_admin_auth(root: Path, scratch: Path) -> None:
    """Yönetici girişi, çerez bayrakları, CSRF, kaba kuvvet kilidi ve çıkışı denetler."""
    admin_root = scratch / "admin-auth-copy"
    admin_root.mkdir()
    archive_repository(admin_root)
    config_path = prepare_config(admin_root, False)
    admin_file = scratch / "audit_admin_users.json"

    from tools.create_admin import save_admin_user
    save_admin_user(admin_file, "qa_admin", "Qa-Test-Sifre-9876!")
    config_text = config_path.read_text(encoding="utf-8")
    config_text = re.sub(
        r'admin_users_file\s*=\s*"[^"]+"',
        f'admin_users_file = "{admin_file.as_posix()}"',
        config_text,
    )
    config_path.write_text(config_text, encoding="utf-8")

    server = LocalServer(admin_root, config_path, scratch / "admin-auth.log")
    server.start()
    try:
        url = server.url
        unauth_me = httpx.get(f"{url}/api/admin/me", timeout=3)
        unauth_ping = httpx.get(f"{url}/api/admin/ping", timeout=3)
        unauth_overview = httpx.get(f"{url}/api/admin/overview", timeout=3)
        result(
            "Oturumsuz yönetici uçları",
            "401/401/401",
            f"{unauth_me.status_code}/{unauth_ping.status_code}/{unauth_overview.status_code}",
            unauth_me.status_code == 401 and unauth_ping.status_code == 401 and unauth_overview.status_code == 401,
        )

        with httpx.Client(base_url=url, timeout=5) as client:
            ok_login = client.post(
                "/api/admin/login",
                json={"username": "qa_admin", "password": "Qa-Test-Sifre-9876!"},
            )
            set_cookie = ok_login.headers.get("set-cookie", "")
            csrf_token = ok_login.json().get("csrf_token", "") if ok_login.status_code == 200 else ""
            flags_ok = (
                "nn_oturum=" in set_cookie
                and "httponly" in set_cookie.casefold()
                and "samesite=strict" in set_cookie.casefold()
                and "path=/" in set_cookie.casefold()
            )
            no_store_ok = "no-store" in ok_login.headers.get("Cache-Control", "")
            result(
                "Yönetici girişi ve çerez bayrakları",
                "200, HttpOnly/SameSite=Strict/Path=/, no-store",
                f"durum={ok_login.status_code}; bayrak={flags_ok}; no_store={no_store_ok}",
                ok_login.status_code == 200 and flags_ok and no_store_ok and bool(csrf_token),
            )

            no_csrf = client.post("/api/admin/logout")
            bad_origin = client.post(
                "/api/admin/logout",
                headers={"X-CSRF-Token": csrf_token, "Origin": "https://evil.example"},
            )
            result(
                "CSRF ve Origin koruması",
                "403/403",
                f"{no_csrf.status_code}/{bad_origin.status_code}",
                no_csrf.status_code == 403 and bad_origin.status_code == 403,
            )

            admin_gets = [
                client.get("/api/admin/overview"),
                client.get("/api/admin/issues"),
                client.get("/api/admin/aps"),
                client.get("/api/admin/data-quality"),
                client.get("/api/admin/llm-report"),
            ]
            trends_404 = client.get("/api/admin/trends?zone=olmayan-bolge&metric=latency&days=14")
            patch_no_csrf = client.patch("/api/admin/issues/000000000000", json={"status": "inceleniyor"})
            patch_unknown = client.patch(
                "/api/admin/issues/000000000000",
                json={"status": "inceleniyor"},
                headers={"X-CSRF-Token": csrf_token},
            )
            result(
                "Yönetici veri uçları ve PATCH koruması",
                "tüm GET 200, trends 404, PATCH CSRF 403, bilinmeyen 404",
                f"{[r.status_code for r in admin_gets]}/{trends_404.status_code}/{patch_no_csrf.status_code}/{patch_unknown.status_code}",
                all(r.status_code == 200 for r in admin_gets)
                and trends_404.status_code == 404
                and patch_no_csrf.status_code == 403
                and patch_unknown.status_code == 404,
            )

            logged_out = client.post("/api/admin/logout", headers={"X-CSRF-Token": csrf_token})
            after_logout = client.get("/api/admin/me")
            result(
                "Yönetici çıkış ve oturum silme",
                "200 sonra 401",
                f"{logged_out.status_code} -> {after_logout.status_code}",
                logged_out.status_code == 200 and after_logout.status_code == 401,
            )

            for _ in range(5):
                client.post(
                    "/api/admin/login",
                    json={"username": "qa_admin", "password": "wrong-password-1"},
                )
            locked = client.post(
                "/api/admin/login",
                json={"username": "qa_admin", "password": "Qa-Test-Sifre-9876!"},
            )
            result(
                "Yönetici kaba kuvvet kilidi",
                "429 ve Retry-After",
                f"durum={locked.status_code}; retry={locked.headers.get('Retry-After')}",
                locked.status_code == 429 and bool(locked.headers.get("Retry-After")),
            )
    finally:
        server.stop()


def main() -> None:
    # Yerel denetim istekleri ortam proxy ayarlarına yönelmemelidir.
    os.environ["NO_PROXY"] = "127.0.0.1,localhost"
    os.environ["no_proxy"] = "127.0.0.1,localhost"
    with tempfile.TemporaryDirectory(prefix="netnabiz-qa-http-") as temp:
        scratch = Path(temp)
        clean = scratch / "clean-copy"
        clean.mkdir()
        archive_repository(clean)
        print("Geçici temiz kopya hazır; venv/config/DB kaynak depodan kopyalanmadı.")
        import tomllib
        example = tomllib.loads((clean / "config.example.toml").read_text(encoding="utf-8"))
        zones_are_root = isinstance(example.get("zones"), list) and bool(example["zones"])
        zones_are_not_nested = "zones" not in example.get("storage", {}) and "zones" not in example.get("analytics", {})
        result("Örnek zones konumu", "root seviyesinde; alt tablolarda yok", f"root={bool(example.get('zones'))}; nested={not zones_are_not_nested}", zones_are_root and zones_are_not_nested)
        run_http_audit(clean, False, scratch)
        # dev_mode=true akışını ayrı süreç ve aynı geçici kopya DB'siyle dener.
        run_http_audit(clean, True, scratch)
        audit_ssid_verification(clean, scratch)
        audit_legacy_schema(clean, scratch)
        audit_locked_database(clean, scratch)
        audit_admin_auth(clean, scratch)
        print("Geçici sunucular ve çalışma kopyası kapanışta temizlendi.")
        failures = sum(status != "BEKLENDİ" for _, status in AUDIT_RESULTS)
        print(f"HTTP denetim özeti: {len(AUDIT_RESULTS) - failures} geçti, {failures} bulgu/farklı.")
        if failures:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
