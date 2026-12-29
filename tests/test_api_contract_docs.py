"""Uygulamadaki yöntem+yol çiftlerini docs/API_SOZLESMESI.md ile karşılaştırır."""

import re

from backend.config import BASE_DIR
from backend.main import app


def _extract_app_endpoints() -> set[tuple[str, str]]:
    endpoints: set[tuple[str, str]] = set()
    for route in app.routes:
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", None) or []
        for method in methods:
            if method != "HEAD":
                endpoints.add((method.upper(), path))
    return endpoints


def _extract_documented_endpoints() -> set[tuple[str, str]]:
    doc_text = (BASE_DIR / "docs" / "API_SOZLESMESI.md").read_text(encoding="utf-8")
    matches = re.findall(r"`(GET|POST|PATCH|PUT|DELETE)\s+(/[^`?\s]*)", doc_text)
    return {(method.upper(), path) for method, path in matches}


def test_app_routes_and_api_contract_match_exactly():
    app_endpoints = _extract_app_endpoints()
    doc_endpoints = _extract_documented_endpoints()

    undocumented = sorted(app_endpoints - doc_endpoints)
    missing_in_app = sorted(doc_endpoints - app_endpoints)

    assert not undocumented, f"Belgesiz uçlar bulundu: {undocumented}"
    assert not missing_in_app, f"Uygulamada olmayan belgelenmiş uçlar: {missing_in_app}"
