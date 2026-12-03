"""Streamlit panelinin başsız modda yerel olarak açıldığını denetler."""

import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import httpx


ROOT = Path(__file__).resolve().parents[2]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> int:
    port = free_port()
    env = os.environ.copy()
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    with tempfile.TemporaryDirectory(prefix="netnabiz-qa-dashboard-") as temporary:
        log_path = Path(temporary) / "streamlit.log"
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [sys.executable, "-m", "streamlit", "run", "dashboard/app.py",
                 "--server.headless", "true", "--server.address", "127.0.0.1",
                 "--server.port", str(port), "--browser.gatherUsageStats", "false"],
                cwd=ROOT,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            status = None
            try:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        break
                    try:
                        response = httpx.get(
                            f"http://127.0.0.1:{port}/_stcore/health", timeout=1
                        )
                        status = response.status_code
                        if status == 200:
                            break
                    except httpx.HTTPError:
                        time.sleep(0.2)
                print(f"Streamlit health status: {status}; process_exit={process.poll()}")
            finally:
                # Windows'ta Streamlit watcher alt süreç bırakabildiğinden,
                # yalnızca bu test sürecinin ağacını kapat.
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
                if process.poll() is None:
                    process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)

        output = log_path.read_text(encoding="utf-8", errors="replace")
        has_traceback = "Traceback (most recent call last)" in output
        print(f"Traceback in stdout/stderr: {has_traceback}")
        if status != 200 or has_traceback:
            print(output[-3000:])
            return 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
