import json
import re
import shutil
import subprocess

import pytest

from backend.config import BASE_DIR


def test_measurement_screen_is_wired_and_uses_safe_dom():
    index = (BASE_DIR / "web" / "index.html").read_text(encoding="utf-8")
    student = (BASE_DIR / "web" / "assets" / "ogrenci.js").read_text(encoding="utf-8")
    discover = (BASE_DIR / "web" / "assets" / "ogrenci-kesfet.js").read_text(encoding="utf-8")
    measure = (BASE_DIR / "web" / "assets" / "ogrenci-olc.js").read_text(encoding="utf-8") if (BASE_DIR / "web" / "assets" / "ogrenci-olc.js").exists() else ""

    assert 'src="/assets/ogrenci-olc.js"' in index
    assert 'href="#/olc"' in index
    assert 'href: "#/olc"' in discover
    assert 'rota.ad === "olc"' in student
    assert "Ölçümün anonim olarak kaydedilmesini kabul ediyorum" in measure
    assert "Sinyal gücü ve modem bilgisi tarayıcıdan alınamaz." in measure
    for source in (index, student, discover, measure):
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function", source)
        assert not re.search(r"https?://", source)
    assert "NN.el(" in measure and "textContent" in measure


def test_measurement_calculations_in_node_when_available():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js yok; NN.olc.hesapla doğrulanamadı.")
    script_path = BASE_DIR / "web" / "assets" / "ogrenci-olc.js"
    harness = (
        "global.NN = {}; require(process.argv[1]); "
        "process.stdout.write(JSON.stringify(NN.olc.hesapla([10,20,30],2,8,524288,1000,262144,1000)));"
    )
    result = subprocess.run([node, "-e", harness, str(script_path)], capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    assert values["rtt_ms"] == 20
    assert values["loss_pct"] == 25
    assert values["down_mbps"] == pytest.approx(4.194304)
    assert values["up_mbps"] == pytest.approx(2.097152)
