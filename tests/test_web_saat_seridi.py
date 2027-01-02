"""Saat şeridinin ortak bantlarını ve özetini sınar."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_hour_strip_sources_are_connected():
    graph = (ROOT / "web/assets/grafik.js").read_text(encoding="utf-8")
    detail = (ROOT / "web/assets/ogrenci-bolge.js").read_text(encoding="utf-8")
    discover = (ROOT / "web/assets/ogrenci-kesfet.js").read_text(encoding="utf-8")
    measurement = (ROOT / "web/assets/ogrenci-olc.js").read_text(encoding="utf-8")
    assert "saatSeridi" in graph and "saatSeridi" in detail and "saatSeridi" in discover
    assert "adimHalka" in measurement and "gecikmeSkalasi" in measurement
    for source in (graph, detail, discover, measurement):
        assert all(word not in source for word in ("innerHTML", "outerHTML", "console.log"))


def test_hour_strip_summary_and_bands():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node yok; bant ve özet doğrulanamadı")
    script = """
    require('./web/assets/ortak.js');
    require('./web/assets/grafik.js');
    process.stdout.write(JSON.stringify({
      bands: [null, 0, 49, 50, 150, 151].map(NN.saatBandi),
      empty: NN.grafik.saatSeridiOzeti([null, null]),
      summary: NN.grafik.saatSeridiOzeti([null, 30, 40, 180, 200])
    }));
    """
    result = subprocess.run([node, "-e", script], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True, timeout=10)
    data = json.loads(result.stdout)
    assert data["bands"] == ["veri-yok", "rahat", "rahat", "orta", "orta", "yogun"]
    assert data["empty"] == ""
    assert data["summary"] == "En sakin saat 01:00-03:00; 03:00-05:00 arası yoğun."
