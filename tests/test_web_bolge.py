from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_student_map_and_zone_scripts_are_loaded_and_use_safe_dom():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    for name in ("ogrenci-harita.js", "ogrenci-bolge.js"):
        source = (ROOT / "web" / "assets" / name).read_text(encoding="utf-8")
        assert f"/assets/{name}" in html
        assert all(term not in source for term in ("innerHTML", "outerHTML", "insertAdjacentHTML"))
