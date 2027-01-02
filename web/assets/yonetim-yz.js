(function (global) {
  "use strict";
  var NN = global.NN;
  var checks = [["privacy", "Gizlilik"], ["entities", "Varlık"], ["numbers", "Sayılar"], ["coverage", "Kapsam"]];
  function passed(check) {
    var status = check && typeof check === "object" ? (check.status == null ? check.gecti : check.status) : check;
    return status === true || (typeof status === "string" && ["geçti", "passed"].indexOf(status.trim().toLocaleLowerCase("tr")) !== -1);
  }
  function reportText(text) {
    var box = NN.el("section", { className: "kart rapor-metin" });
    String(text || "").split(/\r?\n/).forEach(function (line) {
      var heading = line.match(/^\s*\*\*(.+?)\*\*\s*$/);
      if (heading) box.appendChild(NN.el("h3", { textContent: heading[1] }));
      else if (line.trim()) box.appendChild(NN.el("p", { textContent: line }));
    });
    return box;
  }
  function render(root) {
    NN.api.get("/api/admin/llm-report").then(function (data) {
      if (!data || !data.var) { root.appendChild(NN.bos("Henüz rapor üretilmedi. Terminalde 'python -m llm.report' çalıştır.")); return; }
      root.appendChild(reportText(data.rapor_metni));
      checks.forEach(function (item) {
        var check = (data.dogrulama || {})[item[0]];
        var ok = passed(check);
        var detail = check && typeof check === "object" ? (check.detay || check.detail) : "";
        var suffix = !ok && typeof detail === "string" && detail ? " · " + detail.slice(0, 160) : "";
        root.appendChild(NN.el("p", { className: "rozet " + (ok ? "iyi" : "zayif"), textContent: item[1] + ": " + (ok ? "Geçti" : "Kaldı") + suffix }));
      });
      root.appendChild(NN.el("p", { textContent: "Model: " + (data.model || "—") + " · Süre: " + (data.sure_sn == null ? "—" : data.sure_sn + " sn") + " · Üretim: " + (data.uretim_zamani || "—") }));
      if (data.enjeksiyon === "UYDU") root.appendChild(NN.el("p", { className: "kart rozet zayif", textContent: "Bu model veri içine gömülü komuta uydu; çıktısı yalnızca bilgi içindir" }));
      root.appendChild(NN.el("p", { className: "kart", textContent: "Bu metin yerel bir yapay zekâ modeliyle üretilir; sayılar otomatik kontrol edilir, karar vermek için kullanılmaz. Veri bilgisayardan dışarı çıkmaz." }));
    }).catch(function () { root.appendChild(NN.bos("Yapay zekâ raporu yüklenemedi.")); });
  }
  NN.yonetimYz = { render: render, dogrulamaGecti: passed }; global.NN = NN;
})(window);
