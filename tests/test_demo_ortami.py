from collections import Counter
from itertools import islice
import tomllib

from tools import prepare_demo


def test_demo_tum_bolgeleri_ve_saatleri_kapsar():
    kayitlar = list(prepare_demo.records(days=1))
    sayilar = Counter((kayit["zone"], kayit["timestamp"][11:13]) for kayit in kayitlar)
    assert len(sayilar) == len(prepare_demo.ZONES) * 24
    assert set(sayilar.values()) == {3}
    assert all(k["is_simulated"] == 1 and k["is_verified"] == 1 for k in kayitlar)


def test_demo_ayri_dosyalara_yazilir(tmp_path, monkeypatch):
    tek_kayit = list(islice(prepare_demo.records(days=1), 1))
    monkeypatch.setattr(prepare_demo, "DEMO_DIR", tmp_path / "demo")
    monkeypatch.setattr(prepare_demo, "records", lambda: iter(tek_kayit))
    prepare_demo.prepare()
    with (tmp_path / "demo" / "config.toml").open("rb") as dosya:
        ayar = tomllib.load(dosya)
    assert ayar["database_path"] == "data/demo/netnabiz-demo.db"
    assert ayar["admin_users_file"] == "data/demo/admin_users.json"
    assert ayar["public_data"] == "simulated"
    assert ayar["web_measure_enabled"] is True
    assert ayar["live_measure_enabled"] is True
    assert (tmp_path / "demo" / "netnabiz-demo.db").exists()
