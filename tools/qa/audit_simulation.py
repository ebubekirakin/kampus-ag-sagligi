"""14 günlük simülasyon ve analiz akışını geçici kopyada uçtan uca sınar."""

import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import httpx

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.qa.audit_http import archive_repository

def find_free_port() -> int:
    """Yerel test sunucusu için boş bir port seçer."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    with tempfile.TemporaryDirectory(prefix="netnabiz-qa-pipeline-") as temporary:
        temp_root = Path(temporary) / "project"
        temp_root.mkdir()
        archive_repository(temp_root)

        # Anahtarlar yalnızca geçici test ayarında bulunur.
        config_path = temp_root / "config.toml"
        config_text = (temp_root / "config.example.toml").read_text(encoding="utf-8")
        config_text = config_text.replace(
            'database_path = "data/netnabiz.db"',
            f'database_path = "{(temp_root / "data" / "pipeline.db").as_posix()}"',
        )
        config_text = config_text.replace(
            "BU_DEGERI_KENDI_CONFIG_DOSYANDA_DEGISTIR", secrets.token_urlsafe(40)
        )
        config_text = config_text.replace(
            'api_key = "yerel-gelistirme-anahtari"',
            f'api_key = "{secrets.token_urlsafe(32)}"',
        )
        config_text = config_text.replace(
            'simulator_api_key = "yerel-simulator-anahtari"',
            f'simulator_api_key = "{secrets.token_urlsafe(32)}"',
        )
        config_path.write_text(config_text, encoding="utf-8")

        port = find_free_port()
        base_url = f"http://127.0.0.1:{port}"
        env = os.environ.copy()
        env["NETNABIZ_CONFIG"] = str(config_path)
        env["NO_PROXY"] = "127.0.0.1,localhost"
        env["no_proxy"] = "127.0.0.1,localhost"
        server_log = (Path(temporary) / "uvicorn.log").open("w", encoding="utf-8")
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host",
             "127.0.0.1", "--port", str(port), "--no-access-log", "--no-proxy-headers"],
            cwd=temp_root,
            env=env,
            stdout=server_log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    raise RuntimeError("Geçici API erken kapandı.")
                try:
                    if httpx.get(f"{base_url}/health", timeout=0.5).status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.1)
            else:
                raise TimeoutError("Geçici API 20 saniyede başlamadı.")

            generator = subprocess.run(
                [sys.executable, "data/generate_simulated.py", "--days", "14",
                 "--seed", "42", "--mode", "api", "--api-url",
                 f"{base_url}/measurements"],
                cwd=temp_root,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
            )
            print("=== 14 günlük simülasyon ===")
            print(generator.stdout)
            if generator.returncode:
                print(generator.stderr)
                return generator.returncode

            # Kayıt sayısını yalnızca geçici DB'nin depolama API'sinden al.
            count_script = (
                "from backend.config import load_config; from storage import get_store; "
                "print(get_store(load_config()).count_summary('simulated'))"
            )
            counts = subprocess.run(
                [sys.executable, "-c", count_script], cwd=temp_root, env=env,
                capture_output=True, text=True, encoding="utf-8", timeout=20,
            )
            print("Geçici DB sayımı:", counts.stdout.strip())

            for title, command in (
                ("=== Analiz ===", [sys.executable, "-m", "analytics.run", "--data", "simulated"]),
                ("=== Değerlendirme ===", [sys.executable, "-m", "analytics.evaluate"]),
            ):
                result = subprocess.run(
                    command, cwd=temp_root, env=env, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=180,
                )
                print(title)
                print(result.stdout)
                if result.returncode:
                    print(result.stderr)
                    return result.returncode
            return 0
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
            server_log.close()


if __name__ == "__main__":
    raise SystemExit(main())
