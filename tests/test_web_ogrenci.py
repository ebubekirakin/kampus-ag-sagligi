"""Öğrenci web iskeleti (F2b) yapı, gizlilik metni ve rota testleri."""

import re
import shutil
import subprocess

import pytest

from backend.config import BASE_DIR
from backend.main import student_page


def test_student_index_html_structure_and_landmarks():
    html_text = (BASE_DIR / "web" / "index.html").read_text(encoding="utf-8")
    assert '<html lang="tr">' in html_text
    assert 'name="viewport"' in html_text
    assert 'class="skip-link"' in html_text
    assert "<header" in html_text
    assert '<main id="icerik" tabindex="-1"' in html_text
    assert '<nav class="alt-nav" aria-label="Ana menü">' in html_text
    assert len(re.findall(r"<h1\b", html_text)) == 1
    assert 'href="#/kesfet"' in html_text
    assert 'href="#/harita"' in html_text
    assert 'href="#/gizlilik"' in html_text


def test_student_privacy_text_and_placeholder():
    js_text = (BASE_DIR / "web" / "assets" / "ogrenci.js").read_text(encoding="utf-8")
    for phrase in ("Adın", "telefon numaran", "konumun", "ham IP", "Bu sayfa bir bitirme projesi prototipidir."):
        assert phrase in js_text
    assert "[Bilgi İşlem iletişim bilgisi]" not in js_text


def test_student_routes_and_assets_exist():
    resp = student_page()
    assert resp.path.name == "index.html"
    assert (BASE_DIR / "web" / "assets" / "ogrenci.js").is_file()
    assert (BASE_DIR / "web" / "assets" / "app.css").is_file()

    node = shutil.which("node")
    if node:
        proc = subprocess.run([node, "--check", str(BASE_DIR / "web" / "assets" / "ogrenci.js")], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr


def test_student_pages_resolve_loading_and_data_badge_state():
    assets = BASE_DIR / "web" / "assets"
    source = (assets / "ogrenci.js").read_text(encoding="utf-8")
    assert '"/api/public/summary"' in source
    assert '"loading"' in source and '"error"' in source
    assert "Veri türü alınamadı" in source
    assert "NN.kesfet.render(govde, signal, summaryPromise)" in source
    for name, marker in (("ogrenci-kesfet.js", "clear(container);"),
                         ("ogrenci-harita.js", "Kampüs planı yükleniyor"),
                         ("ogrenci-bolge.js", "Bölge bilgisi yükleniyor")):
        text = (assets / name).read_text(encoding="utf-8")
        assert marker in text
        assert "AbortError" in text or name == "ogrenci-kesfet.js"


def test_kesfet_status_label_comes_from_api_and_no_data_label_is_conditional():
    source = (BASE_DIR / "web" / "assets" / "ogrenci-kesfet.js").read_text(encoding="utf-8")
    assert 'var campusStatus = summary.kampus_durum || "veri-yok";' in source
    assert 'campusStatus === "veri-yok" ? "Veri yok" : summary.kampus_etiket' in source
    assert 'className: "rozet " + campusStatus' in source
    assert 'textContent: spot.etiket' not in source  # rozet(spot) API durum/etiket alanlarını kullanır.
    assert 'zone.etiket || "Veri yetersiz"' in source


def test_programmatic_main_focus_is_hidden_and_keyboard_focus_remains():
    css = (BASE_DIR / "web" / "assets" / "app.css").read_text(encoding="utf-8")
    assert re.search(r"main:focus\s*\{\s*outline:\s*none;\s*\}", css)
    assert re.search(r":focus-visible\s*\{\s*outline:\s*3px solid", css)
