"""Gerçek ölçümlerin doğrulama işaretlerini salt okunur denetler."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import load_config
from storage import get_store


def find_inconsistencies(config: dict) -> list[int]:
    rows = get_store(config).load_dataframe("real", verified_only=False)
    bad: list[int] = []
    ssid_mode = config.get("verification_mode", "ip") == "ssid"
    for row in rows.to_dict("records"):
        method = row.get("verification_method", "server")
        confidence = float(row.get("campus_confidence") or 0)
        verified = int(row.get("is_verified") or 0)
        inconsistent = method == "manual" and not str(row.get("verification_note") or "").strip()
        if method == "server" and ssid_mode:
            inconsistent |= confidence not in (0.0, 0.7)
            inconsistent |= verified != int(confidence >= 0.5)
            inconsistent |= verified == 1 and not str(row.get("ssid") or "").strip()
        if inconsistent:
            bad.append(int(row["id"]))
    return bad


def main() -> int:
    bad = find_inconsistencies(load_config())
    print(f"Uyumsuz satır sayısı: {len(bad)}")
    print("İlk 10 id: " + (", ".join(map(str, bad[:10])) if bad else "yok"))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
