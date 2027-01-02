(function (global) {
  "use strict";

  var NN = global.NN || {};
  var filtre = "tum";
  var gun = new Date().getDay() === 0 || new Date().getDay() === 6 ? "weekend" : "weekday";
  var saat = new Date().getHours();

  function rozet(zone) {
    return NN.el("span", { className: "rozet " + (zone.durum || "veri-yok") },
      NN.ikon(zone.durum === "iyi" ? "wifi" : "uyari", 14), NN.el("span", { textContent: zone.etiket || "Veri yetersiz" }));
  }

  function bolgeKarti(zone) {
    var durumSinif = "durum-" + (zone.durum || "veri-yok");
    var card = NN.el("a", { className: "kart kesfet-bolge " + durumSinif, href: "#/bolge/" + encodeURIComponent(zone.slug) });
    var skorText = (zone.durum === "veri-yok" || zone.skor === null) ? "—" : Number(zone.skor).toFixed(0);
    card.appendChild(NN.el("div", { className: "kesfet-bolge-ust", "aria-label": "Bölge durumu" },
      NN.el("div", { className: "yigin" },
        NN.el("strong", { textContent: zone.ad }),
        NN.el("span", { className: "ikincil-not", textContent: [zone.bina, zone.kat].filter(Boolean).join(" · ") })
      ),
      NN.el("div", { className: "satir-sar" },
        rozet(zone),
        NN.el("span", { className: "kesfet-bolge-skor", textContent: skorText })
      )
    ));
    if (zone.durum === "veri-yok" || zone.skor === null) {
      card.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Veri yetersiz" }));
      return card;
    }
    card.appendChild(NN.el("label", { className: "ikincil-not", textContent: "Medyan gecikme: " + (zone.medyan_gecikme_ms == null ? "veri yok" : zone.medyan_gecikme_ms + " ms") }));
    var progress = NN.el("progress", { className: "kesfet-ilerleme", max: "150", value: String(Math.max(0, Math.min(150, Number(zone.medyan_gecikme_ms) || 0))), "aria-label": "Medyan gecikme göstergesi" });
    card.appendChild(progress);
    card.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Ölçüm aralığı: " + zone.olcum_kovasi }));
    return card;
  }

  function drawZones(root, zones) {
    while (root.firstChild) root.removeChild(root.firstChild);
    var list = zones.slice().sort(function (a, b) {
      if (a.skor == null) return b.skor == null ? a.ad.localeCompare(b.ad, "tr") : 1;
      if (b.skor == null) return -1;
      return b.skor - a.skor;
    }).filter(function (zone) {
      if (filtre === "sakin") return zone.durum === "iyi";
      if (filtre === "dikkat") return zone.durum === "orta" || zone.durum === "zayif";
      return true;
    });
    if (!list.length) {
      root.appendChild(NN.bos("Bu filtrede gösterilecek bölge yok."));
      return;
    }
    list.forEach(function (zone) { root.appendChild(bolgeKarti(zone)); });
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function render(container, signal, summaryPromise) {
    clear(container);
    var pageTitle = document.getElementById("sayfa-baslik");
    if (pageTitle) pageTitle.textContent = "Kampüste internet nerede iyi?";
    container.appendChild(NN.el("span", { className: "ikincil-not", textContent: "Keşfet" }));
    var summaryBox = NN.el("section", { className: "kart kesfet-ozet yigin" }, NN.yukleniyor("Kampüs özeti yükleniyor…"));
    var bestBox = NN.el("section", { className: "kesfet-hero", "aria-labelledby": "en-iyi-baslik" },
      NN.el("span", { id: "en-iyi-baslik", className: "kesfet-hero-etiket", textContent: "ŞU AN EN İYİ NOKTA" }));
    bestBox.appendChild(NN.binaSiluet());
    var zoneBox = NN.el("section", { className: "yigin" });
    zoneBox.appendChild(NN.yukleniyor("Bölgeler yükleniyor…"));
    container.appendChild(bestBox);
    var controls = NN.el("div", { className: "kesfet-secici-serit" });
    container.appendChild(controls);
    container.appendChild(summaryBox);
    var guide = NN.el("section", { className: "kart demo-rehber yigin" });
    guide.hidden = true;
    container.appendChild(guide);
    var updateStatus = NN.el("p", { className: "ikincil-not", role: "status" });
    container.appendChild(updateStatus);
    container.appendChild(NN.el("h2", { textContent: "Bölgeler" }));
    var filters = NN.el("div", { className: "satir-sar", role: "group", "aria-label": "Bölge filtresi" });
    [["tum", "Tümü"], ["sakin", "Sakin"], ["dikkat", "Dikkat"]].forEach(function (item) {
      filters.appendChild(NN.el("button", { type: "button", className: "chip", "aria-pressed": String(filtre === item[0]), textContent: item[1], onClick: function () {
        filtre = item[0];
        Array.from(filters.children).forEach(function (button) { button.setAttribute("aria-pressed", String(button.textContent === item[1])); });
        if (window._nnZones) drawZones(zoneBox, window._nnZones);
      } }));
    });
    container.appendChild(filters);
    zoneBox.className = "kesfet-grid";
    container.appendChild(zoneBox);

    function showData(results) {
      if (signal && signal.aborted) return;
      var summary = results[0] || {};
      var zones = Array.isArray(results[1]) ? results[1] : [];
      guide.hidden = summary.veri_turu !== "simulated";
      if (!guide.hidden) {
        clear(guide);
        guide.appendChild(NN.el("h2", { textContent: "Jüri gösterim turu" }));
        guide.appendChild(NN.el("p", { textContent: "Bu görünüm örnek simüle verilerden oluşur. Haritayı inceleyin, yerel ölçüm akışını deneyin ve yönetici özetine geçin." }));
        var links = NN.el("div", { className: "demo-rehber-baglar" });
        [["konum", "Haritayı aç", "#/harita"], ["saat", "Ölçümü dene", "#/olc"], ["grafik", "Yönetici ekranı", "/yonetim"]].forEach(function (item) {
          links.appendChild(NN.el("a", { className: "dugme-ikincil", href: item[2] }, NN.ikon(item[0], 18), NN.el("span", { textContent: item[1] })));
        });
        guide.appendChild(links);
      }
      clear(summaryBox);
      var campusStatus = summary.kampus_durum || "veri-yok";
      var campusLabel = campusStatus === "veri-yok" ? "Veri yok" : summary.kampus_etiket;
      var insights = NN.el("ul", { className: "yigin" });
      (summary.one_cikanlar || []).forEach(function (line) { insights.appendChild(NN.el("li", { textContent: String(line) })); });
      var campusStatusText = NN.el("div", { className: "yigin" },
        NN.el("span", { className: "rozet " + campusStatus, textContent: "Kampüs skoru · " + campusLabel }));
      summaryBox.appendChild(NN.el("div", { className: "satir-sar" }, NN.grafik.halka(summary.kampus_skoru, campusStatus), campusStatusText, insights));
      window._nnZones = zones;
      drawZones(zoneBox, zones);
      updateStatus.textContent = "Son güncelleme: " + new Date().toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" }) + " · Otomatik yenilenir";
    }
    Promise.all([
      summaryPromise || NN.api.get("/api/public/summary", { signal: signal }),
      NN.api.get("/api/public/zones", { signal: signal })
    ]).then(showData).catch(function (error) {
      if (error && error.name === "AbortError") return;
      clear(summaryBox);
      summaryBox.appendChild(NN.bos("Kampüs özeti yüklenemedi."));
      clear(zoneBox);
      zoneBox.appendChild(NN.bos("Bölgeler yüklenemedi."));
    });
    NN.canliYenile(summaryBox, function () {
      return Promise.all([
        NN.api.get("/api/public/summary", { signal: signal }),
        NN.api.get("/api/public/zones", { signal: signal })
      ]).then(function (results) {
        showData(results);
        if (!signal || !signal.aborted) loadBest();
      }).catch(function (error) {
        if (!signal || !signal.aborted) updateStatus.textContent = "Güncelleme alınamadı; tekrar denenecek.";
      });
    }, signal);

    var today = new Date(), todayKind = today.getDay() === 0 || today.getDay() === 6 ? "weekend" : "weekday";
    [ ["weekday", "Hafta içi"], ["weekend", "Hafta sonu"] ].forEach(function (item) {
      controls.appendChild(NN.el("button", { type: "button", className: "chip", "data-day": item[0], "aria-pressed": String(gun === item[0]), textContent: item[1] + (item[0] === todayKind ? " · Bugün" : ""), onClick: function () {
        gun = item[0];
        Array.from(controls.querySelectorAll("[data-day]")).forEach(function (button) { button.setAttribute("aria-pressed", String(button.getAttribute("data-day") === gun)); });
        loadBest();
      } }));
    });
    var hour = NN.el("select", { "aria-label": "Saat seçimi" });
    for (var h = 0; h < 24; h += 1) hour.appendChild(NN.el("option", { value: String(h), textContent: String(h).padStart(2, "0") + ":00" }));
    hour.value = String(saat);
    hour.addEventListener("change", function () { saat = Number(hour.value); loadBest(); });
    controls.appendChild(hour);
    function addMeasureLink() {
      if (!signal || !signal.aborted) {
        bestBox.appendChild(NN.el("a", { className: "dugme-ikincil", href: "#/olc", textContent: "Bağlantımı ölç" }));
      }
    }
    var bestRequest = 0;
    function loadBest() {
      var requestId = ++bestRequest;
      NN.api.get("/api/public/best-spot?day=" + encodeURIComponent(gun) + "&hour=" + encodeURIComponent(saat), { signal: signal })
        .then(function (spot) {
          if (requestId !== bestRequest || (signal && signal.aborted)) return;
          while (bestBox.children.length > 2) bestBox.removeChild(bestBox.lastChild);
          if (!spot) {
            bestBox.appendChild(NN.bos("Bu saat için yeterli veri yok"));
            addMeasureLink();
            return;
          }
          bestBox.appendChild(NN.el("div", { className: "satir-sar" },
            NN.el("p", { className: "kesfet-hero-baslik", textContent: spot.ad }),
            NN.el("span", { className: "kesfet-bolge-skor", textContent: Number(spot.skor).toFixed(1) }),
            rozet(spot)
          ));
          bestBox.appendChild(NN.el("p", { textContent: "Tahmini gecikme: " + spot.tahmini_gecikme_ms + " ms" }));
          var strip = NN.el("div", { className: "kesfet-saat" });
          bestBox.appendChild(strip);
          var selectedDay = gun === "weekday" ? "hafta_ici" : "hafta_sonu";
          NN.api.get("/api/public/zones/" + encodeURIComponent(spot.slug), { signal: signal }).then(function (detail) {
            if (requestId !== bestRequest || (signal && signal.aborted)) return;
            var now = new Date(), today = now.getDay() === 0 || now.getDay() === 6 ? "hafta_sonu" : "hafta_ici";
            strip.appendChild(NN.grafik.saatSeridi((detail.saatlik_medyan_gecikme_ms || {})[selectedDay] || [], { kucuk: true, simdi: today === selectedDay ? now.getHours() : null }));
          }).catch(function () {});
          bestBox.appendChild(NN.el("a", { className: "dugme-ikincil kesfet-hero-detay", href: "#/bolge/" + encodeURIComponent(spot.slug), textContent: "Detay" }));
          addMeasureLink();
        }).catch(function (error) {
          if (requestId !== bestRequest || (error && error.name === "AbortError")) return;
          while (bestBox.children.length > 2) bestBox.removeChild(bestBox.lastChild);
          bestBox.appendChild(NN.bos("Öneri şu anda yüklenemiyor."));
        });
    }
    loadBest();
  }

  NN.kesfet = { render: render };
  global.NN = NN;
})(typeof window !== "undefined" ? window : globalThis);
