(function () {
  "use strict";

  var SLUG_RE = /^[a-z0-9-]+$/;
  var aktifDenetleyici = null;

  function _temizle(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function _fetchJson(url, signal) {
    return fetch(url, { credentials: "same-origin", signal: signal })
      .catch(function (err) {
        if (err && err.name === "AbortError") throw err;
        var netErr = new Error("Bağlantı kurulamadı.");
        netErr.status = 0;
        throw netErr;
      })
      .then(function (resp) {
        return resp
          .json()
          .catch(function () {
            return {};
          })
          .then(function (data) {
            if (!resp.ok) {
              var e = new Error(resp.status === 429 ? "Çok sık istek, biraz sonra dene." : "Veriler şu anda yüklenemiyor.");
              e.status = resp.status;
              throw e;
            }
            return data;
          });
      });
  }

  function _guncelleRozet(veriTuru) {
    var rozet = document.getElementById("veri-rozet");
    var aciklama = document.getElementById("veri-aciklama");
    if (!rozet || !aciklama) return;
    if (veriTuru === "loading") {
      rozet.className = "rozet veri-yok";
      rozet.textContent = "Yükleniyor";
      aciklama.textContent = "";
    } else if (veriTuru === "error") {
      rozet.className = "rozet veri-yok";
      rozet.textContent = "Veri türü alınamadı";
      aciklama.textContent = "";
    } else if (veriTuru === "simulated") {
      rozet.className = "rozet orta";
      rozet.textContent = "SİMÜLE VERİ";
      aciklama.textContent = "Bu ekran örnek amaçlı simüle kampüs verisiyle çalışır.";
    } else if (veriTuru === "real") {
      rozet.className = "rozet iyi";
      rozet.textContent = "Gerçek ölçümler";
      aciklama.textContent = "";
    } else {
      rozet.className = "rozet veri-yok";
      rozet.textContent = "Veri türü alınamadı";
      aciklama.textContent = "";
    }
  }

  function _navGuncelle(aktifRota) {
    var links = document.querySelectorAll("nav.alt-nav a[data-rota]");
    for (var i = 0; i < links.length; i += 1) {
      var a = links[i];
      if (a.getAttribute("data-rota") === aktifRota) {
        a.setAttribute("aria-current", "page");
      } else {
        a.removeAttribute("aria-current");
      }
    }
  }

  function _rotaCoz(hash) {
    var temiz = (hash || "").replace(/^#/, "");
    if (!temiz || temiz === "/" || temiz === "/kesfet") {
      return { ad: "kesfet", baslik: "Keşfet", nav: "kesfet" };
    }
    if (temiz === "/harita") {
      return { ad: "harita", baslik: "Kampüs Haritası", nav: "harita" };
    }
    if (temiz === "/gizlilik") {
      return { ad: "gizlilik", baslik: "Gizlilik", nav: "gizlilik" };
    }
    if (temiz === "/olc") {
      return { ad: "olc", baslik: "Ölçüm", nav: "olc" };
    }
    if (temiz.indexOf("/bolge/") === 0) {
      var slug = temiz.slice(7);
      if (SLUG_RE.test(slug)) {
        return { ad: "bolge", slug: slug, baslik: "Bölge Detayı", nav: "harita" };
      }
    }
    return { ad: "bulunamadi", baslik: "Sayfa bulunamadı", nav: "" };
  }

  function _gizlilikIcerigi() {
    return NN.el("div", { className: "yigin" },
      NN.el("section", { className: "kart yigin" },
        NN.el("h2", { textContent: "Neler toplanır?" }),
        NN.el("p", { textContent: "Gecikme (ms), paket kaybı, indirme/yükleme hızı, sinyal gücü (dBm) ve seçilen kampüs bölgesi toplanır." })
      ),
      NN.el("section", { className: "kart yigin" },
        NN.el("h2", { textContent: "Neler toplanmaz?" }),
        NN.el("p", { textContent: "Adın, telefon numaran, konumun ve ham IP adresin toplanmaz. Cihaz kimliği sunucuda geri döndürülemez biçimde gizlenir." })
      ),
      NN.el("section", { className: "kart yigin" },
        NN.el("h2", { textContent: "Veri işleme ve gizlilik ilkeleri" }),
        NN.el("p", { textContent: "Küçük veya az ölçümlü bölgelerde sayısal değer gösterilmez. Veriler kampüs dışına çıkmaz; yapay zekâ yalnızca anonim özeti görür." }),
        NN.el("p", { className: "ikincil-not", textContent: "Bu sayfa bir bitirme projesi prototipidir. Veri kullanımıyla ilgili sorularınız için proje sahibiyle iletişime geçebilirsiniz." })
      )
    );
  }

  function _hataKutusuGoster(govde, err) {
    _temizle(govde);
    var mesaj = err && err.status === 429
      ? "Çok sık istek, biraz sonra dene."
      : "Veriler şu anda yüklenemiyor.";
    govde.appendChild(NN.hata(mesaj, function () { render(); }));
  }

  function render() {
    if (aktifDenetleyici) {
      aktifDenetleyici.abort();
    }
    aktifDenetleyici = new AbortController();
    var signal = aktifDenetleyici.signal;

    var rota = _rotaCoz(window.location.hash);
    var baslikEl = document.getElementById("sayfa-baslik");
    var govde = document.getElementById("sayfa-govde");
    var duyuru = document.getElementById("duyuru");
    var mainEl = document.getElementById("icerik");

    if (baslikEl) baslikEl.textContent = rota.baslik;
    document.title = "NetNabız — " + rota.baslik;
    _navGuncelle(rota.nav);
    if (duyuru) duyuru.textContent = rota.baslik + " sayfası açıldı.";
    if (mainEl) mainEl.focus();

    if (!govde) return;
    _temizle(govde);
    _guncelleRozet("loading");
    var summaryPromise = _fetchJson("/api/public/summary", signal)
      .then(function (data) {
        if (!signal.aborted) _guncelleRozet(data && data.veri_turu);
        return data;
      })
      .catch(function (err) {
        if (!err || err.name !== "AbortError") _guncelleRozet("error");
        throw err;
      });

    if (rota.ad === "bulunamadi") {
      summaryPromise.catch(function () {});
      govde.appendChild(NN.bos("Sayfa bulunamadı."));
      return;
    }

    if (rota.ad === "gizlilik") {
      summaryPromise.catch(function () {});
      govde.appendChild(_gizlilikIcerigi());
      return;
    }

    if (rota.ad === "harita") {
      summaryPromise.catch(function () {});
      NN.harita.render(govde, signal);
      return;
    }

    if (rota.ad === "bolge") {
      summaryPromise.catch(function () {});
      NN.bolge.render(govde, rota.slug, signal);
      return;
    }

    if (rota.ad === "kesfet" && NN.kesfet && typeof NN.kesfet.render === "function") {
      NN.kesfet.render(govde, signal, summaryPromise);
      return;
    }

    if (rota.ad === "olc" && NN.olc && typeof NN.olc.render === "function") {
      govde.appendChild(NN.yukleniyor());
      summaryPromise.then(function (data) {
        if (signal.aborted) return;
        _temizle(govde);
        if (data && data.web_olcum_acik) NN.olc.render(govde, signal);
        else govde.appendChild(NN.el("section", { className: "kart yigin" },
          NN.bos("Web ölçümü bu sunucuda kapalı"),
          NN.el("p", { textContent: "Demo ortamında ölçüm akışını denemek için ayrı demo başlatıcısını kullanabilirsiniz." }),
          NN.el("a", { className: "dugme-ikincil", href: "#/kesfet", textContent: "Keşfet'e dön" })));
      }).catch(function (error) {
        if (signal.aborted) return;
        _temizle(govde);
        _hataKutusuGoster(govde, error);
      });
      return;
    }

    summaryPromise
      .then(function (data) {
        _temizle(govde);
        _guncelleRozet(data && data.veri_turu);
        var skor = data ? data.kampus_skoru : null;
        var enIyi = data && data.en_iyi_bolge ? data.en_iyi_bolge : "Veri yok";
        var cumleler = Array.isArray(data && data.one_cikanlar) ? data.one_cikanlar : [];

        var liste = NN.el("ul", { className: "yigin" });
        for (var i = 0; i < cumleler.length; i += 1) {
          liste.appendChild(NN.el("li", { textContent: String(cumleler[i]) }));
        }
        if (!cumleler.length) {
          liste.appendChild(NN.el("li", { textContent: "Henüz öne çıkan özet bulunmuyor." }));
        }

        govde.appendChild(
          NN.el("section", { className: "kart yigin" },
            NN.el("h2", { textContent: "Kampüs Özeti" }),
            NN.grafik.halka(skor, skor === null || skor === undefined ? "veri-yok" : (skor >= 75 ? "iyi" : (skor >= 50 ? "orta" : "zayif"))),
            NN.el("p", { textContent: "En iyi bölge: " + enIyi }),
            liste
          )
        );
      })
      .catch(function (err) {
        if (err && err.name === "AbortError") return;
        _hataKutusuGoster(govde, err);
      });
  }

  document.addEventListener("DOMContentLoaded", function () {
    var icons = { kesfet: "wifi", harita: "konum", olc: "saat", gizlilik: "kalkan" };
    document.querySelectorAll("nav.alt-nav a[data-rota]").forEach(function (link) {
      var label = link.textContent;
      link.textContent = "";
      link.appendChild(NN.ikon(icons[link.getAttribute("data-rota")], 18));
      link.appendChild(NN.el("span", { textContent: label }));
    });
  });
  window.addEventListener("hashchange", render);
  document.addEventListener("DOMContentLoaded", render);
})();
