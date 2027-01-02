"""Jüri gösterimi için ayrı, yalnızca simüle veri içeren ortamı hazırlar."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import os
import random
import re
import tempfile

from storage import get_store

ROOT = Path(__file__).resolve().parents[1]
DEMO_DIR = ROOT / "data" / "demo"
ZONES = [
    "Kütüphane Zemin Kat Okuma salonu",
    "Kütüphane 1. Kat Çalışma salonu",
    "Kütüphane 2. Kat Araştırma salonu",
    "Kütüphane 3. Kat Sessiz salon",
    "Teknoloji Fakültesi A Blok Zemin Kat Giriş",
    "Teknoloji Fakültesi A Blok 1. Kat Çalışma salonu",
    "Teknoloji Fakültesi A Blok Laboratuvar-1",
    "Teknoloji Fakültesi A Blok 2. Kat Derslik",
    "Teknoloji Fakültesi A Blok 3. Kat Derslik",
    "Teknoloji Fakültesi B Blok Bodrum Kat Çalışma salonu",
    "Teknoloji Fakültesi B Blok Zemin Kat Giriş",
    "Teknoloji Fakültesi B Blok 1. Kat Derslik",
    "Teknoloji Fakültesi B Blok 2. Kat Derslik",
    "Teknoloji Fakültesi B Blok 3. Kat Derslik",
    "Yemekhane Zemin Kat",
    "Öğrenci İşleri Giriş Kat",
]


def records(days=14):
    """Her bölge ve saat için üç örnek üretir. Saatler UTC tabanındadır."""
    rng = random.Random(42)
    end = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=days)
    for day in range(days):
        date = start + timedelta(days=day)
        for hour in range(24):
            for index, zone in enumerate(ZONES):
                profile = index % 5
                busy = date.weekday() < 5 and (12 <= hour < 14 or 16 <= hour < 19)
                for sample in range(3):
                    rtt = max(1, (24, 34, 52, 82, 145)[profile] + (35 if busy else 0) + rng.uniform(-5, 5))
                    yield {
                        "device_hash": "demo-collector-" + str(sample),
                        "source": "desktop", "bssid": "DEMO-AP-" + str(index + 1),
                        "rssi_dbm": (-55, -61, -67, -79, -83)[profile] + rng.uniform(-2, 2),
                        "rtt_ms": round(rtt, 1),
                        "loss_pct": round(max(0, (0.3, 0.8, 2, 5, 12)[profile] + rng.uniform(-0.3, 0.3)), 2),
                        "down_mbps": round(max(1, (95, 75, 50, 24, 9)[profile] - (7 if busy else 0) + rng.uniform(-3, 3)), 1),
                        "up_mbps": round(max(1, (35, 28, 20, 10, 4)[profile] + rng.uniform(-1, 1)), 1),
                        "zone": zone, "timestamp": (date + timedelta(hours=hour, minutes=sample * 15)).isoformat(),
                        "campus_confidence": 1.0, "is_verified": 1, "is_simulated": 1,
                    }


def prepare():
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    database = DEMO_DIR / "netnabiz-demo.db"
    config_path = DEMO_DIR / "config.toml"
    if not config_path.exists():
        # Yalnızca herkese açık örnek ayarı temel al.
        config = (ROOT / "config.example.toml").read_text(encoding="utf-8")
        config = re.sub(r'^database_path\s*=.*$', 'database_path = "data/demo/netnabiz-demo.db"', config, count=1, flags=re.M)
        zone_text = "zones = " + json.dumps(ZONES, ensure_ascii=False, indent=2)
        config, count = re.subn(r'^zones\s*=\s*\[.*?^\]', lambda _: zone_text, config, count=1, flags=re.M | re.S)
        if count != 1:
            raise RuntimeError("Örnek ayardaki bölge listesi bulunamadı.")
        config = re.sub(r'^public_data\s*=.*$', 'public_data = "simulated"', config, count=1, flags=re.M)
        config = re.sub(r'^web_measure_enabled\s*=.*$', 'web_measure_enabled = true', config, count=1, flags=re.M)
        config = re.sub(r'^live_measure_enabled\s*=.*$', 'live_measure_enabled = true', config, count=1, flags=re.M)
        config = re.sub(r'^admin_users_file\s*=.*$', 'admin_users_file = "data/demo/admin_users.json"', config, count=1, flags=re.M)
        config_path.write_text(config, encoding="utf-8")
    else:
        # Önceki demo ayarında yeni seçenek bulunmayabilir.
        config = config_path.read_text(encoding="utf-8")
        if not re.search(r'^live_measure_enabled\s*=', config, flags=re.M):
            config = "live_measure_enabled = true\n" + config
            config_path.write_text(config, encoding="utf-8")
    if not database.exists():
        # Tamamlanmamış üretimi etkin veritabanı olarak bırakma.
        with tempfile.TemporaryDirectory(dir=DEMO_DIR) as folder:
            temporary = Path(folder) / "demo.db"
            store = get_store({"database_path": str(temporary), "storage": {"wal_mode": False}})
            store.init_schema()
            count = 0
            for record in records():
                store.insert_measurement(record)
                count += 1
            os.replace(temporary, database)
        print(f"Demo veritabanı hazır, {count} simüle ölçüm oluşturuldu.")
    else:
        print("Mevcut demo veritabanı kullanılacak.")
    print("Demo ayarı hazır: data/demo/config.toml")


if __name__ == "__main__":
    prepare()
