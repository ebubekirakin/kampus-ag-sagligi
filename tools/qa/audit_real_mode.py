"""SSID kipinde yerel, geçici gerçek-veri provası."""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time

import httpx

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.qa.audit_http import LocalServer, unused_port

API_KEY = "qa-real-api-key"
ZONES = ["Prova Bina A 1. kat Bolge", "Prova Bina B 2. kat Bolge", "Prova Bina C Zemin Kat Bolge"]


def main() -> None:
    env = os.environ.copy()
    env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost"
    with tempfile.TemporaryDirectory(prefix="netnabiz-real-mode-", ignore_cleanup_errors=True) as temp:
        scratch = Path(temp)
        db_path = scratch / "real-prova.db"
        config_path = scratch / "config-real.toml"
        zones = ",\n  ".join(json.dumps(zone, ensure_ascii=False) for zone in ZONES)
        config_path.write_text(
            f'''database_path = {json.dumps(db_path.as_posix())}
verification_mode = "ssid"
campus_ssids = ["KampusAg"]
hash_salt = "qa-real-mode-salt"
api_key = "{API_KEY}"
campus_ip_ranges = []
dev_mode = false
zones = [\n  {zones}\n]
[storage]
backend = "sqlite"
wal_mode = true
busy_timeout_ms = 5000
[analytics]
utc_offset_hours = 3
min_samples = 20
'''.replace("\n+", "\n"), encoding="utf-8")
        server = LocalServer(ROOT, config_path, scratch / "server.log")
        server.start()
        try:
            headers = {"X-API-Key": API_KEY}
            counts = [5, 40, 255]
            now = datetime.now(timezone.utc)
            sent = 0
            for zone_index, count in enumerate(counts):
                for offset in range(count):
                    index = sum(counts[:zone_index]) + offset
                    day = (now - timedelta(days=3 - index % 3)).date()
                    stamp = datetime(day.year, day.month, day.day, (8, 12, 16, 19)[index % 4], index % 60, tzinfo=timezone.utc)
                    outside = index % 5 == 0
                    body = {
                        "device_hash": f"qa-device-{index}", "source": "desktop",
                        "ssid": "YurtAg" if outside else "KampusAg",
                        "bssid": None if index % 7 == 0 else f"02:00:00:00:00:{index % 256:02x}",
                        "rssi_dbm": None if index % 9 == 0 else -55 - index % 25,
                        "rtt_ms": 20 + index % 50, "loss_pct": index % 3,
                        "down_mbps": 30 + index % 40, "up_mbps": 8 + index % 10,
                        "zone": ZONES[zone_index], "building": f"Prova Bina {'ABC'[zone_index]}",
                        "floor": "1. kat", "campus_confidence": 1.0, "is_verified": 1,
                        "is_simulated": 0, "timestamp": stamp.isoformat(),
                    }
                    response = httpx.post(f"{server.url}/measurements", json=body, headers=headers, timeout=5)
                    if response.status_code != 201:
                        raise RuntimeError(f"POST başarısız: {response.status_code} {response.text[:200]}")
                    sent += 1

            db = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
            total, verified, unverified, yurt_verified = db.execute(
                "SELECT COUNT(*), SUM(is_verified=1), SUM(is_verified=0), "
                "SUM(CASE WHEN ssid='YurtAg' AND is_verified=1 THEN 1 ELSE 0 END) FROM measurements"
            ).fetchone()
            db.close()
            print(f"PROVA KAYITLARI: gönderilen={sent}, toplam={total}, doğrulanmış={verified}, doğrulanmamış={unverified}, YurtAg doğrulanmış={yurt_verified}")
            if (sent, total, verified, unverified, yurt_verified) != (300, 300, 240, 60, 0):
                raise RuntimeError("SSID doğrulama sayımları beklenenle uyuşmuyor.")

            output_files = [ROOT / "data" / "analysis_summary.json", ROOT / "data" / "ap_alias_map.json"]
            previous = {path: path.read_bytes() if path.exists() else None for path in output_files}
            analysis_output = scratch / "analysis-output"
            analysis_output.mkdir()
            env["NETNABIZ_CONFIG"] = str(config_path)
            env["NETNABIZ_QA_OUTPUT_DIR"] = str(analysis_output)
            try:
                analysis_code = (
                    "import os; from pathlib import Path; import analytics.summary as summary; "
                    "summary.BASE_DIR = Path(os.environ['NETNABIZ_QA_OUTPUT_DIR']); "
                    "from analytics.run import main; main()"
                )
                analysis = subprocess.run([sys.executable, "-c", analysis_code, "--data", "real"],
                                          cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
                print("--- ANALYTICS OUTPUT ---\n" + analysis.stdout + analysis.stderr)
                project_files_unchanged = all(
                    (path.read_bytes() if path.exists() else None) == content
                    for path, content in previous.items()
                )
                temp_outputs_exist = all(
                    (analysis_output / "data" / name).exists()
                    for name in ("analysis_summary.json", "ap_alias_map.json")
                )
                print(f"ANALYSIS_OUTPUT_TEMPORARY: {temp_outputs_exist}; PROJECT_DATA_UNCHANGED: {project_files_unchanged}")
                if analysis.returncode != 0 or "240" not in analysis.stdout or not project_files_unchanged or not temp_outputs_exist:
                    raise RuntimeError("real analizi başarısız veya 240 doğrulanmış kayıt görünmüyor.")
            finally:
                for path, content in previous.items():
                    current = path.read_bytes() if path.exists() else None
                    if current != content:
                        if content is None:
                            path.unlink(missing_ok=True)
                        else:
                            path.write_bytes(content)

            port = unused_port()
            panel_log = scratch / "panel.log"
            with panel_log.open("w", encoding="utf-8") as log:
                panel = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "dashboard/app.py",
                                          "--server.headless", "true", "--server.address", "127.0.0.1",
                                          "--server.port", str(port)], cwd=ROOT, env=env,
                                         stdout=log, stderr=subprocess.STDOUT)
                try:
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline and panel.poll() is None:
                        try:
                            if httpx.get(f"http://127.0.0.1:{port}/_stcore/health", timeout=1).status_code == 200:
                                break
                        except httpx.HTTPError:
                            time.sleep(0.2)
                    else:
                        raise RuntimeError("Panel health 30 saniyede dönmedi.")
                finally:
                    panel.terminate()
                    try:
                        panel.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        panel.kill()
                        panel.wait(timeout=5)
            panel_text = panel_log.read_text(encoding="utf-8", errors="replace")
            has_traceback = "Traceback (most recent call last)" in panel_text
            print(f"PANEL HEALTH: {not has_traceback}; log_traceback={has_traceback}")
            if has_traceback:
                raise RuntimeError("Panel günlüğünde traceback var.")

            app_test = subprocess.run(
                [sys.executable, "-c", "from streamlit.testing.v1 import AppTest; names=('markdown','title','header','subheader','caption','info','warning','error','success'); a=AppTest.from_file('dashboard/app.py', default_timeout=60).run(); visible=' '.join(str(getattr(e,'value','')) for n in names for e in getattr(a,n,[])); print('STUDENT_RAW_MARKERS', any(x in visible for x in ('KampusAg','YurtAg','02:00:00:00:00:','qa-device-'))); a.radio[0].set_value('Yönetici').run(); visible=' '.join(str(getattr(e,'value','')) for n in names for e in getattr(a,n,[])); print('ADMIN_RAW_MARKERS', any(x in visible for x in ('KampusAg','YurtAg','02:00:00:00:00:','qa-device-'))); print('APPTEST_EXCEPTIONS', len(a.exception)); [print(e.message) for e in a.exception]"],
                cwd=ROOT, env=env, capture_output=True, text=True, timeout=90,
            )
            print("--- APPTEST ---\n" + app_test.stdout + app_test.stderr)
            if app_test.returncode != 0 or "APPTEST_EXCEPTIONS 0" not in app_test.stdout or "STUDENT_RAW_MARKERS False" not in app_test.stdout or "ADMIN_RAW_MARKERS False" not in app_test.stdout:
                raise RuntimeError("Panel AppTest başarısız.")
            print("Gizlilik: dashboard kaynakları ham SSID/BSSID/device_hash alanlarını render etmez; gerçek test SSID'leri yalnızca geçici DB'de kaldı.")
        finally:
            server.stop()
            # Windows geçici klasör temizliğinde alt sürecin dosya tanıtıcılarının kapanmasını bekle.
            time.sleep(0.5)


if __name__ == "__main__":
    main()
