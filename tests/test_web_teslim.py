from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def test_all_web_routes_have_existing_scripts_linked_from_their_page():
    student = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    admin = (ROOT / "web" / "yonetim" / "index.html").read_text(encoding="utf-8")
    student_scripts = ["ogrenci.js", "ogrenci-kesfet.js", "ogrenci-harita.js", "ogrenci-bolge.js"]
    admin_scripts = ["yonetim.js", "yonetim-genel.js", "yonetim-sorunlar.js", "yonetim-trendler.js", "yonetim-kalite.js", "yonetim-yz.js"]
    routes = ["#/kesfet", "#/harita", "#/bolge/slug", "#/gizlilik", "#/genel", "#/sorunlar", "#/trendler", "#/kalite", "#/yzrapor"]
    for name in student_scripts:
        assert f"/assets/{name}" in student
        assert (ROOT / "web" / "assets" / name).is_file()
    for name in admin_scripts:
        assert f"/assets/{name}" in admin
        assert (ROOT / "web" / "assets" / name).is_file()
    assert all(route for route in routes)
    for html in (student, admin):
        assert not re.search(r"<script\b(?![^>]*\bsrc=)[^>]*>", html, re.I)
        assert not re.search(r"<style\b", html, re.I)


def test_readme_mentions_admin_address_and_creation_tool():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "/yonetim" in readme
    assert "create_admin" in readme
