"""Ürün kopyasında hata enjekte edip testlerin yakalayıp yakalamadığını ölçer."""

from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[2]
PYTHON = sys.executable

MUTATIONS = [
    (
        "İstemci güven skoruna güvenme",
        "backend/main.py",
        "campus_confidence = calculate_campus_confidence(client_ip, config)",
        "campus_confidence = measurement.campus_confidence",
        ["tests/test_security.py::TestServerSecurity::test_real_measurement_recalculates_client_verification"],
    ),
    (
        "Cihaz hash'ini HMAC ile sakla",
        "backend/main.py",
        "stored_device_hash = hash_device_id(measurement.device_hash, salt)",
        "stored_device_hash = measurement.device_hash",
        ["tests/test_security.py::TestServerSecurity::test_salt_changes_value_stored_in_database"],
    ),
    (
        "Anomaliyi yalnızca kötü yönde işaretle",
        "analytics/anomaly.py",
        "if robust_z <= z_threshold:",
        "if abs(robust_z) <= z_threshold:",
        ["tests/test_analytics.py::TestAnomalyDetection::test_negative_robust_z_score_is_not_reported"],
    ),
    (
        "Terminalde ham BSSID gösterme",
        "analytics/run.py",
        "display_issues = mask_issues_bssids(issues, alias_map)",
        "display_issues = issues",
        ["tests/test_analytics.py::test_analytics_run_masks_raw_bssid"],
    ),
    (
        "HTML metnini escape et",
        "dashboard/theme.py",
        "safe_text = escape(str(report_text)).replace(\"\\n\", \"<br/>\")",
        "safe_text = str(report_text).replace(\"\\n\", \"<br/>\")",
        ["tests/test_llm.py::TestThemeReportComponents::test_report_card_escapes_xss"],
    ),
    (
        "Depo sorgusunda LIMIT/OFFSET uygula",
        "storage/sqlite_store.py",
        'query += " ORDER BY id DESC LIMIT ? OFFSET ?;"\n        params.extend([limit, offset])',
        'query += " ORDER BY id DESC;"',
        ["tests/test_storage_contract.py::TestStorageContract::test_fetch_filters_and_pagination"],
    ),
]


def extract_clean_copy(destination: Path) -> None:
    archive = subprocess.run(
        ["git", "archive", "--format=tar", "HEAD"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
        timeout=20,
    )
    import io
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as bundle:
        bundle.extractall(destination, filter="data")


def main() -> None:
    for number, (name, relative, original, replacement, targets) in enumerate(MUTATIONS, 1):
        with tempfile.TemporaryDirectory(prefix=f"netnabiz-mutation-{number}-") as temp:
            copy = Path(temp)
            extract_clean_copy(copy)
            source = copy / relative
            contents = source.read_text(encoding="utf-8")
            if original not in contents:
                print(f"DOĞRULANAMADI | {name} | mutasyon hedef satırı bulunamadı")
                continue
            source.write_text(contents.replace(original, replacement, 1), encoding="utf-8")
            run = subprocess.run(
                [PYTHON, "-m", "pytest", "-q", *targets],
                cwd=copy,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            )
            caught = run.returncode != 0
            final_lines = (run.stdout or run.stderr).splitlines()[-3:]
            print(f"{'YAKALANDI' if caught else 'KAÇTI'} | {name} | exit={run.returncode}")
            for line in final_lines:
                print(f"  {line}")


if __name__ == "__main__":
    main()
