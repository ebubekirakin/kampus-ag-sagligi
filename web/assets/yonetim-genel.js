(function (global) {
  "use strict";
  var NN = global.NN;
  var SAAT_ESIKLERI = NN.saatEsikleri;
  function render(parent) {
    var root = NN.el("div", { className: "yigin" }, NN.yukleniyor("Genel bakış yükleniyor…"));
    var status = NN.el("p", { className: "ikincil-not", role: "status" });
    parent.appendChild(root);
    parent.appendChild(status);
    function load() {
      return NN.api.get("/api/admin/overview").then(function (data) {
      if (!root.isConnected) return;
      root.replaceChildren();
      var kpi = data.kpi || {};
      var cards = NN.el("div", { className: "admin-kpi-grid" });
      [["Kampüs skoru", kpi.kampus_skoru, null, "wifi"], ["Açık sorun", kpi.acik_sorun_sayisi, null, "uyari"], ["İstatistiksel sapma", kpi.istatistiksel_sapma_sayisi, "Kural teşhisi değildir", "grafik"], ["Toplam ölçüm", kpi.toplam_olcum, null, "liste"], ["Elle doğrulanan", kpi.elle_dogrulanan_sayisi, null, "kalkan"]].forEach(function (item) {
        var card = NN.el("section", { className: "kart admin-kpi" },
          NN.el("span", { className: "satir-sar ikincil-not" }, NN.ikon(item[3], 18), NN.el("span", { textContent: item[0] })),
          NN.el("strong", { className: "admin-kpi-deger", textContent: item[1] == null ? "—" : item[1] }));
        if (item[2]) card.appendChild(NN.el("span", { className: "ikincil-not", textContent: item[2] }));
        cards.appendChild(card);
      });
      root.appendChild(cards);
      if (NN.canliOnizleme) root.appendChild(NN.canliOnizleme());
      var rows = data.bolge_saat_tablosu || [];
      var hours = Array.from({ length: 24 }, function (_, hour) { return hour; });
      root.appendChild(NN.el("h2", { textContent: "Bölge ve saat yoğunluğu" }));
      var tableWrap = NN.el("div", { className: "isi-tablo-kapsayici" });
      tableWrap.appendChild(NN.grafik.isiTablosu(rows.map(function (row) { return row.ad; }), hours.map(function (hour) { return String(hour).padStart(2, "0") + ":00"; }), rows.map(function (row) { return hours.map(function (hour) { return row.saatlik_medyan_gecikme_ms[hour] == null ? null : row.saatlik_medyan_gecikme_ms[hour]; }); })));
      root.appendChild(tableWrap);
      root.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Rahat: " + SAAT_ESIKLERI.rahat + " ms altı · Orta: " + SAAT_ESIKLERI.rahat + "–" + SAAT_ESIKLERI.yogun + " ms · Yoğun: " + SAAT_ESIKLERI.yogun + " ms üzeri · —: veri yok" }));
      root.appendChild(NN.el("h2", { textContent: "Öncelikli sorunlar" }));
      (data.oncelikli_sorunlar || []).slice(0, 3).forEach(function (issue) { root.appendChild(NN.el("section", { className: "kart" }, NN.el("span", { className: "rozet " + (issue.onem === "yuksek" ? "zayif" : "orta"), textContent: issue.onem }), NN.el("strong", { textContent: issue.tur }), NN.el("p", { textContent: issue.bolge_adi }))); });
      root.appendChild(NN.el("a", { href: "#/sorunlar", textContent: "Tüm sorunlar" }));
      status.textContent = "Son güncelleme: " + new Date().toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" }) + " · Otomatik yenilenir";
      }).catch(function () {
        if (!root.isConnected) return;
        if (!root.querySelector(".admin-kpi-grid")) root.replaceChildren(NN.bos("Genel bakış yüklenemedi."));
        status.textContent = "Güncelleme alınamadı; tekrar denenecek.";
      });
    }
    load();
    NN.canliYenile(root, load);
  }
  NN.yonetimGenel = { render: render, saatEsikleri: SAAT_ESIKLERI };
  global.NN = NN;
})(window);
