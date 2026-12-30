(function (global) {
  "use strict";
  var NN = global.NN;
  function render(root) {
    NN.api.get("/api/admin/data-quality").then(function (data) {
      var s = data.sayilar || {};
      var cards = NN.el("div", { className: "kesfet-grid" });
      [["Toplam", s.toplam], ["Sunucu doğrulaması", s.sunucu_dogrulamasi], ["Elle doğrulama", s.elle_dogrulama], ["Doğrulanmamış", s.dogrulanmamis], ["Simüle", s.simule], ["Gerçek", s.gercek]].forEach(function (x) { cards.appendChild(NN.el("section", { className: "kart", textContent: x[0] + ": " + (x[1] == null ? "—" : x[1]) })); });
      root.appendChild(cards);
      root.appendChild(NN.el("p", { textContent: "İlk ölçüm: " + (data.ilk_olcum || "—") + " · Son ölçüm: " + (data.son_olcum || "—") }));
      if (s.elle_dogrulama > 0) root.appendChild(NN.el("p", { className: "kart rozet orta", textContent: s.elle_dogrulama + " kayıt toplayıcı beyanıyla elle doğrulandı; sunucu doğrulaması değildir" }));
      var table = NN.el("table", { className: "tablo" });
      table.appendChild(NN.el("thead", {}, NN.el("tr", {}, ...["Bölge", "Ölçüm / 30", "Gün / 3", "Saat dilimi / 4", "Eksikler"].map(function (x) { return NN.el("th", { scope: "col", textContent: x }); }))));
      var body = NN.el("tbody");
      (data.bolgeler || []).forEach(function (zone) { var slots = zone.saat_dilimi_kapsami || {}; var hourCount = Object.values(slots).filter(function (n) { return n > 0; }).length; var tr = NN.el("tr"); tr.appendChild(NN.el("th", { scope: "row", textContent: zone.ad })); [[zone.olcum_sayisi, 30], [zone.farkli_gun_sayisi, 3], [hourCount, 4]].forEach(function (pair) { var ok = pair[0] >= pair[1]; tr.appendChild(NN.el("td", {}, NN.el("progress", { max: String(pair[1]), value: String(Math.min(pair[0], pair[1])), "aria-label": pair[0] + " / " + pair[1] }), NN.el("span", { textContent: " " + pair[0] + "/" + pair[1] + " · " + (ok ? "Tamam" : "Eksik") }))); }); tr.appendChild(NN.el("td", { textContent: (zone.eksikler || []).join("; ") || "Yok" })); body.appendChild(tr); });
      table.appendChild(body); root.appendChild(table);
    }).catch(function () { root.appendChild(NN.bos("Veri kalitesi bilgisi yüklenemedi.")); });
  }
  NN.yonetimKalite = { render: render }; global.NN = NN;
})(window);
