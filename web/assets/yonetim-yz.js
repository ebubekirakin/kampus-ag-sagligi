(function (global) {
  "use strict";
  var NN = global.NN;
  function render(root) {
    NN.api.get("/api/admin/llm-report").then(function (data) {
      if (!data || !data.var) { root.appendChild(NN.bos("Henüz rapor üretilmedi. Terminalde 'python -m llm.report' çalıştır.")); return; }
      var report = NN.el("pre", { className: "kart rapor-metin", textContent: String(data.rapor_metni || "") }); root.appendChild(report);
      Object.keys(data.dogrulama || {}).forEach(function (key) { var check = data.dogrulama[key]; var passed = check === true || check.gecti === true || check.status === "geçti"; root.appendChild(NN.el("p", { className: "rozet " + (passed ? "iyi" : "zayif"), textContent: (passed ? "Geçti · " : "Kaldı · ") + key + (typeof check === "object" && check.detay ? ": " + check.detay : "") })); });
      root.appendChild(NN.el("p", { textContent: "Model: " + (data.model || "—") + " · Süre: " + (data.sure_sn == null ? "—" : data.sure_sn + " sn") + " · Üretim: " + (data.uretim_zamani || "—") }));
      if (data.enjeksiyon === "UYDU") root.appendChild(NN.el("p", { className: "kart rozet zayif", textContent: "Bu model veri içine gömülü komuta uydu; çıktısı yalnızca bilgi içindir" }));
      root.appendChild(NN.el("p", { className: "kart", textContent: "Bu metin yerel bir yapay zekâ modeliyle üretilir; sayılar otomatik kontrol edilir, karar vermek için kullanılmaz. Veri bilgisayardan dışarı çıkmaz." }));
    }).catch(function () { root.appendChild(NN.bos("Yapay zekâ raporu yüklenemedi.")); });
  }
  NN.yonetimYz = { render: render }; global.NN = NN;
})(window);
