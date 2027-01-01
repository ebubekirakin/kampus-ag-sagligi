import re

from backend.config import BASE_DIR


def test_student_and_admin_have_navigation_links_without_unsafe_dom_or_external_urls():
    student = (BASE_DIR / "web" / "index.html").read_text(encoding="utf-8")
    admin = (BASE_DIR / "web" / "assets" / "yonetim.js").read_text(encoding="utf-8")
    css = (BASE_DIR / "web" / "assets" / "app.css").read_text(encoding="utf-8")

    assert 'href="/yonetim"' in student
    assert 'class="dugme-ikincil" href="/yonetim"' in student
    assert ".dugme-ikincil," in css and "min-height: 44px" in css
    assert 'href: "/"' in admin
    assert 'textContent: "← Öğrenci ekranına git"' in admin
    assert 'textContent: "Öğrenci ekranı"' in admin
    assert 'textContent: "Yönetici girişi"' in admin
    assert "Bu alan yalnızca yetkili yöneticiler içindir. Öğrenciler için giriş gerekmez." in admin
    for source in (student, admin):
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|https?://", source, re.I)
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>|<style\b", source, re.I)
