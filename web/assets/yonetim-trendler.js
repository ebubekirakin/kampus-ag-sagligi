(function (global) {
  "use strict";
  var NN = global.NN;
  var metric = "latency";
  var days = 14;
  var zone = "";
  function render(root) {
    var controls = NN.el("div", { className: "satir-sar" });
    var selector = NN.el("select", { "aria-label": "Bölge" });
    var metricSelect = NN.el("select", { "aria-label": "Gösterge" });
    [["latency", "Gecikme"], ["loss", "Paket kaybı"], ["download", "İndirme hızı"]].forEach(function (x) { metricSelect.appendChild(NN.el("option", { value: x[0], textContent: x[1] })); });
    var daysSelect = NN.el("select", { "aria-label": "Gün sayısı" });
    [7, 14, 30].forEach(function (n) { daysSelect.appendChild(NN.el("option", { value: String(n), textContent: String(n) + " gün" })); });
    controls.appendChild(selector); controls.appendChild(metricSelect); controls.appendChild(daysSelect); root.appendChild(controls);
    var charts = NN.el("div", { className: "yigin" }); root.appendChild(charts);
    function draw() {
      while (charts.firstChild) charts.removeChild(charts.firstChild);
      if (!zone) { charts.appendChild(NN.bos("Bölge verisi yok.")); return; }
      NN.api.get("/api/admin/trends?zone=" + encodeURIComponent(zone) + "&metric=" + encodeURIComponent(metric) + "&days=" + days).then(function (data) {
        var unit = metric === "latency" ? "ms" : metric === "loss" ? "%" : "Mbps";
        charts.appendChild(NN.el("h2", { textContent: "Saatlik medyan (" + unit + ")" }));
        charts.appendChild(NN.grafik.cizgi([{ etiket: "Hafta içi", degerler: data.saatlik_medyan.hafta_ici }, { etiket: "Hafta sonu", degerler: data.saatlik_medyan.hafta_sonu }], { baslik: "Saatlik medyan · 00–23 " + unit, ymax: metric === "latency" ? Math.max(150, 1) : undefined, esik: metric === "latency" ? NN.yonetimGenel.saatEsikleri.yogun : undefined }));
        charts.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Çizgi 1: hafta içi · Kesikli çizgi: hafta sonu · X ekseni: saat · Y ekseni: " + unit }));
        var daily = data.gunluk_medyan || [];
        charts.appendChild(NN.el("h2", { textContent: "Günlük medyan (" + unit + ")" }));
        charts.appendChild(daily.length ? NN.grafik.cizgi([{ etiket: "Günlük medyan", degerler: daily.map(function (x) { return x.deger; }) }], { baslik: "Günlük medyan · " + unit }) : NN.bos("Günlük veri yok."));
        charts.appendChild(NN.el("h2", { textContent: "Gerçek ve tahmin karşılaştırması" }));
        var forecast = data.tahmin;
        charts.appendChild(metric !== "latency" ? NN.bos("Tahmin yalnızca gecikme için hesaplanır") : (!forecast || !forecast.gercek ? NN.bos("Yeterli veri yok") : NN.grafik.cizgi([{ etiket: "Gerçek", degerler: forecast.gercek }, { etiket: "Tahmin", degerler: forecast.tahmin }], { baslik: "Gerçek / tahmin · " + unit })));
        if (metric === "latency" && forecast) charts.appendChild(NN.el("p", { textContent: "Ortalama mutlak hata: " + (forecast.mae == null ? "veri yok" : forecast.mae + " " + unit) }));
      }).catch(function () { charts.appendChild(NN.bos("Trend verisi yüklenemedi.")); });
    }
    NN.api.get("/api/public/zones").then(function (data) { (data || []).forEach(function (item) { selector.appendChild(NN.el("option", { value: item.slug, textContent: item.ad })); }); zone = data && data.length ? data[0].slug : ""; selector.value = zone; draw(); }).catch(function () { charts.appendChild(NN.bos("Bölge listesi yüklenemedi.")); });
    selector.addEventListener("change", function () { zone = selector.value; draw(); });
    metricSelect.addEventListener("change", function () { metric = metricSelect.value; draw(); });
    daysSelect.addEventListener("change", function () { days = Number(daysSelect.value); draw(); });
  }
  NN.yonetimTrendler = { render: render };
  global.NN = NN;
})(window);
