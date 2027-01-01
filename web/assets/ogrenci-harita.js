(function (global) {
  "use strict";
  var NN = global.NN;
  NN.harita = { render: function (root, signal) {
    while (root.firstChild) root.removeChild(root.firstChild);
    root.appendChild(NN.yukleniyor("Kampüs planı yükleniyor…"));
    NN.api.get("/api/public/campus-map", { signal: signal }).then(function (data) {
      while (root.firstChild) root.removeChild(root.firstChild);
      if (!data || !data.binalar || !data.binalar.length) { root.appendChild(NN.bos("Kampüs planında gösterilecek veri yok.")); return; }
      var selected = NN.el("section", { className: "kart yigin", "aria-live": "polite" });
      function choose(zone) {
        while (selected.firstChild) selected.removeChild(selected.firstChild);
        selected.appendChild(NN.el("h2", { textContent: zone.ad }));
        selected.appendChild(NN.el("p", { textContent: zone.skor == null ? "Veri yetersiz" : "Skor: " + Number(zone.skor).toFixed(1) }));
        selected.appendChild(NN.el("span", { className: "rozet " + zone.durum, textContent: NN.durum(zone.skor, zone.durum).etiket }));
        selected.appendChild(NN.el("a", { className: "dugme-ikincil", href: "#/bolge/" + encodeURIComponent(zone.slug), textContent: "Detay" }));
      }
      root.appendChild(NN.grafik.kampusPlani(data.binalar, choose));
      root.appendChild(selected);
      root.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Renk açıklaması: İyi · Orta · Zayıf · Veri yetersiz" }));
      root.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Şematik plan, ölçeksiz" }));
    }).catch(function (error) {
      if (error && error.name === "AbortError") return;
      while (root.firstChild) root.removeChild(root.firstChild);
      root.appendChild(NN.bos("Kampüs planı yüklenemedi."));
    });
  }};
  global.NN = NN;
})(window);
