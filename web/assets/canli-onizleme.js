(function (global) {
  "use strict";
  var NN = global.NN;
  NN.canliOnizleme = function (signal) {
    var panel = NN.el("section", { className: "kart yigin canli-onizleme" });
    panel.appendChild(NN.el("h3", { textContent: "Sunucu bilgisayarının canlı ölçümü" }));
    panel.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Son ölçüm önizlemesidir. Ana ölçüm kayıtlarına ve harita skorlarına eklenmez." }));
    panel.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Ölçüm sunucu bilgisayarının bağlantısını kullanır. Varsayılan hız hedefleri internet erişimi ve veri trafiği gerektirir." }));
    var body = NN.el("div", { className: "yigin", role: "status" });
    panel.appendChild(body);
    var consent = NN.el("input", { type: "checkbox" });
    var consentLabel = NN.el("label", { className: "olc-onay" }, consent, NN.el("span", { textContent: "İnternet hız testi için veri trafiği oluşmasını kabul ediyorum." }));
    var start = NN.el("button", { type: "button", className: "dugme", textContent: "Gerçek ölçümü başlat" });
    var available = false, running = false;
    start.disabled = true;
    consentLabel.hidden = true;
    start.hidden = true;
    panel.appendChild(consentLabel);
    panel.appendChild(start);
    consent.addEventListener("change", function () { start.disabled = !available || running || !consent.checked; });
    function clear() { while (body.firstChild) body.removeChild(body.firstChild); }
    function refresh() {
      clear();
      body.appendChild(NN.yukleniyor("Sonuç yükleniyor…"));
      return NN.api.get("/api/public/measure/live-preview", { signal: signal }).then(function (data) {
        if (signal && signal.aborted) return;
        available = Boolean(data && data.baslatilabilir);
        start.hidden = !available;
        consentLabel.hidden = !available;
        start.disabled = !available || running || !consent.checked;
        clear();
        if (!data || !data.var) { body.appendChild(NN.bos("Henüz canlı ölçüm sonucu yok.")); return; }
        body.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Ölçüm zamanı: " + new Date(data.timestamp).toLocaleString("tr-TR") }));
        var grid = NN.el("div", { className: "bolge-metrikler" });
        [["Gecikme", "rtt_ms", "ms"], ["Başarısız bağlantı", "loss_pct", "%"], ["İndirme", "down_mbps", "Mbps"], ["Yükleme", "up_mbps", "Mbps"]].forEach(function (item) {
          var band = item[1] === "rtt_ms" ? NN.saatBandi(data[item[1]]) : "bilgi";
          grid.appendChild(NN.el("section", { className: "kart bolge-metrik " + band },
            NN.el("span", { className: "ikincil-not", textContent: item[0] }),
            NN.el("strong", { textContent: data[item[1]] == null ? "Ölçülemedi" : Number(data[item[1]]).toFixed(1) + " " + item[2] })));
        });
        body.appendChild(grid);
      }).catch(function (error) {
        if (error && error.name === "AbortError") return;
        clear(); body.appendChild(NN.bos("Canlı önizleme yüklenemedi."));
      });
    }
    start.addEventListener("click", function () {
      if (!available || running || !consent.checked) return;
      running = true;
      start.disabled = true;
      consent.disabled = true;
      start.textContent = "Ölçüm sürüyor…";
      clear();
      body.appendChild(NN.yukleniyor("Gecikme, indirme ve yükleme ölçülüyor…"));
      NN.api.post("/api/public/measure/live-preview", {}, { signal: signal }).then(function () {
        if (!signal || !signal.aborted) return refresh();
      }).catch(function (error) {
        if (error && error.name === "AbortError") return;
        clear();
        body.appendChild(NN.bos(error && error.status === 409 ? "Bir canlı ölçüm zaten sürüyor." : "Canlı ölçüm başlatılamadı."));
      }).finally(function () {
        running = false;
        consent.checked = false;
        consent.disabled = false;
        start.disabled = true;
        start.textContent = "Gerçek ölçümü başlat";
      });
    });
    panel.appendChild(NN.el("button", { type: "button", className: "dugme-ikincil", textContent: "Son sonucu yenile", onClick: refresh }));
    refresh();
    return panel;
  };
  global.NN = NN;
})(window);
