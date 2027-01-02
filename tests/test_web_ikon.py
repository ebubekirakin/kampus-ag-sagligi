"""Ortak ikon ve durum bileşenlerini sınar."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_icon_components_and_dom_usage():
    source = (ROOT / "web/assets/ortak.js").read_text(encoding="utf-8")
    assert "NN.ikon =" in source and "NN.iskelet =" in source
    assert all(word not in source for word in ("innerHTML", "outerHTML", "console.log", "insertAdjacentHTML"))


def test_icons_and_skeleton_with_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node yok; ikon çıktısı doğrulanamadı")
    script = """
    class Node {
      constructor(tag) { this.tag = tag; this.attrs = {}; this.children = []; }
      setAttribute(key, value) { this.attrs[key] = value; }
      appendChild(child) { this.children.push(child); }
    }
    global.document = {createElement: tag => new Node(tag), createElementNS: (_ns, tag) => new Node(tag)};
    require('./web/assets/ortak.js');
    const icon = NN.ikon('wifi', 18), skeleton = NN.iskelet('grafik', 'Yükleniyor');
    process.stdout.write(JSON.stringify({
      icon: icon.tag, hidden: icon.attrs['aria-hidden'], width: icon.attrs.width,
      paths: icon.children.length, skeleton: skeleton.attrs.role
    }));
    """
    result = subprocess.run([node, "-e", script], cwd=ROOT, capture_output=True,
                            text=True, encoding="utf-8", timeout=10, check=True)
    data = json.loads(result.stdout)
    assert data["icon"] == "svg" and data["hidden"] == "true"
    assert data["width"] == "18" and data["paths"] > 0 and data["skeleton"] == "status"
