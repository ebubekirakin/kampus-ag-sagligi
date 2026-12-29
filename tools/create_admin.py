"""Yönetici hesabı oluşturma ve güncelleme aracı."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import getpass
import hashlib
import json
from pathlib import Path
import re
import secrets
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import load_config

PBKDF2_ITERATIONS = 600_000
USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 256


def resolve_admin_users_path(config: dict, override_path: str | None = None) -> Path:
    """Yönetici kullanıcı dosyasının mutlak yolunu çözer."""
    raw = override_path or config.get("admin_users_file") or "data/admin_users.json"
    path = Path(str(raw))
    if not path.is_absolute():
        path = ROOT / path
    return path


def validate_username(username: str) -> str:
    """Kullanıcı adının biçim ve uzunluk kurallarını doğrular."""
    cleaned = username.strip()
    if not USERNAME_RE.fullmatch(cleaned):
        raise ValueError(
            "Kullanıcı adı 1-64 karakter olmalı ve yalnızca harf, rakam, '.', '_', '-' içermelidir."
        )
    return cleaned


def validate_password(password: str, username: str) -> None:
    """Şifre uzunluğu ve kullanıcı adından farklı olma kuralını doğrular."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Şifre en az {MIN_PASSWORD_LENGTH} karakter olmalıdır.")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"Şifre en fazla {MAX_PASSWORD_LENGTH} karakter olabilir.")
    if password == username:
        raise ValueError("Şifre kullanıcı adıyla aynı olamaz.")


def hash_password(password: str, *, iterations: int | None = None) -> dict[str, object]:
    """Şifreyi rastgele 16 bayt tuz ve PBKDF2-HMAC-SHA256 ile özetler."""
    rounds = int(iterations if iterations is not None else PBKDF2_ITERATIONS)
    if rounds < 1:
        raise ValueError("Yineleme sayısı pozitif olmalıdır.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
    return {
        "algorithm": "pbkdf2_hmac_sha256",
        "iterations": rounds,
        "salt_hex": salt.hex(),
        "hash_hex": digest.hex(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def load_admin_users(path: Path) -> dict:
    """Mevcut yönetici kullanıcı dosyasını okur; yoksa boş yapı döner."""
    if not path.exists():
        return {"users": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("users"), dict):
        raise ValueError("Yönetici kullanıcı dosyası beklenen JSON yapısında değil.")
    return data


def save_admin_user(
    path: Path,
    username: str,
    password: str,
    *,
    confirm_overwrite=None,
) -> bool:
    """Kullanıcıyı özetleyerek dosyaya yazar; var olan kullanıcıda açık onay ister."""
    valid_username = validate_username(username)
    validate_password(password, valid_username)
    data = load_admin_users(path)
    users = data["users"]

    if valid_username in users:
        answer = (
            confirm_overwrite(valid_username)
            if confirm_overwrite is not None
            else input(f"'{valid_username}' kullanıcısı zaten var. Güncellemek için 'evet' yazın: ")
        )
        if str(answer).strip().lower() != "evet":
            return False

    users[valid_username] = hash_password(password)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="NetNabız yönetici kullanıcısı oluştur veya güncelle")
    parser.add_argument("--file", help="Opsiyonel yönetici JSON dosya yolu")
    args = parser.parse_args()

    config = load_config()
    target_path = resolve_admin_users_path(config, args.file)

    try:
        raw_username = input("Yönetici kullanıcı adı (1-64, harf/rakam/._-): ")
        valid_username = validate_username(raw_username)
        first_password = getpass.getpass("Şifre (en az 10 karakter): ")
        second_password = getpass.getpass("Şifre (tekrar): ")
        if first_password != second_password:
            print("Girilen şifreler eşleşmiyor.", file=sys.stderr)
            return 1
        saved = save_admin_user(target_path, valid_username, first_password)
    except ValueError as error:
        print(f"Hata: {error}", file=sys.stderr)
        return 1

    if not saved:
        print("İşlem iptal edildi; mevcut yönetici güncellenmedi.")
        return 1
    print(f"Yönetici kaydı güncellendi: {target_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
