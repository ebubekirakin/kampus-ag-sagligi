from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_admin_issues_screen_is_loaded_and_uses_safe_dom():
    html = (ROOT / "web" / "yonetim" / "index.html").read_text(encoding="utf-8")
    script = (ROOT / "web" / "assets" / "yonetim-sorunlar.js").read_text(encoding="utf-8")
    assert "/assets/yonetim-sorunlar.js" in html
    for label in ("Açık", "İnceleniyor", "Çözüldü"):
        assert label in script
    assert all(term not in script for term in ("innerHTML", "outerHTML", "insertAdjacentHTML"))
