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
      var selection = {};
      function choose(zone, fromSection) {
        if (!fromSection && selectedSlug !== zone.slug && selection.active) {
          selection.active.border.setAttribute("stroke-width", "1");
          selection.active.border.setAttribute("stroke", "#64748b");
          selection.active.group.setAttribute("aria-pressed", "false");
          selection.active = null;
        }
        selectedSlug = zone.slug;
        while (selected.firstChild) selected.removeChild(selected.firstChild);
        selected.appendChild(NN.el("h2", { textContent: zone.ad }));
        selected.appendChild(NN.el("p", { textContent: zone.skor == null ? "Veri yok" : "Skor: " + Number(zone.skor).toFixed(1) }));
        selected.appendChild(NN.el("span", { className: "rozet " + zone.durum, textContent: NN.durum(zone.skor, zone.durum).etiket }));
        selected.appendChild(NN.el("a", { className: "dugme-ikincil", href: "#/bolge/" + encodeURIComponent(zone.slug), textContent: "Detay" }));
        selected.appendChild(NN.el("a", { className: "dugme", href: "#/olc", textContent: "Bağlantımı ölç" }));
      }
      var zones = [];
      data.binalar.forEach(function (building) {
        (building.katlar || []).forEach(function (floor) {
          (floor.bolgeler || []).forEach(function (zone) {
            zones.push(Object.assign({}, zone, { bina: zone.bina || building.ad, kat: zone.kat || floor.ad }));
          });
        });
      });
      var matches = NN.binalar.eslestir(zones);
      var groups = {};
      matches.binalar.forEach(function (entry) {
        var template = entry.sablon, groupName = template.grup || template.ad;
        if (!groups[groupName]) {
          var group = NN.el("section", { className: "kart bina-grubu yigin" }, NN.el("h3", { textContent: groupName }));
          var blocks = NN.el("div", { className: "bina-bloklar" });
          group.appendChild(blocks);
          root.appendChild(group);
          groups[groupName] = blocks;
        }
        var block = NN.el("section", { className: "bina-blok yigin" }, NN.el("h4", { textContent: template.ad }));
        var scroll = NN.el("div", { className: "bina-kesit-kapsayici" });
        scroll.appendChild(NN.grafik.binaKesit(entry, { secili: selectedSlug, selection: selection, onSec: function (zone) { choose(zone, true); } }));
        block.appendChild(scroll);
        groups[groupName].appendChild(block);
      });
      var remaining = new Set(matches.eslesmeyen.map(function (zone) { return zone.slug; }));
      var fallback = data.binalar.map(function (building) {
        return Object.assign({}, building, { katlar: (building.katlar || []).map(function (floor) {
          return Object.assign({}, floor, { bolgeler: (floor.bolgeler || []).filter(function (zone) { return remaining.has(zone.slug); }) });
        }).filter(function (floor) { return floor.bolgeler.length; }) });
      }).filter(function (building) { return building.katlar.length; });
      if (fallback.length) root.appendChild(NN.grafik.kampusPlani(fallback, choose));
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
      root.appendChild(NN.el("div", { className: "bina-skala" },
        NN.el("span", { className: "bina-skala-renk", "aria-hidden": "true" }),
        NN.el("span", { textContent: "Zayıf → İyi" }),
        NN.el("span", { className: "bina-skala-tarama", "aria-hidden": "true" }),
        NN.el("span", { textContent: "Ölçüm yok" })));
      root.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Renk geçişi, ölçülen bölgeler arasında görsel yumuşatmadır; yalnızca bölgenin kendisi ölçülmüş veridir. Şematik çizim, ölçeksiz." }));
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
