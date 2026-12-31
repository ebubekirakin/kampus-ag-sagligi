from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_admin_trends_script_is_loaded_and_uses_safe_dom():
    html = (ROOT / "web" / "yonetim" / "index.html").read_text(encoding="utf-8")
    source = (ROOT / "web" / "assets" / "yonetim-trendler.js").read_text(encoding="utf-8")
    assert "/assets/yonetim-trendler.js" in html
    assert all(term not in source for term in ("innerHTML", "outerHTML", "insertAdjacentHTML"))
