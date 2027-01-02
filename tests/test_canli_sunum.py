from datetime import datetime

from tools.canli_olcum import make_preview
from backend.main import read_live_preview
import json
import shutil
import subprocess
from pathlib import Path
import pytest
from starlette.requests import Request
from backend import main
from tools import canli_olcum


def test_sunum_sayisal_degerleri_ve_eksikleri_gosterir():
    report = make_preview(
        {"rtt_ms": 24.5, "loss_pct": 0, "down_mbps": None, "up_mbps": float("nan")},
        datetime(2026, 1, 2, 12, 30),
    )
    assert report["rtt_ms"] == 24.5
    assert report["loss_pct"] == 0
    assert report["down_mbps"] is None
    assert report["up_mbps"] is None
    assert set(report) == {"timestamp", "rtt_ms", "loss_pct", "down_mbps", "up_mbps"}


def test_onizleme_dosya_yok_ve_sayisal_sonuc(tmp_path):
    path = tmp_path / "preview.json"
    assert read_live_preview(path) == {"var": False}
    preview = make_preview({"rtt_ms": 23, "loss_pct": 0}, datetime(2026, 1, 2))
    path.write_text(json.dumps(preview), encoding="utf-8")
    result = read_live_preview(path)
    assert result["var"] is True
    assert result["rtt_ms"] == 23
    assert result["down_mbps"] is None
    path.write_text("{", encoding="utf-8")
    assert read_live_preview(path) == {"var": False}


def test_canli_dugme_mevcut_olcumu_cagirir(monkeypatch):
    monkeypatch.setattr(main, "load_config", lambda: {"web_measure_enabled": True, "live_measure_enabled": True})
    monkeypatch.setattr(canli_olcum, "run_preview", lambda: {"timestamp": "2026-01-02T12:00:00", "rtt_ms": 23})
    request = Request({"type": "http", "method": "POST", "path": "/api/public/measure/live-preview",
                       "headers": [], "client": ("127.0.0.1", 1234), "scheme": "http"})
    result = main.start_live_preview(request)
    assert result["var"] is True
    assert result["rtt_ms"] == 23


def test_canli_dugme_tarayici_akisi():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node yok, düğme akışı doğrulanamadı.")
    script = r"""
const fs = require("fs"), vm = require("vm"), assert = require("assert");
class Element {
  constructor(tag, attrs, ...children) {
    this.tag = tag; this.attrs = attrs || {}; this.children = children; this.events = {};
  }
  appendChild(child) { this.children.push(child); }
  removeChild(child) { this.children.splice(this.children.indexOf(child), 1); }
  get firstChild() { return this.children[0]; }
  addEventListener(name, handler) { this.events[name] = handler; }
}
let posts = 0;
const NN = {
  el: (...args) => new Element(...args), saatBandi: () => "rahat",
  yukleniyor: () => new Element("loading"), bos: () => new Element("empty"),
  api: {
    get: async () => ({var: false, baslatilabilir: true}),
    post: async () => { posts++; return {var: true}; }
  }
};
const context = {window: {NN}, Date};
vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), context);
const panel = NN.canliOnizleme();
const start = panel.children.find(x => x.tag === "button");
const consent = panel.children.find(x => x.tag === "label").children[0];
setImmediate(() => {
  start.events.click(); assert.strictEqual(posts, 0);
  consent.checked = true; consent.events.change();
  assert.strictEqual(start.disabled, false);
  start.events.click(); assert.strictEqual(posts, 1);
});
"""
    path = Path(__file__).resolve().parents[1] / "web" / "assets" / "canli-onizleme.js"
    subprocess.run([node, "-e", script, str(path)], check=True, timeout=10)
