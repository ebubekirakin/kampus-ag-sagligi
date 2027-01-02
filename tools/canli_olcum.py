"""Mevcut hız ölçümünü çalıştırır ve sayısal sonucu panel önizlemesine bırakır."""
from datetime import datetime, timezone
import json
from math import isfinite
from pathlib import Path
import tomllib

from client.network_tests import run_network_tests

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "canli_sunum.json"


def make_preview(values: dict, measured_at: datetime) -> dict:
    """Yalnızca dört sayısal alanı ve ölçüm zamanını önizlemeye alır."""
    result = {"timestamp": measured_at.isoformat()}
    for key in ("rtt_ms", "loss_pct", "down_mbps", "up_mbps"):
        value = values.get(key)
        valid = isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and value >= 0
        result[key] = value if valid and (key != "loss_pct" or value <= 100) else None
    return result


def run_preview() -> dict:
    """Ölçümü çalıştırır ve yalnızca sayısal önizlemeyi kaydeder."""
    with (ROOT / "client" / "client_config.example.toml").open("rb") as file:
        example = tomllib.load(file)
    targets = {key: example[key] for key in ("latency_target", "download_url", "upload_url")}
    values = run_network_tests(targets)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    preview = make_preview(values, datetime.now(timezone.utc))
    temporary = OUTPUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(preview, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    temporary.replace(OUTPUT)
    return preview


def main() -> None:
    print("Bu sunum mevcut hız testi hedeflerine bağlanır ve veri trafiği oluşturur.")
    if input("Ölçümü başlatmak için E yazın: ").strip().casefold() != "e":
        print("Ölçüm başlatılmadı.")
        return
    print("Ölçüm sürüyor…")
    values = run_preview()
    for key, label in (("rtt_ms", "Gecikme"), ("loss_pct", "Başarısız bağlantı oranı"),
                       ("down_mbps", "İndirme"), ("up_mbps", "Yükleme")):
        print(f"{label}: {values.get(key) if values.get(key) is not None else 'Ölçülemedi'}")
    print("Sonuç hazır. NetNabız içindeki Ölç ekranında canlı önizlemeyi yenileyin.")


if __name__ == "__main__":
    main()
