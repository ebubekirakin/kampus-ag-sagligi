"""Web statik varlıkları, WCAG kontrast, erişilebilirlik ve /stil yolu testleri."""

from pathlib import Path
import re
import shutil
import subprocess

from fastapi import HTTPException
import pytest

from backend.config import BASE_DIR, load_config
from backend.main import style_gallery_page

WEB_DIR = BASE_DIR / "web"

FORBIDDEN_JS_RE = re.compile(
    r"\b(?:innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval)\b"
    r"|new\s+Function\b"
    r"|set(?:Timeout|Interval)\s*\(\s*['\"`]"
)
EXTERNAL_URL_RE = re.compile(r"(?:https?://|['\"]//)", re.IGNORECASE)


def _hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))


def _rel_luminance(rgb: tuple[float, float, float]) -> float:
    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (_lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast_ratio(fg: str, bg: str) -> float:
    l1 = _rel_luminance(_hex_to_rgb(fg))
    l2 = _rel_luminance(_hex_to_rgb(bg))
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def test_web_assets_have_no_external_urls_inline_code_or_forbidden_dom():
    for path in WEB_DIR.rglob("*"):
        if not path.is_file() or path.suffix not in (".html", ".js", ".css"):
            continue
        text = path.read_text(encoding="utf-8")
        # SVG createElementNS için standart XML ad alanı ağ isteği değildir
        cleaned = text.replace("http://www.w3.org/2000/svg", "")
        assert not EXTERNAL_URL_RE.search(cleaned), f"Dış adres bulundu: {path}"
        if path.suffix == ".html":
            inline_scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>", text, flags=re.IGNORECASE)
            assert not inline_scripts, f"Satır içi script bulundu: {path}"
            assert "<style" not in text.lower(), f"Satır içi style bulundu: {path}"
            assert "style=" not in text.lower(), f"Satır içi style özniteliği bulundu: {path}"
            assert not re.search(r"\bon\w+\s*=", text, flags=re.IGNORECASE), f"Satır içi olay özniteliği: {path}"
        if path.suffix == ".js":
            assert not FORBIDDEN_JS_RE.search(text), f"Yasaklı DOM/eval işlevi bulundu: {path}"


def test_wcag_contrast_ratios_for_themes_and_statuses():
    text_pairs = [
        ("#0f172a", "#f4f7fb"),
        ("#0f172a", "#ffffff"),
        ("#0f172a", "#f1f5f9"),
        ("#475569", "#ffffff"),
        ("#ffffff", "#0f766e"),
        ("#ffffff", "#115e59"),
        ("#ffffff", "#4338ca"),
        ("#ffffff", "#312e81"),
        ("#ffffff", "#0f172a"),
        ("#ffffff", "#b91c1c"),
        ("#166534", "#dcfce7"),
        ("#92400e", "#fef3c7"),
        ("#991b1b", "#fee2e2"),
        ("#334155", "#e2e8f0"),
    ]
    for fg, bg in text_pairs:
        ratio = _contrast_ratio(fg, bg)
        assert ratio >= 4.5, f"Kontrast yetersiz ({fg} / {bg}): {ratio:.2f}"

    # Bileşen kenarlığı (#94a3b8 beyaz üstünde) >= 2.5, odak halkası (#0f766e / #4338ca) >= 3.0
    assert _contrast_ratio("#0f766e", "#ffffff") >= 3.0
    assert _contrast_ratio("#4338ca", "#ffffff") >= 3.0
    assert _contrast_ratio("#94a3b8", "#ffffff") >= 2.5


def test_app_css_accessibility_and_turkish_labels():
    css = (WEB_DIR / "assets" / "app.css").read_text(encoding="utf-8")
    ortak = (WEB_DIR / "assets" / "ortak.js").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in css
    assert ":focus-visible" in css
    assert "44px" in css
    for label in ("İyi", "Orta", "Zayıf", "Veri yok"):
        assert label in ortak


def test_node_syntax_and_pure_js_helpers():
    node = shutil.which("node")
    if not node:
        pytest.skip("node kurulu değil")
    for js_file in (WEB_DIR / "assets").glob("*.js"):
        proc = subprocess.run([node, "--check", str(js_file)], capture_output=True, text=True)
        assert proc.returncode == 0, f"node --check hatası ({js_file.name}): {proc.stderr}"

    script = (
        "const fs = require('fs');\n"
        "eval(fs.readFileSync('web/assets/ortak.js', 'utf8'));\n"
        "if (NN.bicim.ms(12.34) !== '12.3 ms') throw new Error('ms');\n"
        "if (NN.bicim.saatAraligi(16, 19) !== '16:00-19:00') throw new Error('saat');\n"
        "if (NN.bicim.tarih('2026-12-01T14:25:00Z') !== '2026-12-01 saat 14:00') throw new Error('tarih');\n"
        "if (NN.durum(null).etiket !== 'Veri yok') throw new Error('durum null');\n"
        "if (NN.durum(90, 'iyi').etiket !== 'İyi') throw new Error('durum iyi');\n"
    )
    proc = subprocess.run([node, "-e", script], cwd=BASE_DIR, capture_output=True, text=True)
    assert proc.returncode == 0, f"NN yardımcı testi başarısız: {proc.stderr}"


def test_stil_route_respects_enable_docs(tmp_path: Path, monkeypatch):
    raw = (BASE_DIR / "config.example.toml").read_text(encoding="utf-8")
    cfg_path = tmp_path / "config.toml"

    cfg_path.write_text(raw, encoding="utf-8")
    monkeypatch.setenv("NETNABIZ_CONFIG", str(cfg_path))
    load_config.cache_clear()
    with pytest.raises(HTTPException) as err:
        style_gallery_page()
    assert err.value.status_code == 404

    cfg_path.write_text(raw.replace("enable_docs = false", "enable_docs = true"), encoding="utf-8")
    load_config.cache_clear()
    resp = style_gallery_page()
    assert Path(resp.path).name == "stil.html"
