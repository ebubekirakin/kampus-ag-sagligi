(function (global) {
  "use strict";
  var NN = global.NN;
  var statuses = ["acik", "inceleniyor", "cozuldu"];
  var labels = { acik: "Açık", inceleniyor: "İnceleniyor", cozuldu: "Çözüldü" };
  var severityLabels = { yuksek: "Yüksek", orta: "Orta", dusuk: "Düşük" };
  var severityClasses = { yuksek: "zayif", orta: "orta", dusuk: "veri-yok" };
  function render(root, csrf, logout) {
    var filter = "acik";
    var issues = [];
    var selected = null;
    var list = NN.el("div", { className: "sorun-layout" });
    var table = NN.el("div", { className: "yigin" });
    var panel = NN.el("aside", { className: "kart yigin", "aria-live": "polite" });
    root.appendChild(NN.el("div", { className: "satir-sar" }, ["acik", "inceleniyor", "cozuldu", "tumu"].map(function (key) { return NN.el("button", { className: "chip", type: "button", textContent: labels[key] || "Tümü", onClick: function () { filter = key; load(); } }); })));
    root.appendChild(list); list.appendChild(table); list.appendChild(panel);
    function draw() {
      while (table.firstChild) table.removeChild(table.firstChild);
      var shown = filter === "tumu" ? issues : issues.filter(function (item) { return item.durum === filter; });
      shown.sort(function (a, b) { return ({ yuksek: 0, orta: 1, dusuk: 2 }[a.onem] || 3) - ({ yuksek: 0, orta: 1, dusuk: 2 }[b.onem] || 3); });
      var counts = { acik: 0, inceleniyor: 0, cozuldu: 0 };
      issues.forEach(function (item) { counts[item.durum] = (counts[item.durum] || 0) + 1; });
      Array.from(root.querySelectorAll(".chip")).forEach(function (button, index) { var key = ["acik", "inceleniyor", "cozuldu", "tumu"][index]; button.textContent = (labels[key] || "Tümü") + " (" + (key === "tumu" ? issues.length : counts[key]) + ")"; button.setAttribute("aria-pressed", String(filter === key)); });
      var grid = NN.el("div", { className: "admin-issue-table" });
      shown.forEach(function (item) { var row = NN.el("button", { type: "button", className: "kart issue-row", textContent: "" }); row.appendChild(NN.el("span", { className: "rozet " + (severityClasses[item.onem] || "veri-yok"), textContent: severityLabels[item.onem] || "Bilinmeyen önem" })); row.appendChild(NN.el("strong", { textContent: item.tur })); row.appendChild(NN.el("span", { textContent: item.bolge_adi })); row.appendChild(NN.el("span", { textContent: item.ap_takma_adi || "—" })); row.appendChild(NN.el("span", { textContent: item.zaman_penceresi || "—" })); row.appendChild(NN.el("span", { textContent: labels[item.durum] || item.durum })); row.addEventListener("click", function () { selected = item; edit(); }); grid.appendChild(row); });
      table.appendChild(grid);
      if (!shown.length) table.appendChild(NN.bos("Bu durumda sorun yok."));
    }
    function edit() {
      while (panel.firstChild) panel.removeChild(panel.firstChild);
      if (!selected) return;
      panel.appendChild(NN.el("h2", { textContent: selected.tur }));
      panel.appendChild(NN.el("p", { textContent: selected.kanit || "Kanıt yok." }));
      var state = selected.durum;
      var buttons = NN.el("div", { className: "satir-sar" });
      statuses.forEach(function (value) { buttons.appendChild(NN.el("button", { type: "button", className: "chip", textContent: labels[value], "aria-pressed": String(state === value), onClick: function () { state = value; } })); });
      panel.appendChild(buttons);
      var note = NN.el("textarea", { maxlength: "300", "aria-label": "Sorun notu", textContent: selected.not || "" });
      var count = NN.el("span", { textContent: String(note.value.length) + "/300" });
      note.addEventListener("input", function () { count.textContent = note.value.length + "/300"; });
      panel.appendChild(note); panel.appendChild(count);
      var message = NN.el("p", { role: "status" });
      panel.appendChild(NN.el("button", { type: "button", className: "dugme", textContent: "Kaydet", onClick: async function () {
        try { var response = await fetch("/api/admin/issues/" + encodeURIComponent(selected.issue_id), { method: "PATCH", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf() }, body: JSON.stringify({ status: state, note: note.value }) }); if (response.status === 401) { logout("Oturum süresi doldu."); return; } if (!response.ok) { message.textContent = ({403:"İşlem doğrulanamadı.",422:"Durum veya not geçersiz.",429:"Çok fazla istek, biraz bekle."})[response.status] || "Kaydedilemedi."; return; } selected.durum = state; selected.not = note.value; message.textContent = "Kaydedildi"; draw(); edit(); }
        catch (_error) { message.textContent = "Sunucuya ulaşılamadı."; }
      } })); panel.appendChild(message);
    }
    async function load() { try { var suffix = filter === "tumu" ? "" : "?status=" + filter; var data = await NN.api.get("/api/admin/issues" + suffix); issues = data.sorunlar || []; draw(); var aps = await NN.api.get("/api/admin/aps"); table.appendChild(NN.el("h2", { textContent: "Erişim noktası paket kaybı" })); if (!aps.erisim_noktalari || !aps.erisim_noktalari.length) table.appendChild(NN.bos("Paket kaybı verisi yok.")); else table.appendChild(NN.grafik.cubuk(aps.erisim_noktalari.map(function (ap) { return { etiket: ap.ap_takma_adi + " · " + ap.bolge_adi, deger: ap.medyan_kayip_pct, birim: "% (eşik " + ap.esik_kayip_pct + "%)", durum: ap.medyan_kayip_pct >= ap.esik_kayip_pct ? "zayif" : "iyi" }; }), { baslik: "AP medyan paket kaybı" })); }
      catch (error) { if (error.status === 401) logout("Oturum süresi doldu."); else table.appendChild(NN.bos("Sorunlar yüklenemedi.")); }
    }
    load();
  }
  NN.yonetimSorunlar = { render: render };
  global.NN = NN;
})(window);
