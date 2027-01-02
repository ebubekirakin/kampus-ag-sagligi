from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_admin_trends_script_is_loaded_and_uses_safe_dom():
    html = (ROOT / "web" / "yonetim" / "index.html").read_text(encoding="utf-8")
    source = (ROOT / "web" / "assets" / "yonetim-trendler.js").read_text(encoding="utf-8")
    assert "/assets/yonetim-trendler.js" in html
    assert all(term not in source for term in ("innerHTML", "outerHTML", "insertAdjacentHTML"))


def test_trend_charts_have_units_axes_and_insufficient_data_message():
    source = (ROOT / "web" / "assets" / "yonetim-trendler.js").read_text(encoding="utf-8")
    graph = (ROOT / "web" / "assets" / "grafik.js").read_text(encoding="utf-8")
    assert "Yeterli veri yok: son 3 günde yalnızca " in source
    assert "saatlik: true" in source and "birim: unit" in source
    assert "Yoğun eşik:" in graph and "[0, 6, 12, 18, 23]" in graph
    assert 'svgEl("polygon"' in graph and 'svgEl("circle"' in graph
