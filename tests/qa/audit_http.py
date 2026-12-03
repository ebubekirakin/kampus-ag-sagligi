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
import subprocess
import sys
import tarfile
import tempfile
import time

import httpx


ROOT = Path(__file__).resolve().parents[2]
API_KEY = "qa-local-api-key-2026"
DEVICE_ID = "qa-device-raw-marker"
FORWARDED_MARKER = "10.1.2.3"
ZONE = "Kütüphane 1. kat Okuma salonu"


def result(name: str, expected: str, actual: str, passed: bool | None = None) -> None:
    status = ("BEKLENDİ" if expected == actual else "FARKLI") if passed is None else ("BEKLENDİ" if passed else "BULGU")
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


def unused_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class LocalServer:
    def __init__(self, root: Path, config_path: Path, log_path: Path):
        self.root = root
        self.config_path = config_path
        self.log_path = log_path
        self.port = unused_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.process = None

    def start(self) -> None:
        env = os.environ.copy()
        env["NETNABIZ_CONFIG"] = str(self.config_path)
        self.log = self.log_path.open("wb")
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host",
             "127.0.0.1", "--port", str(self.port), "--no-access-log"],
            cwd=self.root,
            env=env,
            stdout=self.log,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"Sunucu erken kapandı; günlük: {self.log_path}")
            try:
                if httpx.get(f"{self.url}/health", timeout=0.5).status_code == 200:
                    return
            except httpx.HTTPError:
                time.sleep(0.1)
        self.stop()
        log_text = self.log_path.read_text(encoding="utf-8", errors="replace")
        raise TimeoutError(f"Geçici API 20 saniye içinde başlamadı. Günlük: {log_text[-3000:]}")

    def stop(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        if getattr(self, "log", None):
            self.log.close()


def prepare_config(root: Path, dev_mode: bool) -> Path:
    text = (root / "config.example.toml").read_text(encoding="utf-8")
    # Örnek dosyadaki zones, [storage] başlığından sonra geldiği için TOML'de
    # storage.zones olur. API testi için test kopyasında root seviyesine al.
    zone_match = re.search(r"(?ms)^# Ölçümlerde seçilebilecek örnek bölgeler\.\n.*?^\]\n", text)
    if zone_match:
        zones_block = zone_match.group(0)
        text = text[:zone_match.start()] + text[zone_match.end():]
        text = text.replace("[storage]", zones_block + "\n[storage]", 1)
    text = text.replace(
        'hash_salt = "BU_DEGERI_KENDI_CONFIG_DOSYANDA_DEGISTIR"',
        'hash_salt = "qa-only-secret-salt-not-for-production"',
    )
    text = text.replace('api_key = "yerel-gelistirme-anahtari"', f'api_key = "{API_KEY}"')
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
    server = LocalServer(root, config, scratch / f"server-{dev_mode}.log")
    server.start()
    try:
        url = server.url
        auth = {"X-API-Key": API_KEY}
        result("GET /health", "200", str(httpx.get(f"{url}/health", timeout=3).status_code))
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

        simulated = httpx.post(
            f"{url}/measurements",
            json=payload(device_hash="simulated-marker", is_simulated=1, campus_confidence=0.15, is_verified=0),
            headers=auth,
            timeout=5,
        )
        result("Simüle kaydın kendi güven skorunu koruması", "201", str(simulated.status_code))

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
        sim_rows = [row for row in initial_rows if row.get("is_simulated") == 1]
        result("İlk POST sonrası liste", "200 ve en az 3 kayıt", f"{initial.status_code}; {len(initial_rows)} kayıt", initial.status_code == 200 and len(initial_rows) >= 3)
        result("HMAC / ham device ID", "HMAC saklı; ham marker yok", "uygun" if client_row and client_row.get("device_hash") != DEVICE_ID and DEVICE_ID not in str(initial_rows) else "uygunsuz", bool(client_row) and client_row.get("device_hash") != DEVICE_ID and DEVICE_ID not in str(initial_rows))
        result("Sahte Forwarded IP", "0.0 / doğrulanmamış", f"{spoof_row.get('campus_confidence')}/{spoof_row.get('is_verified')}", spoof_row.get("campus_confidence") == 0.0 and spoof_row.get("is_verified") == 0)
        result("Simüle güven skorunu koruma", "0.15/0", f"{sim_rows[0].get('campus_confidence')}/{sim_rows[0].get('is_verified')}" if sim_rows else "kayıt yok", bool(sim_rows) and sim_rows[0].get("campus_confidence") == 0.15 and sim_rows[0].get("is_verified") == 0)
        result("API anahtarı ve Forwarded IP DB yanıtında yok", "yok", "yok" if API_KEY not in str(initial_rows) and FORWARDED_MARKER not in str(initial_rows) else "SIZDI", API_KEY not in str(initial_rows) and FORWARDED_MARKER not in str(initial_rows))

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
            ("API anahtarı çok uzun", {"X-API-Key": "x" * 100_000}),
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
            ("Sayı alanında string", "rtt_ms", "hızlı", "422"),
            ("Boş RTT", "rtt_ms", "", "422"),
            ("Boş/null ölçüm alanı", "rtt_ms", None, "201"),
            ("Sınırsız yüksek RTT", "rtt_ms", 1e100, "201"),
            ("Sınırsız RSSI", "rssi_dbm", 1e100, "201"),
            ("Sınırsız hız", "down_mbps", 1e100, "201"),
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
        result("Beklenmeyen JSON alanı", "Pydantic varsayılanında sessizce yok sayılır", str(extra.status_code), extra.status_code == 201 and '"unexpected"' not in extra.text)
        malformed = httpx.post(f"{url}/measurements", content="{bad", headers={**auth, "Content-Type": "application/json"}, timeout=5)
        result("Bozuk JSON", "422", str(malformed.status_code))
        wrong_type = httpx.post(f"{url}/measurements", content=json.dumps(payload()), headers={**auth, "Content-Type": "text/plain"}, timeout=5)
        result("Yanlış Content-Type", "422", str(wrong_type.status_code))

        huge_zone = httpx.post(f"{url}/measurements", json=payload(zone="Z" * 1_000_000), headers=auth, timeout=10)
        huge_ssid = httpx.post(f"{url}/measurements", json=payload(device_hash="large-ssid", ssid="S" * 1_000_000), headers=auth, timeout=10)
        result("1 MB zone", "422", str(huge_zone.status_code))
        result("1 MB SSID", "201", str(huge_ssid.status_code))

        injection = "' OR 1=1 -- <script>alert(1)</script>\n ikinci satır"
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

        log_text = server.log_path.read_text(encoding="utf-8", errors="replace")
        traceback = "Traceback (most recent call last)" in log_text
        access_record = bool(re.search(r'(?m)^INFO: [0-9.]+:[0-9]+ - "(?:GET|POST) ', log_text))
        result("--no-access-log anahtar/IP/access satırı", "API anahtarı, spoof IP ve access satırı yok", f"key={API_KEY in log_text}; spoof_ip={FORWARDED_MARKER in log_text}; access={access_record}; traceback={traceback}", API_KEY not in log_text and FORWARDED_MARKER not in log_text and not access_record)
    finally:
        server.stop()


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="netnabiz-qa-http-") as temp:
        scratch = Path(temp)
        clean = scratch / "clean-copy"
        clean.mkdir()
        archive_repository(clean)
        print("Geçici temiz kopya hazır; venv/config/DB kaynak depodan kopyalanmadı.")
        import tomllib
        example = tomllib.loads((clean / "config.example.toml").read_text(encoding="utf-8"))
        result("Örnek zones konumu", "root seviyesinde olmalı", f"root={bool(example.get('zones'))}; storage.zones={bool(example.get('storage', {}).get('zones'))}")
        run_http_audit(clean, False, scratch)
        # dev_mode=true akışını ayrı süreç ve aynı geçici kopya DB'siyle dener.
        run_http_audit(clean, True, scratch)
        print("Geçici sunucular ve çalışma kopyası kapanışta temizlendi.")


if __name__ == "__main__":
    main()
