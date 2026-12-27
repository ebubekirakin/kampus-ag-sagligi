"""Kayıtları gerekçeli ve izlenebilir biçimde elle doğrulama aracı."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import load_config
from storage import get_store


def main() -> int:
    parser = argparse.ArgumentParser(description="Doğrulanmamış gerçek kayıtları elle doğrula")
    parser.add_argument("--apply", action="store_true", help="Değişikliği uygula")
    parser.add_argument("--reason", help="Doğrulama gerekçesi")
    parser.add_argument("--confirm-on-campus", action="store_true", help="Toplayıcının kampüste olduğunu onayla")
    parser.add_argument("--zone")
    parser.add_argument("--since")
    parser.add_argument("--until")
    args = parser.parse_args()
    if args.apply and (not args.reason or not args.confirm_on_campus):
        parser.error("--apply ile --reason ve --confirm-on-campus zorunludur.")
    config = load_config()
    store = get_store(config)
    rows = store.load_dataframe("real", verified_only=False)
    mask = rows["is_verified"].eq(0) & rows["is_simulated"].eq(0)
    if args.zone is not None:
        mask &= rows["zone"].eq(args.zone)
    if args.since is not None:
        mask &= rows["timestamp"].ge(args.since)
    if args.until is not None:
        mask &= rows["timestamp"].le(args.until)
    count = int(mask.sum())
    print(f"Etkilenecek doğrulanmamış gerçek kayıt: {count}")
    if not args.apply:
        print("Kuru çalıştırma; veritabanı değiştirilmedi.")
        return 0
    if count == 0:
        print("Doğrulanacak kayıt bulunamadı; yedek alınmadı.")
        return 0
    note = f"{args.reason.strip()} ({datetime.now(timezone.utc).date().isoformat()})"
    store.backup_to(store.db_path.with_suffix(".manual-verify.bak"))
    changed = store.manual_verify_measurements(
        reason=args.reason, note=note, zone=args.zone, since=args.since, until=args.until
    )
    print(f"Elle doğrulanan kayıt: {changed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
