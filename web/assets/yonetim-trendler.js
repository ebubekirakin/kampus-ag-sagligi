(function (global) {
  "use strict";
  var NN = global.NN;
  var metric = "latency";
  var days = 14;
  var zone = "";
  function hourSummary(values, unit, threshold) {
    var valid = (values || []).map(function (v, i) { return { v: v, i: i }; })
      .filter(function (p) { return p.v != null && Number.isFinite(Number(p.v)); });
    if (!valid.length) return "";
    var peak = valid.reduce(function (a, b) { return Number(a.v) >= Number(b.v) ? a : b; });
    var text = "En yüksek değer " + String(peak.i).padStart(2, "0") + ":00 (" + peak.v + " " + unit + ").";
    if (typeof threshold === "number") {
      var busy = valid.filter(function (p) { return Number(p.v) > threshold; }).map(function (p) { return String(p.i).padStart(2, "0") + ":00"; });
      if (busy.length) text += " Yoğun eşik üzerindeki saatler: " + busy.join(", ") + ".";
    }
    return text;
  }
  function dailySummary(rows, unit) {
    var valid = (rows || []).filter(function (r) { return r.deger != null && Number.isFinite(Number(r.deger)); });
    if (!valid.length) return "";
    var low = valid.reduce(function (a, b) { return Number(a.deger) <= Number(b.deger) ? a : b; });
    var high = valid.reduce(function (a, b) { return Number(a.deger) >= Number(b.deger) ? a : b; });
    function date(r) { var p = String(r.tarih || r.date || "").slice(0, 10).split("-"); return p.length === 3 ? p[2] + "." + p[1] : "—"; }
    return "En düşük değer " + date(low) + " (" + low.deger + " " + unit + "), en yüksek değer " + date(high) + " (" + high.deger + " " + unit + ").";
  }
  function chartSection(root, title, explanation) {
    var section = NN.el("section", { className: "kart yigin" },
      NN.el("h2", { textContent: title }),
      NN.el("p", { className: "ikincil-not", textContent: "Ne gösteriyor? " + explanation }));
    root.appendChild(section);
    return section;
  }
  function addSummary(section, text) {
    if (text) section.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Özet: " + text }));
  }
  function render(root) {
    var controls = NN.el("div", { className: "admin-trend-controls" });
    var selector = NN.el("select", { className: "admin-trend-region", "aria-label": "Bölge" });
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
        var hourlySection = chartSection(charts, "Saatlik medyan (" + unit + ")", "Saatlere göre ölçümlerin ortanca değerini gösterir.");
        var dayType = "hafta_ici";
        var chips = NN.el("div", { className: "satir-sar", "aria-label": "Gün tipi" });
        var hourlyChart = NN.el("div");
        hourlySection.appendChild(chips);
        hourlySection.appendChild(hourlyChart);
        function drawHourly() {
          while (chips.firstChild) chips.removeChild(chips.firstChild);
          while (hourlyChart.firstChild) hourlyChart.removeChild(hourlyChart.firstChild);
          [["hafta_ici", "Hafta içi"], ["hafta_sonu", "Hafta sonu"]].forEach(function (item) {
            chips.appendChild(NN.el("button", { type: "button", className: "chip", "aria-pressed": String(dayType === item[0]), textContent: item[1], onClick: function () { dayType = item[0]; drawHourly(); } }));
          });
          var values = (data.saatlik_medyan || {})[dayType] || [];
          var threshold = metric === "latency" ? NN.yonetimGenel.saatEsikleri.yogun : undefined;
          hourlyChart.appendChild(NN.grafik.cizgi([{ etiket: dayType === "hafta_ici" ? "Hafta içi" : "Hafta sonu", degerler: values }], { baslik: "Saatlik medyan · 00–23 " + unit, saatlik: true, birim: unit, esik: threshold, tepeEtiketi: true }));
          addSummary(hourlyChart, hourSummary(values, unit, threshold));
        }
        drawHourly();
        var daily = data.gunluk_medyan || [];
        var dailySection = chartSection(charts, "Günlük medyan (" + unit + ")", "Her günün ortanca ölçümünü gösterir.");
        var dates = daily.map(function (x) { var parts = String(x.tarih || x.date || "").slice(0, 10).split("-"); return parts.length === 3 ? parts[2] + "." + parts[1] : "—"; });
        dailySection.appendChild(daily.length ? NN.grafik.cizgi([{ etiket: "Günlük medyan", degerler: daily.map(function (x) { return x.deger; }) }], { baslik: "Günlük medyan · " + unit, birim: unit, xEtiketler: dates }) : NN.bos("Günlük veri yok."));
        addSummary(dailySection, dailySummary(daily, unit));
        var forecastSection = chartSection(charts, "Gerçek ve tahmin karşılaştırması", "Son üç günün saatlik medyanları ile tahmini karşılaştırır.");
        var forecast = data.tahmin;
        var validHours = forecast && Array.isArray(forecast.gercek) && Array.isArray(forecast.tahmin)
          ? forecast.gercek.filter(function (value, index) { return value != null && forecast.tahmin[index] != null; }).length : 0;
        if (metric !== "latency") forecastSection.appendChild(NN.bos("Tahmin yalnızca gecikme için hesaplanır"));
        else if (validHours < 6) {
          forecastSection.appendChild(NN.bos("Yeterli veri yok: son 3 günde yalnızca " + validHours + " saat için yeterli ölçüm var."));
          forecastSection.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Tahmin, geçmiş haftaların aynı saat ortalamasına dayanır; en az 6 saatlik veri gerekir." }));
        }
        else {
          forecastSection.appendChild(NN.grafik.cizgi([{ etiket: "Gerçek", degerler: forecast.gercek }, { etiket: "Tahmin", degerler: forecast.tahmin }], { baslik: "Gerçek / tahmin · " + unit, saatlik: true, birim: unit }));
          forecastSection.appendChild(NN.el("p", { textContent: "Ortalama mutlak hata: " + (forecast.mae == null ? "veri yok" : forecast.mae + " ms") + " (son 3 günün hafta içi saatlik medyanları üzerinden)" }));
          forecastSection.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Bu değer saatlik medyanları karşılaştırır. Analiz ve yapay zekâ raporundaki hata tek tek ölçümler üzerinden hesaplanır." }));
          addSummary(forecastSection, forecast.mae == null ? "" : validHours + " saat karşılaştırıldı; ortalama mutlak hata " + forecast.mae + " ms.");
        }
      }).catch(function () { charts.appendChild(NN.bos("Trend verisi yüklenemedi.")); });
    }
    NN.api.get("/api/public/zones").then(function (data) { (data || []).forEach(function (item) { selector.appendChild(NN.el("option", { value: item.slug, textContent: item.ad })); }); zone = data && data.length ? data[0].slug : ""; selector.value = zone; draw(); }).catch(function () { charts.appendChild(NN.bos("Bölge listesi yüklenemedi.")); });
    selector.addEventListener("change", function () { zone = selector.value; draw(); });
    metricSelect.addEventListener("change", function () { metric = metricSelect.value; draw(); });
    daysSelect.addEventListener("change", function () { days = Number(daysSelect.value); draw(); });
  }
  NN.yonetimTrendler = { render: render, hourSummary: hourSummary, dailySummary: dailySummary };
  global.NN = NN;
})(window);
