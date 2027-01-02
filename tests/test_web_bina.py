"""Bina kesitlerinin örnek bölgelerle eşleşmesini sınar."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_building_script_is_loaded():
    assert '/assets/binalar.js' in (ROOT / "web/index.html").read_text(encoding="utf-8")
    source = (ROOT / "web/assets/binalar.js").read_text(encoding="utf-8")
    assert all(word not in source for word in ("innerHTML", "outerHTML", "console.log"))


def test_building_floor_matching():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node yok; kat eşleşmeleri doğrulanamadı")
    script = """
    require('./web/assets/binalar.js');
    const zones = [
      'Kütüphane Zemin Kat',
      'Teknoloji Fakültesi A Blok Laboratuvar-1',
      'Teknoloji Fakültesi A Blok 1. Kat Çalışma salonu',
      'Teknoloji Fakültesi B Blok Bodrum Kat Çalışma salonu',
      'Yemekhane Zemin Kat'
    ].map(ad => ({ad}));
    const result = NN.binalar.eslestir(zones);
    process.stdout.write(JSON.stringify({
      floors: result.binalar.map(b => [b.sablon.id, Object.keys(b.katlar).filter(k => b.katlar[k].length).map(k => [k, b.katlar[k].length])]),
      unmatched: result.eslesmeyen.length
    }));
    """
    output = subprocess.run([node, "-e", script], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=10, check=True)
    result = json.loads(output.stdout)
    assert result["floors"] == [
        ["kutuphane", [["Zemin Kat", 1]]],
        ["teknoloji-a", [["1. Kat", 2]]],
        ["teknoloji-b", [["Bodrum Kat", 1]]],
    ]
    assert result["unmatched"] == 1
