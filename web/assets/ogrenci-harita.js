(function (global) {
  "use strict";
  var NN = global.NN;
  NN.harita = { render: function (root, signal) {
    while (root.firstChild) root.removeChild(root.firstChild);
    var content = NN.el("div", { className: "yigin" });
    root.appendChild(content);
    root = content;
    var selectedSlug = null;
    root.appendChild(NN.yukleniyor("Kampüs planı yükleniyor…"));
    function paint(data) {
      while (root.firstChild) root.removeChild(root.firstChild);
      if (!data || !data.binalar || !data.binalar.length) { root.appendChild(NN.bos("Kampüs planında gösterilecek veri yok.")); return; }
      var selected = NN.el("section", { className: "kampus-secili", "aria-live": "polite" },
        NN.el("p", { className: "kampus-bilgi-notu", textContent: "Bir bölgeye dokun" }));
      function choose(zone) {
        selectedSlug = zone.slug;
        while (selected.firstChild) selected.removeChild(selected.firstChild);
        selected.appendChild(NN.el("h2", { textContent: zone.ad }));
        selected.appendChild(NN.el("p", { textContent: zone.skor == null ? "Veri yok" : "Skor: " + Number(zone.skor).toFixed(1) }));
        selected.appendChild(NN.el("span", { className: "rozet " + zone.durum, textContent: NN.durum(zone.skor, zone.durum).etiket }));
        selected.appendChild(NN.el("a", { className: "dugme-ikincil", href: "#/bolge/" + encodeURIComponent(zone.slug), textContent: "Detay" }));
        selected.appendChild(NN.el("a", { className: "dugme", href: "#/olc", textContent: "Bağlantımı ölç" }));
      }
      root.appendChild(NN.grafik.kampusPlani(data.binalar, choose));
      root.appendChild(selected);
      data.binalar.forEach(function (building) {
        (building.katlar || []).forEach(function (floor) {
          (floor.bolgeler || []).forEach(function (zone) { if (zone.slug === selectedSlug) choose(zone); });
        });
      });
      var legend = NN.el("div", { className: "kampus-lejant", "aria-label": "Renk açıklaması" });
      [["iyi", "İyi 75+"], ["orta", "Orta 50–75"], ["zayif", "Zayıf 50 altı"], ["veri-yok", "Veri yok"]].forEach(function (item) {
        legend.appendChild(NN.el("span", { className: "kampus-lejant-ogesi" },
          NN.el("span", { className: "kampus-renk-kare " + item[0], "aria-hidden": "true" }),
          NN.el("span", { textContent: item[1] })));
      });
      root.appendChild(legend);
      root.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Şematik plan, ölçeksiz" }));
    }
    function refresh() {
      return NN.api.get("/api/public/campus-map", { signal: signal }).then(function (data) {
        if (!signal || !signal.aborted) paint(data);
      });
    }
    refresh().catch(function (error) {
      if (error && error.name === "AbortError") return;
      while (root.firstChild) root.removeChild(root.firstChild);
      root.appendChild(NN.bos("Kampüs planı yüklenemedi."));
    });
    NN.canliYenile(content, refresh, signal);
  }};
  global.NN = NN;
})(window);
