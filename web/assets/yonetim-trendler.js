(function (global) {
  "use strict";
  var NN = global.NN;
  var metric = "latency";
  var days = 14;
  var zone = "";
  function render(root) {
    var controls = NN.el("div", { className: "admin-trend-controls" });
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
        charts.appendChild(NN.grafik.cizgi([{ etiket: "Hafta içi", degerler: data.saatlik_medyan.hafta_ici }, { etiket: "Hafta sonu", degerler: data.saatlik_medyan.hafta_sonu }], { baslik: "Saatlik medyan · 00–23 " + unit, saatlik: true, birim: unit, esik: metric === "latency" ? NN.yonetimGenel.saatEsikleri.yogun : undefined }));
        var daily = data.gunluk_medyan || [];
        charts.appendChild(NN.el("h2", { textContent: "Günlük medyan (" + unit + ")" }));
        var dates = daily.map(function (x) { var parts = String(x.tarih || x.date || "").slice(0, 10).split("-"); return parts.length === 3 ? parts[2] + "." + parts[1] : "—"; });
        charts.appendChild(daily.length ? NN.grafik.cizgi([{ etiket: "Günlük medyan", degerler: daily.map(function (x) { return x.deger; }) }], { baslik: "Günlük medyan · " + unit, birim: unit, xEtiketler: dates }) : NN.bos("Günlük veri yok."));
        charts.appendChild(NN.el("h2", { textContent: "Gerçek ve tahmin karşılaştırması" }));
        var forecast = data.tahmin;
        var validHours = forecast && Array.isArray(forecast.gercek) && Array.isArray(forecast.tahmin)
          ? forecast.gercek.filter(function (value, index) { return value != null && forecast.tahmin[index] != null; }).length : 0;
        if (metric !== "latency") charts.appendChild(NN.bos("Tahmin yalnızca gecikme için hesaplanır"));
        else if (validHours < 6) charts.appendChild(NN.bos("Yeterli veri yok: son 3 günde yalnızca " + validHours + " saat için yeterli ölçüm var."));
        else {
          charts.appendChild(NN.grafik.cizgi([{ etiket: "Gerçek", degerler: forecast.gercek }, { etiket: "Tahmin", degerler: forecast.tahmin }], { baslik: "Gerçek / tahmin · " + unit, saatlik: true, birim: unit }));
          charts.appendChild(NN.el("p", { textContent: "Ortalama mutlak hata: " + (forecast.mae == null ? "veri yok" : forecast.mae + " ms") + " (son 3 günün hafta içi saatlik medyanları üzerinden)" }));
          charts.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Bu değer saatlik medyanları karşılaştırır. Analiz ve yapay zekâ raporundaki hata tek tek ölçümler üzerinden hesaplanır." }));
        }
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
