"""Gerçek saha ölçümüne başlamadan önce ortam ve güvenlik ön kontrollerini yapar."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tomllib

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

_EXAMPLE_SECRETS = {
    "",
    "BU_DEGERI_KENDI_CONFIG_DOSYANDA_DEGISTIR",
    "yerel-gelistirme-anahtari",
    "yerel-simulator-anahtari",
    "ORNEK_HASH_SALTINI_DEGISTIRIN",
    "ORNEK_API_ANAHTARINI_DEGISTIRIN",
}
_ROOT_KEYS = (
    "database_path",
    "verification_mode",
    "campus_ssids",
    "hash_salt",
    "api_key",
    "dev_mode",
    "zones",
)


def _print_item(code: str, passed: bool, message: str) -> None:
    tag = "[GEÇTİ]" if passed else "[KALDI]"
    print(f"{tag} ({code}) {message}")


def _check_root_keys_before_tables(raw_text: str) -> tuple[bool, str]:
    """Kök anahtarların ilk [tablo] başlığından önce tanımlandığını doğrular."""
    first_table_line = None
    lines = raw_text.splitlines()
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("[") and not stripped.startswith("[["):
            first_table_line = idx
            break
    if first_table_line is None:
        return True, "Tablo başlığı yok."

    header_prefix = "\n".join(lines[: first_table_line - 1])
    try:
        prefix_data = tomllib.loads(header_prefix)
    except tomllib.TOMLDecodeError as exc:
        return False, f"Kök bölüm ayrıştırılamadı: {exc}"

    missing = [key for key in _ROOT_KEYS if key not in prefix_data]
    if missing:
        return False, f"İlk [tablo] öncesinde eksik kök anahtarlar: {', '.join(missing)}"
    return True, "Tüm kök anahtarlar ilk [tablo] başlığından önce."


def _check_git_ignore_and_untracked(root: Path, targets: list[str]) -> tuple[bool, str]:
    """Gizli dosyaların git'te ignore edildiğini ve izlenmediğini doğrular."""
    try:
        ls_res = subprocess.run(
            ["git", "ls-files", "--", *targets],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        tracked = [line.strip() for line in ls_res.stdout.splitlines() if line.strip()]
        if tracked:
            return False, f"Git tarafından izlenen gizli/yerel dosyalar var: {', '.join(tracked)}"

        not_ignored = []
        for target in targets:
            ig_res = subprocess.run(
                ["git", "check-ignore", "-q", target],
                cwd=root,
                capture_output=True,
                timeout=10,
                check=False,
            )
            if ig_res.returncode != 0:
                not_ignored.append(target)
        if not_ignored:
            return False, f".gitignore kapsamında olmayan dosyalar: {', '.join(not_ignored)}"
        return True, "Gizli dosyalar ignore edilmiş ve Git'te izlenmiyor."
    except Exception as exc:
        return False, f"Git kontrolü çalıştırılamadı: {exc}"


def run_preflight(
    root: Path | None = None,
    real_config_path: Path | None = None,
    client_config_path: Path | None = None,
    check_git: bool = True,
) -> int:
    """Ön kontrolleri çalıştırır, sonucu yazdırır ve çıkış kodu (0/1) döner."""
    base_dir = root or _ROOT
    real_path = real_config_path or (base_dir / "config.real.toml")
    client_path = client_config_path or (base_dir / "client" / "client_config.toml")

    failures: list[str] = []

    # a) Dosyaların varlığı ve geçerli TOML olması
    real_cfg = None
    client_cfg = None
    real_raw = ""
    if not real_path.exists() or not client_path.exists():
        missing_files = [p.name for p in (real_path, client_path) if not p.exists()]
        _print_item("a", False, f"Eksik ayar dosyası: {', '.join(missing_files)}")
        failures.append("a: Eksik ayar dosyası")
    else:
        try:
            real_raw = real_path.read_text(encoding="utf-8")
            real_cfg = tomllib.loads(real_raw)
            client_cfg = tomllib.loads(client_path.read_text(encoding="utf-8"))
            _print_item("a", True, "config.real.toml ve client/client_config.toml mevcut ve geçerli TOML.")
        except (OSError, tomllib.TOMLDecodeError) as exc:
            _print_item("a", False, f"TOML okuma/yazım hatası: {exc}")
            failures.append("a: Geçersiz TOML")

    if real_cfg is None or client_cfg is None:
        print("HAZIR DEĞİL: Ayar dosyaları okunamadığı için kontroller tamamlanamadı.")
        return 1

    # b) Kök anahtarlar ilk [tablo] başlığından önce, zones dolu ve fazla boşluksuz mu?
    root_ok, root_msg = _check_root_keys_before_tables(real_raw)
    zones = real_cfg.get("zones", [])
    zones_ok = isinstance(zones, list) and len(zones) > 0 and all(isinstance(z, str) and z.strip() for z in zones)
    has_extra_space = isinstance(zones, list) and any(
        isinstance(z, str) and z != " ".join(z.split()) for z in zones
    )
    b_ok = root_ok and zones_ok and not has_extra_space
    if not root_ok:
        b_msg = root_msg
    elif not zones_ok:
        b_msg = "zones boş veya geçersiz."
    elif has_extra_space:
        b_msg = "Bölge adlarında fazla boşluk var."
    else:
        b_msg = f"zones dolu ({len(zones)} bölge)."
    _print_item("b", b_ok, b_msg)
    if not b_ok:
        failures.append(f"b: {b_msg}")

    # c) zones içinde "ÖRNEK" ile başlayan yer tutucu bölge kaldı mı?
    has_placeholder = any(
        isinstance(z, str) and z.strip().upper().startswith("ÖRNEK") for z in (zones if isinstance(zones, list) else [])
    )
    c_ok = zones_ok and not has_placeholder
    c_msg = "Gerçek bölge adlarını yaz (ÖRNEK ile başlayan yer tutucu kaldı)." if has_placeholder else "Yer tutucu bölge adı yok."
    _print_item("c", c_ok, c_msg)
    if not c_ok:
        failures.append("c: Gerçek bölge adlarını yaz")

    # d) campus_ssids her iki dosyada da boş değil ve eşit mi?
    real_ssids = real_cfg.get("campus_ssids")
    client_ssids = client_cfg.get("campus_ssids")
    lists_valid = (
        isinstance(real_ssids, list)
        and isinstance(client_ssids, list)
        and len(real_ssids) > 0
        and len(client_ssids) > 0
    )
    lists_equal = lists_valid and (real_ssids == client_ssids)
    if not lists_valid:
        d_msg = f"campus_ssids boş olmamalı (sunucu: {len(real_ssids) if isinstance(real_ssids, list) else 0} adet, istemci: {len(client_ssids) if isinstance(client_ssids, list) else 0} adet)."
    elif not lists_equal:
        d_msg = f"Sunucu ({len(real_ssids)} adet) ve istemci ({len(client_ssids)} adet) campus_ssids listeleri aynı değil."
    else:
        d_msg = f"Her iki dosyada da {len(real_ssids)} adet ağ adı tanımlı ve eşleşiyor."
    _print_item("d", lists_equal, d_msg)
    if not lists_equal:
        failures.append(f"d: {d_msg}")

    # e) api_key eşitliği (SHA-256 özet) ve örnek/boş sır kontrolü
    r_key = str(real_cfg.get("api_key") or "")
    c_key = str(client_cfg.get("api_key") or "")
    r_salt = str(real_cfg.get("hash_salt") or "")
    keys_not_example = (
        r_key not in _EXAMPLE_SECRETS
        and not r_key.startswith("ORNEK_")
        and c_key not in _EXAMPLE_SECRETS
        and not c_key.startswith("ORNEK_")
        and r_salt not in _EXAMPLE_SECRETS
        and not r_salt.startswith("ORNEK_")
    )
    keys_equal = bool(r_key) and (
        hashlib.sha256(r_key.encode("utf-8")).digest()
        == hashlib.sha256(c_key.encode("utf-8")).digest()
    )
    e_ok = keys_not_example and keys_equal
    if not keys_not_example:
        e_msg = "api_key veya hash_salt boş ya da örnek değer içeriyor."
    elif not keys_equal:
        e_msg = "Sunucu ve istemci api_key değerleri eşit değil."
    else:
        e_msg = "api_key değerleri eşit ve sırlar özel olarak ayarlanmış."
    _print_item("e", e_ok, e_msg)
    if not e_ok:
        failures.append(f"e: {e_msg}")

    # f) verification_mode == "ssid", dev_mode == False, database_path == "data/real.db", simulator_api_key yok
    v_mode = real_cfg.get("verification_mode")
    d_mode = real_cfg.get("dev_mode")
    db_path_val = real_cfg.get("database_path")
    has_sim_key = "simulator_api_key" in real_cfg and bool(str(real_cfg.get("simulator_api_key") or "").strip())
    f_ok = (v_mode == "ssid") and (d_mode is False) and (db_path_val == "data/real.db") and not has_sim_key
    f_msg = (
        f"verification_mode={v_mode}, dev_mode={d_mode}, database_path={db_path_val}, simulator_api_key={'var' if has_sim_key else 'yok'}."
    )
    _print_item("f", f_ok, f_msg)
    if not f_ok:
        failures.append(f"f: {f_msg}")

    # g) Git ignore ve izlenmeme kontrolü
    if check_git:
        g_ok, g_msg = _check_git_ignore_and_untracked(
            base_dir,
            ["config.real.toml", "client/client_config.toml", "data/real.db", "data/netnabiz.db"],
        )
    else:
        g_ok, g_msg = True, "Test ortamında git kontrolü atlandı."
    _print_item("g", g_ok, g_msg)
    if not g_ok:
        failures.append(f"g: {g_msg}")

    # h) data/real.db varsa kayıt sayısı (bilgi amaçlı, KALDI sayılmaz)
    db_file = base_dir / str(db_path_val or "data/real.db")
    if db_file.exists():
        try:
            from storage import get_store
            count = get_store(real_cfg).count_summary("all")["total"]
            _print_item("h", True, f"data/real.db mevcut; kayıt sayısı: {count} (bilgi amaçlı).")
        except Exception as exc:
            _print_item("h", True, f"data/real.db mevcut ancak sayı okunamadı ({exc}) (bilgi amaçlı).")
    else:
        _print_item("h", True, "data/real.db henüz oluşturulmamış (0 kayıt, bilgi amaçlı).")

    # i) Gerçek DB doğrulama yöntemlerinin tutarlılığı (salt okunur denetim)
    if not db_file.exists():
        i_ok, i_msg = True, "real.db henüz yok; tutarlılık kontrolü atlandı."
    else:
        try:
            from tools.check_db_consistency import find_inconsistencies
            bad_ids = find_inconsistencies(real_cfg)
            i_ok = not bad_ids
            i_msg = f"real.db uyumsuz satır: {len(bad_ids)}. İlk 10 id: {', '.join(map(str, bad_ids[:10])) if bad_ids else 'yok'}."
        except Exception as exc:
            i_ok, i_msg = False, f"real.db tutarlılık kontrolü çalışmadı ({type(exc).__name__})."
    _print_item("i", i_ok, i_msg)
    if not i_ok:
        failures.append(f"i: {i_msg}")

    # j) Yönetici kullanıcısı tanımlı mı? (bilgi amaçlı, KALDI sayılmaz; içerik yazdırılmaz)
    admin_raw = real_cfg.get("admin_users_file") or "data/admin_users.json"
    admin_file = Path(str(admin_raw))
    if not admin_file.is_absolute():
        admin_file = base_dir / admin_file
    if admin_file.exists():
        try:
            admin_data = json.loads(admin_file.read_text(encoding="utf-8"))
            admin_users = admin_data.get("users") if isinstance(admin_data, dict) else None
            admin_count = len(admin_users) if isinstance(admin_users, dict) else 0
            _print_item("j", True, f"Yönetici dosyası mevcut; tanımlı yönetici sayısı: {admin_count} (bilgi amaçlı).")
        except (OSError, json.JSONDecodeError):
            _print_item("j", True, "Yönetici dosyası mevcut ancak okunamadı (bilgi amaçlı).")
    else:
        _print_item("j", True, "Yönetici dosyası henüz oluşturulmamış (0 yönetici, bilgi amaçlı).")

    if failures:
        print(f"HAZIR DEĞİL: {'; '.join(failures)}")
        return 1
    print("HAZIR")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="NetNabız gerçek veri toplama ön kontrolü")
    parser.add_argument("--no-git", action="store_true", help="Git ignore kontrolünü atla")
    args = parser.parse_args()
    raise SystemExit(run_preflight(check_git=not args.no_git))


if __name__ == "__main__":
    main()
