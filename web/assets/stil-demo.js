(function () {
  "use strict";

  function renderGallery() {
    var root = document.getElementById("galeri-kok");
    if (!root || !window.NN) return;
    while (root.firstChild) root.removeChild(root.firstChild);

    var badges = NN.el("section", { className: "kart yigin" },
      NN.el("h2", { textContent: "Durum Rozetleri ve Düğmeler" }),
      NN.el("div", { className: "satir-sar" },
        NN.el("span", { className: "rozet iyi", textContent: "İyi (92)" }),
        NN.el("span", { className: "rozet orta", textContent: "Orta (64)" }),
        NN.el("span", { className: "rozet zayif", textContent: "Zayıf (38)" }),
        NN.el("span", { className: "rozet veri-yok", textContent: "Veri yok" })
      ),
      NN.el("div", { className: "satir-sar" },
        NN.el("button", { type: "button", className: "dugme", textContent: "Birincil Düğme" }),
        NN.el("button", { type: "button", className: "dugme-ikincil", textContent: "İkincil Düğme" }),
        NN.el("button", { type: "button", className: "dugme-tehlike", textContent: "Tehlike Düğmesi" }),
        NN.el("button", { type: "button", className: "chip aktif", "aria-pressed": "true", textContent: "Aktif Filtre" })
      )
    );

    var charts = NN.el("section", { className: "izgara" },
      NN.el("div", { className: "kart yigin" }, NN.el("h3", { textContent: "Skor Halkası" }), NN.grafik.halka(86, "iyi")),
      NN.el("div", { className: "kart yigin" }, NN.el("h3", { textContent: "Saatlik Çizgi" }), NN.grafik.cizgi([
        { ad: "Hafta içi", degerler: [22, 26, 31, 48, 35, 28] },
        { ad: "Hafta sonu", degerler: [18, 20, 21, 24, 22, 19] }
      ], { baslik: "Örnek saatlik gecikme" })),
      NN.el("div", { className: "kart yigin" }, NN.el("h3", { textContent: "Bölge Çubukları" }), NN.grafik.cubuk([
        { etiket: "Kütüphane 1. kat", deger: 88, durum: "iyi", birim: "puan" },
        { etiket: "Mühendislik B", deger: 42, durum: "zayif", birim: "puan" }
      ], { baslik: "Örnek bölge skorları" }))
    );

    var states = NN.el("section", { className: "izgara" },
      NN.bos("Örnek boş durum mesajı."),
      NN.yukleniyor("Örnek yükleniyor durumu..."),
      NN.hata("Örnek hata kutusu.", function () {})
    );

    root.appendChild(badges);
    root.appendChild(charts);
    root.appendChild(states);
  }

  document.addEventListener("DOMContentLoaded", function () {
    renderGallery();
    var toggle = document.getElementById("tema-sec");
    if (toggle) {
      toggle.addEventListener("click", function () {
        document.body.classList.toggle("tema-yonetim");
        toggle.textContent = document.body.classList.contains("tema-yonetim")
          ? "Öğrenci temasına dön"
          : "Yönetici temasını dene";
      });
    }
  });
})();
