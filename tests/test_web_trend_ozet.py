"""Yönetici bölge özetlerinin veriden üretildiğini sınar."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_trend_sources_use_safe_dom():
    for name in ("grafik.js", "yonetim-trendler.js", "yonetim-genel.js"):
        source = (ROOT / "web/assets" / name).read_text(encoding="utf-8")
        assert all(word not in source for word in ("innerHTML", "outerHTML", "console.log"))


def test_region_summary_from_hourly_values():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node yok; özet hesabı doğrulanamadı")
    script = """
    global.window = global;
    require('./web/assets/ortak.js');
    require('./web/assets/yonetim-trendler.js');
    const summarize = NN.yonetimTrendler.bolgeOzetleri;
    const result = summarize([
      {ad:'A', saatlik_medyan_gecikme_ms:[20, 30, null]},
      {ad:'B', saatlik_medyan_gecikme_ms:[160, 200, 250]},
      {ad:'C', saatlik_medyan_gecikme_ms:[null]}
    ]);
    process.stdout.write(JSON.stringify({
      peak: result.peak.ad, hour: result.peak.peak.hour,
      quiet: result.quiet.ad, warning: result.warning.ad,
      median: result.ranking[0].median,
      empty: summarize([]).ranking.length
    }));
    """
    result = subprocess.run([node, "-e", script], cwd=ROOT, capture_output=True,
                            text=True, encoding="utf-8", timeout=10, check=True)
    assert json.loads(result.stdout) == {"peak": "B", "hour": 2, "quiet": "A", "warning": "B", "median": 200, "empty": 0}
