from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_student_map_and_zone_scripts_are_loaded_and_use_safe_dom():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    for name in ("ogrenci-harita.js", "ogrenci-bolge.js"):
        source = (ROOT / "web" / "assets" / name).read_text(encoding="utf-8")
        assert f"/assets/{name}" in html
        assert all(term not in source for term in ("innerHTML", "outerHTML", "insertAdjacentHTML"))


def test_campus_map_has_selection_hint_and_labeled_legend():
    source = (ROOT / "web" / "assets" / "ogrenci-harita.js").read_text(encoding="utf-8")
    graph = (ROOT / "web" / "assets" / "grafik.js").read_text(encoding="utf-8")
    for text in ("Bir bölgeye dokun", "İyi 75+", "Orta 50–75", "Zayıf 50 altı", "Veri yok", "Şematik çizim, ölçeksiz", "Bağlantımı ölç"):
        assert text in source
    assert 'bina.ad' in graph and 'kat.ad' in graph
