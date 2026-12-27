"""İstemcinin SSID okunamadığında güvenli biçimde durduğunu sınar."""

import pytest


def test_wifi_check_status_never_returns_network_values():
    from client.main import wifi_check_status

    status = wifi_check_status(
        {"connected": True, "ssid": "secret-name", "bssid": "aa:bb:cc:dd:ee:ff", "rssi_dbm": -55},
        ["secret-name"],
    )
    assert all(status.values())
    assert "secret-name" not in str(status)
    assert "aa:bb" not in str(status)


def test_missing_ssid_stops_before_network_test_or_send(monkeypatch, capsys):
    from client import main as client_main

    monkeypatch.setattr(client_main, "get_wifi_info", lambda debug=False: {"connected": True, "ssid": None})
    monkeypatch.setattr(client_main, "run_network_tests", lambda *args, **kwargs: pytest.fail("test should not run"))
    monkeypatch.setattr(client_main.httpx, "post", lambda *args, **kwargs: pytest.fail("send should not run"))
    client_main.perform_single_measurement(
        {"campus_ssids": ["dummy"]}, "Test alanı", "test-hash"
    )
    assert "Ağ adı (SSID) okunamadı" in capsys.readouterr().out


def test_check_wifi_cli_returns_nonzero_when_not_ready(monkeypatch, capsys):
    from client import main as client_main

    monkeypatch.setattr(client_main, "load_client_config", lambda: {"campus_ssids": ["dummy"]})
    monkeypatch.setattr(client_main, "get_wifi_info", lambda debug=False: {"connected": False, "ssid": None})
    monkeypatch.setattr("sys.argv", ["client.main", "--check-wifi"])
    assert client_main.main() == 1
    assert "HAZIR DEĞİL" in capsys.readouterr().out
