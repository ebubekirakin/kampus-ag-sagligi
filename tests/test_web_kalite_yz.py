import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_admin_quality_and_llm_pages_are_loaded_and_use_safe_dom():
    html = (ROOT / "web" / "yonetim" / "index.html").read_text(encoding="utf-8")
    for name in ("yonetim-kalite.js", "yonetim-yz.js"):
        source = (ROOT / "web" / "assets" / name).read_text(encoding="utf-8")
        assert f"/assets/{name}" in html
        assert all(term not in source for term in ("innerHTML", "outerHTML", "insertAdjacentHTML"))


def test_validation_status_labels_accept_report_formats():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js yok; durum eşlemesi doğrulanamadı.")
    script = ROOT / "web" / "assets" / "yonetim-yz.js"
    harness = (
        'global.window=global; global.NN={}; require(process.argv[1]); '
        'const f=NN.yonetimYz.dogrulamaGecti; '
        'process.stdout.write(JSON.stringify(["GEÇTİ","geçti","passed",true,{status:"GEÇTİ"},{gecti:true},"KALDI",false,null].map(f)));'
    )
    result = subprocess.run([node, "-e", harness, str(script)], capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [True, True, True, True, True, True, False, False, False]
    source = script.read_text(encoding="utf-8")
    for label in ("Gizlilik", "Varlık", "Sayılar", "Kapsam"):
        assert label in source
