"""tools/preflight.py için birim testler (geçici dosyalarla çalışır, sır yazdırmaz)."""

from pathlib import Path
import pytest

from tools.preflight import run_preflight


def _write_pair(
    tmp_path: Path,
    *,
    zones: list[str] | None = None,
    real_ssids: list[str] | None = None,
    client_ssids: list[str] | None = None,
    real_key: str = "real-secret-api-key-1234567890",
    client_key: str = "real-secret-api-key-1234567890",
    hash_salt: str = "real-secret-hash-salt-1234567890",
) -> tuple[Path, Path]:
    zones_list = zones if zones is not None else ["Kütüphane 1. kat Okuma salonu", "Yemekhane Zemin Kat"]
    r_ssids = real_ssids if real_ssids is not None else ["TestKampus"]
    c_ssids = client_ssids if client_ssids is not None else ["TestKampus"]

    real_path = tmp_path / "config.real.toml"
    client_path = tmp_path / "client_config.toml"

    zones_toml = ", ".join(f'"{z}"' for z in zones_list)
    r_ssids_toml = ", ".join(f'"{s}"' for s in r_ssids)
    c_ssids_toml = ", ".join(f'"{s}"' for s in c_ssids)

    real_path.write_text(
        f'database_path = "data/real.db"\n'
        f'verification_mode = "ssid"\n'
        f'campus_ssids = [{r_ssids_toml}]\n'
        f'hash_salt = "{hash_salt}"\n'
        f'api_key = "{real_key}"\n'
        f'dev_mode = false\n'
        f'zones = [{zones_toml}]\n\n'
        f'[storage]\nbackend = "sqlite"\n',
        encoding="utf-8",
    )
    client_path.write_text(
        f'server_url = "http://127.0.0.1:8000"\n'
        f'api_key = "{client_key}"\n'
        f'campus_ssids = [{c_ssids_toml}]\n',
        encoding="utf-8",
    )
    return real_path, client_path


class TestPreflight:
    def test_valid_configs_return_zero_and_hide_secrets(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        real_p, client_p = _write_pair(tmp_path)
        code = run_preflight(root=tmp_path, real_config_path=real_p, client_config_path=client_p, check_git=False)
        out = capsys.readouterr().out
        assert code == 0
        assert "HAZIR\n" in out
        assert "real-secret-api-key-1234567890" not in out
        assert "real-secret-hash-salt-1234567890" not in out
        assert "TestKampus" not in out

    def test_placeholder_zone_returns_one(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        real_p, client_p = _write_pair(tmp_path, zones=["ÖRNEK-BİNA 1. kat ÖRNEK-ALAN"])
        code = run_preflight(root=tmp_path, real_config_path=real_p, client_config_path=client_p, check_git=False)
        out = capsys.readouterr().out
        assert code == 1
        assert "HAZIR DEĞİL" in out
        assert "Gerçek bölge adlarını yaz" in out

    def test_empty_campus_ssids_returns_one(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        real_p, client_p = _write_pair(tmp_path, real_ssids=[], client_ssids=[])
        code = run_preflight(root=tmp_path, real_config_path=real_p, client_config_path=client_p, check_git=False)
        out = capsys.readouterr().out
        assert code == 1
        assert "HAZIR DEĞİL" in out

    def test_mismatched_api_keys_returns_one_without_leaking_values(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        real_p, client_p = _write_pair(
            tmp_path,
            real_key="gizli-sunucu-anahtari-999",
            client_key="gizli-istemci-anahtari-111",
        )
        code = run_preflight(root=tmp_path, real_config_path=real_p, client_config_path=client_p, check_git=False)
        out = capsys.readouterr().out
        assert code == 1
        assert "HAZIR DEĞİL" in out
        assert "gizli-sunucu-anahtari-999" not in out
        assert "gizli-istemci-anahtari-111" not in out

    def test_mismatched_ssid_lists_returns_one(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        real_p, client_p = _write_pair(tmp_path, real_ssids=["AgA"], client_ssids=["AgB"])
        code = run_preflight(root=tmp_path, real_config_path=real_p, client_config_path=client_p, check_git=False)
        out = capsys.readouterr().out
        assert code == 1
        assert "HAZIR DEĞİL" in out
        assert "AgA" not in out and "AgB" not in out

    def test_zone_with_extra_whitespace_returns_one(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
        real_p, client_p = _write_pair(tmp_path, zones=["  Kütüphane   Zemin Kat  "])
        code = run_preflight(root=tmp_path, real_config_path=real_p, client_config_path=client_p, check_git=False)
        out = capsys.readouterr().out
        assert code == 1
        assert "HAZIR DEĞİL" in out
        assert "Bölge adlarında fazla boşluk var" in out
