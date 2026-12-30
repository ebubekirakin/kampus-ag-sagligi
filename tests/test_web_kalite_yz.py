from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_admin_quality_and_llm_pages_are_loaded_and_use_safe_dom():
    html = (ROOT / "web" / "yonetim" / "index.html").read_text(encoding="utf-8")
    for name in ("yonetim-kalite.js", "yonetim-yz.js"):
        source = (ROOT / "web" / "assets" / name).read_text(encoding="utf-8")
        assert f"/assets/{name}" in html
        assert all(term not in source for term in ("innerHTML", "outerHTML", "insertAdjacentHTML"))
