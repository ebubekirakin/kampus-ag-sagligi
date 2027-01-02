import json
import re
import shutil
import subprocess

import pytest

from backend.config import BASE_DIR


def test_measurement_screen_is_wired_and_uses_safe_dom():
    index = (BASE_DIR / "web" / "index.html").read_text(encoding="utf-8")
    student = (BASE_DIR / "web" / "assets" / "ogrenci.js").read_text(encoding="utf-8")
    discover = (BASE_DIR / "web" / "assets" / "ogrenci-kesfet.js").read_text(encoding="utf-8")
    measure = (BASE_DIR / "web" / "assets" / "ogrenci-olc.js").read_text(encoding="utf-8") if (BASE_DIR / "web" / "assets" / "ogrenci-olc.js").exists() else ""

    assert 'src="/assets/ogrenci-olc.js"' in index
    assert 'href="#/olc"' in index
    assert 'href: "#/olc"' in discover
    assert 'rota.ad === "olc"' in student
    assert "Ölçümün anonim olarak kaydedilmesini kabul ediyorum" in measure
    assert "Sinyal gücü ve modem bilgisi tarayıcıdan alınamaz." in measure
    for source in (index, student, discover, measure):
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function", source)
        assert not re.search(r"https?://", source)
    assert "NN.el(" in measure and "textContent" in measure


def test_measurement_calculations_in_node_when_available():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js yok; NN.olc.hesapla doğrulanamadı.")
    script_path = BASE_DIR / "web" / "assets" / "ogrenci-olc.js"
    harness = (
        "global.NN = {}; require(process.argv[1]); "
        "process.stdout.write(JSON.stringify(NN.olc.hesapla([10,20,30],2,8,524288,1000,262144,1000)));"
    )
    result = subprocess.run([node, "-e", harness, str(script_path)], capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout)
    assert values["rtt_ms"] == 20
    assert values["loss_pct"] == 25
    assert values["down_mbps"] == pytest.approx(4.194304)
    assert values["up_mbps"] == pytest.approx(2.097152)


def test_local_hostname_labels_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js yok; yerel adres etiketleri doğrulanamadı.")
    script_path = BASE_DIR / "web" / "assets" / "ogrenci-olc.js"
    harness = (
        'global.NN = {}; require(process.argv[1]); '
        'process.stdout.write(JSON.stringify(["127.0.0.1","localhost","::1","[::1]","0.0.0.0",'
        '"192.168.1.2","10.0.0.2","example.test"].map(NN.olc.yerelMi)));'
    )
    result = subprocess.run([node, "-e", harness, str(script_path)], capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [True, True, True, True, True, False, False, False]


def test_measurement_labels_explain_server_scope():
    source = (BASE_DIR / "web" / "assets" / "ogrenci-olc.js").read_text(encoding="utf-8")
    assert "Yerel test sonucu (gerçek ağ ölçümü değildir)" in source
    assert "Bu ölçüm yalnızca bu sunucuyla aranızdaki bağlantıyı ölçer; internet hızı değildir." in source
    assert "Gecikme (sunucuya)" in source


def test_fake_fetch_measurement_flow_and_result_rendering():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js yok; sahte fetch akışı doğrulanamadı.")
    script_path = BASE_DIR / "web" / "assets" / "ogrenci-olc.js"
    harness = r'''
class Element {
  constructor(tag) { this.tagName = tag; this.children = []; this.attrs = {}; this.listeners = {}; this.className = ""; this.textContent = ""; }
  appendChild(child) { if (!(child instanceof Element)) throw new TypeError("appendChild child is not a Node"); this.children.push(child); return child; }
  removeChild(child) { this.children.splice(this.children.indexOf(child), 1); return child; }
  get firstChild() { return this.children[0] || null; }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  addEventListener(name, fn) { this.listeners[name] = fn; }
  get textContent() { return this._text || "" + this.children.map(x => x.textContent || "").join(""); }
  set textContent(value) { this._text = String(value); this.children = []; }
}
global.document = { createElement: tag => new Element(tag), createTextNode: value => { const n = new Element("#text"); n.textContent = value; return n; } };
global.NN = {
  el(tag, attrs, ...children) { const n = new Element(tag); for (const [k, v] of Object.entries(attrs || {})) { if (k === "textContent") n.textContent = v; else if (k === "className") n.className = v; else if (k === "onClick") n.addEventListener("click", v); else n.setAttribute(k, v); } for (const c of children) if (c != null) n.appendChild(c); return n; },
  bos: text => global.NN.el("div", { textContent: text }),
  yukleniyor: text => global.NN.el("div", { textContent: text }),
  hata: text => global.NN.el("div", { textContent: text }),
};
require(process.argv[1]);
class Reply {
  constructor(status, value, binary) { this.status = status; this.ok = status >= 200 && status < 300; this.value = value; this.binary = binary; }
  async json() { return this.value; }
  async arrayBuffer() { return this.binary || new ArrayBuffer(0); }
}
let mode = "ok", pingCount = 0;
global.fetch = async (url, options) => {
  if (url === "/api/public/zones") return new Reply(200, [{slug:"zone-1", ad:"Test bölgesi", medyan_gecikme_ms:30, medyan_indirme_mbps:40}]);
  if (url.endsWith("/ping")) { pingCount++; if (mode === "one-ping-fails" && pingCount === 1) throw new TypeError("network failure"); return new Reply(200, {ok:true}); }
  if (url.includes("/down?")) return mode === "down-500" ? new Reply(500, {}) : new Reply(200, null, new ArrayBuffer(512 * 1024));
  if (url.endsWith("/up")) return new Reply(200, {bytes: options.body.byteLength});
  return new Reply(200, {kaydedildi:false,dogrulandi:false});
};
(async () => {
  const good = await NN.olc.runMeasurements(new AbortController().signal);
  if (!(typeof good.rtt_ms === "number" && typeof good.down_mbps === "number" && typeof good.up_mbps === "number" && good.loss_pct === 0)) throw Error("successful result invalid");
  mode = "one-ping-fails"; pingCount = 0;
  const partialPing = await NN.olc.runMeasurements(new AbortController().signal);
  if (partialPing.loss_pct !== 12.5 || partialPing.down_mbps == null) throw Error("ping failure stopped measurement");
  mode = "down-500";
  try { await NN.olc.runMeasurements(new AbortController().signal); throw Error("500 was accepted"); }
  catch (error) { if (error.status !== 500 || NN.olc.errorMessage(error) !== "Sunucuda geçici bir hata oluştu.") throw error; }
  const root = new Element("root");
  NN.olc.renderResult(root, good, {medyan_gecikme_ms:30}, "Ölçümün kaydedilmedi.", () => {});
  if (!root.textContent.includes("Ölçüm sonucu") || !root.textContent.includes("Bölge ortalaması 30.0 ms")) throw Error("result view failed");
  process.stdout.write("ok");
})().catch(error => { process.stderr.write(error.stack || error.message); process.exitCode = 1; });
'''
    result = subprocess.run([node, "-e", harness, str(script_path)], capture_output=True, text=True, timeout=8)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "ok"


def test_fake_fetch_timeout_and_cancel_messages_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js yok; zaman aşımı ve iptal doğrulanamadı.")
    script_path = BASE_DIR / "web" / "assets" / "ogrenci-olc.js"
    harness = r'''
global.NN = {};
require(process.argv[1]);
const originalSetTimeout = global.setTimeout, originalClearTimeout = global.clearTimeout;
global.setTimeout = fn => { queueMicrotask(fn); return 1; };
global.clearTimeout = () => {};
global.fetch = (_url, options) => new Promise((_resolve, reject) => options.signal.addEventListener("abort", () => reject(Object.assign(new Error("aborted"), {name:"AbortError"}))));
(async () => {
  const mapped = [[404,"Ölçüm servisi bulunamadı."],[403,"Bu ağda ölçüm isteği kabul edilmedi."],[422,"Ölçüm isteği geçersiz."],[429,"Çok sık ölçüm, biraz bekle"],[503,"Sunucuda geçici bir hata oluştu."]];
  for (const [status, message] of mapped) if (NN.olc.errorMessage({status}) !== message) throw Error("status mapping " + status);
  try { await NN.olc.runMeasurements(new AbortController().signal); throw Error("timeout missing"); }
  catch (error) { if (NN.olc.errorMessage(error) !== "Ölçüm zaman aşımına uğradı.") throw error; }
  global.setTimeout = originalSetTimeout; global.clearTimeout = originalClearTimeout;
  const controller = new AbortController();
  const pending = NN.olc.runMeasurements(controller.signal);
  queueMicrotask(() => controller.abort());
  try { await pending; throw Error("cancel missing"); }
  catch (error) { if (NN.olc.errorMessage(error) !== "Ölçüm iptal edildi.") throw error; }
  process.stdout.write("ok");
})().catch(error => { process.stderr.write(error.stack || error.message); process.exitCode = 1; });
'''
    result = subprocess.run([node, "-e", harness, str(script_path)], capture_output=True, text=True, timeout=8)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "ok"
