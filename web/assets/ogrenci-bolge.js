(function (global) {
  "use strict";
  var NN = global.NN;
  NN.bolge = { render: function (root, slug, signal) {
    while (root.firstChild) root.removeChild(root.firstChild);
    var content = NN.el("div", { className: "yigin" });
    root.appendChild(content);
    root = content;
    var kind = "hafta_ici";
    root.appendChild(NN.yukleniyor("Bölge bilgisi yükleniyor…"));
    function paint(data) {
      while (root.firstChild) root.removeChild(root.firstChild);
      if (data.durum === "veri-yok") { root.appendChild(NN.bos("Veri yetersiz")); return; }
      root.appendChild(NN.el("h2", { textContent: data.ad }));
      root.appendChild(NN.grafik.halka(data.skor, data.durum));
      root.appendChild(NN.el("span", { className: "rozet " + data.durum, textContent: data.etiket }));
      root.appendChild(NN.el("p", { textContent: "En sakin saat: " + (data.en_sakin_saat_araligi || "Yeterli veri yok") }));
      root.appendChild(NN.el("p", { textContent: "En yoğun saat: " + (data.en_yogun_saat_araligi || "Yeterli veri yok") }));
      var group = NN.el("div", { className: "satir-sar", role: "group", "aria-label": "Gün türü" });
      var chart = NN.el("div", { className: "kart yigin" });
      function draw() {
        while (chart.firstChild) chart.removeChild(chart.firstChild);
        var values = data.saatlik_medyan_gecikme_ms[kind] || [];
        var now = new Date(), currentKind = now.getDay() === 0 || now.getDay() === 6 ? "hafta_sonu" : "hafta_ici";
        Array.from(group.children).forEach(function (button) { button.setAttribute("aria-pressed", String(button.getAttribute("data-kind") === kind)); });
        chart.appendChild(NN.grafik.saatSeridi(values, { simdi: kind === currentKind ? now.getHours() : null }));
      }
      [["hafta_ici", "Hafta içi"], ["hafta_sonu", "Hafta sonu"]].forEach(function (item) { group.appendChild(NN.el("button", { type: "button", className: "chip", textContent: item[1], "data-kind": item[0], "aria-pressed": String(kind === item[0]), onClick: function () { kind = item[0]; draw(); } })); });
      root.appendChild(group); root.appendChild(chart); draw();
      [["Gecikme", data.medyan_gecikme_ms, " ms"], ["İndirme", data.medyan_indirme_mbps, " Mbps"], ["Sinyal", data.medyan_sinyal_dbm, " dBm"]].forEach(function (item) { root.appendChild(NN.el("section", { className: "kart", textContent: item[0] + ": " + (item[1] == null ? "—" : item[1] + item[2]) })); });
      root.appendChild(NN.el("a", { href: "#/kesfet", textContent: "Geri" }));
    }
    function refresh() {
      return NN.api.get("/api/public/zones/" + encodeURIComponent(slug), { signal: signal }).then(function (data) {
        if (!signal || !signal.aborted) paint(data);
      });
    }
    refresh().catch(function (error) {
      if (error && error.name === "AbortError") return;
      while (root.firstChild) root.removeChild(root.firstChild);
      root.appendChild(NN.bos(error && error.status === 404 ? "Bölge bulunamadı" : "Bölge yüklenemedi."));
    });
    NN.canliYenile(content, refresh, signal);
  }};
  global.NN = NN;
})(window);
