from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_student_discover_screen_is_loaded_without_unsafe_dom_apis():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    script = (ROOT / "web" / "assets" / "ogrenci-kesfet.js").read_text(encoding="utf-8")
    assert '/assets/ogrenci-kesfet.js' in html
    assert "Hafta içi" in script
    assert "Dikkat" in script
    assert "Tümü" in script
    assert "innerHTML" not in script
    assert "outerHTML" not in script
    assert "insertAdjacentHTML" not in script
