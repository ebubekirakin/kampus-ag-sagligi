(function (global) {
  "use strict";

  var NN = global.NN || {};
  // Saatlik gecikme gösteriminde yönetici ve öğrenci aynı sınırları kullanır.
  NN.saatEsikleri = { rahat: 50, yogun: 150 };
  NN.saatBandi = function (value) {
    if (value == null || !Number.isFinite(Number(value))) return "veri-yok";
    if (Number(value) < NN.saatEsikleri.rahat) return "rahat";
    return Number(value) <= NN.saatEsikleri.yogun ? "orta" : "yogun";
  };
  NN.csrf = NN.csrf || "";

  function el(tag, ozellikler) {
    var node = document.createElement(tag);
    var attrs = ozellikler || {};
    var keys = Object.keys(attrs);
    for (var i = 0; i < keys.length; i += 1) {
      var key = keys[i];
      var val = attrs[key];
      if (val === null || val === undefined || val === false) {
        continue;
      }
      if (key === "className") {
        node.className = String(val);
      } else if (key === "textContent") {
        node.textContent = String(val);
      } else if (key === "onClick" && typeof val === "function") {
        node.addEventListener("click", val);
      } else {
        node.setAttribute(key, String(val));
      }
    }
    for (var j = 2; j < arguments.length; j += 1) {
      var child = arguments[j];
      if (child === null || child === undefined) {
        continue;
      }
      if (typeof child === "string" || typeof child === "number") {
        node.appendChild(document.createTextNode(String(child)));
      } else {
        node.appendChild(child);
      }
    }
    return node;
  }

  function _errorMessage(status) {
    if (status === 401) {
      return "Oturum gerekli veya süresi dolmuş.";
    }
    if (status === 403) {
      return "Bu işlem için yetki veya doğrulama başarısız.";
    }
    if (status === 429) {
      return "Çok fazla istek gönderildi. Lütfen kısa süre sonra tekrar deneyin.";
    }
    if (status >= 500) {
      return "Sunucu geçici olarak yanıt veremiyor.";
    }
    return "İstek tamamlanamadı (" + status + ").";
  }

  function _request(method, url, body, options) {
    var opts = options || {};
    var headers = {};
    var upper = method.toUpperCase();
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    if ((upper === "POST" || upper === "PATCH" || upper === "DELETE") && NN.csrf) {
      headers["X-CSRF-Token"] = NN.csrf;
    }
    return fetch(url, {
      method: upper,
      credentials: "same-origin",
      headers: headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: opts.signal,
    })
      .catch(function () {
        if (opts.signal && opts.signal.aborted) throw new DOMException("İstek iptal edildi.", "AbortError");
        var err = new Error("Sunucuya bağlanılamadı.");
        err.status = 0;
        throw err;
      })
      .then(function (resp) {
        return resp
          .json()
          .catch(function () {
            return {};
          })
          .then(function (data) {
            if (!resp.ok) {
              var err = new Error(data.detail || _errorMessage(resp.status));
              err.status = resp.status;
              if (resp.status === 401 && typeof NN.api.on401 === "function") NN.api.on401();
              throw err;
            }
            return data;
          });
      });
  }

  NN.el = el;
  NN.api = {
    on401: null,
    get: function (url, options) {
      return _request("GET", url, undefined, options);
    },
    post: function (url, body, options) {
      return _request("POST", url, body, options);
    },
    patch: function (url, body, options) {
      return _request("PATCH", url, body, options);
    },
  };

  NN.bicim = {
    sayi: function (deger, ondalik) {
      if (deger === null || deger === undefined || Number.isNaN(Number(deger))) {
        return "Veri yok";
      }
      var d = typeof ondalik === "number" ? ondalik : 1;
      return Number(deger).toFixed(d);
    },
    ms: function (deger) {
      if (deger === null || deger === undefined || Number.isNaN(Number(deger))) {
        return "Veri yok";
      }
      return Number(deger).toFixed(1) + " ms";
    },
    mbps: function (deger) {
      if (deger === null || deger === undefined || Number.isNaN(Number(deger))) {
        return "Veri yok";
      }
      return Number(deger).toFixed(1) + " Mbps";
    },
    dbm: function (deger) {
      if (deger === null || deger === undefined || Number.isNaN(Number(deger))) {
        return "Veri yok";
      }
      return Number(deger).toFixed(0) + " dBm";
    },
    yuzde: function (deger) {
      if (deger === null || deger === undefined || Number.isNaN(Number(deger))) {
        return "Veri yok";
      }
      return "%" + Number(deger).toFixed(1);
    },
    saatAraligi: function (baslangicSaat, bitisSaat) {
      var s1 = String(baslangicSaat).padStart(2, "0") + ":00";
      var s2 = String(bitisSaat).padStart(2, "0") + ":00";
      return s1 + "-" + s2;
    },
    tarih: function (isoMetin) {
      if (!isoMetin) {
        return "Veri yok";
      }
      var m = String(isoMetin).match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2})/);
      if (m) {
        return m[1] + " saat " + m[2] + ":00";
      }
      return String(isoMetin);
    },
  };

  var DURUM_ETIKETLERI = {
    iyi: { durum: "iyi", etiket: "İyi", sinif: "rozet iyi" },
    orta: { durum: "orta", etiket: "Orta", sinif: "rozet orta" },
    zayif: { durum: "zayif", etiket: "Zayıf", sinif: "rozet zayif" },
    "veri-yok": { durum: "veri-yok", etiket: "Veri yok", sinif: "rozet veri-yok" },
  };

  NN.durum = function (skor, apiDurum) {
    if (apiDurum && DURUM_ETIKETLERI[apiDurum]) {
      return DURUM_ETIKETLERI[apiDurum];
    }
    if (skor === null || skor === undefined || Number.isNaN(Number(skor))) {
      return DURUM_ETIKETLERI["veri-yok"];
    }
    return DURUM_ETIKETLERI["veri-yok"];
  };

  var iconPaths = {
    wifi: ["M2 8a16 16 0 0 1 20 0", "M5 12a11 11 0 0 1 14 0", "M8.5 16a5.5 5.5 0 0 1 7 0", "M12 20h.01"],
    konum: ["M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0Z", "M15 10a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z"],
    uyari: ["M12 3 2 20h20L12 3Z", "M12 9v5", "M12 17h.01"],
    saat: ["M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z", "M12 6v6l4 3"],
    bina: ["M4 21V5h12v16", "M16 10h4v11", "M2 21h20", "M8 9h4M8 13h4M9 21v-4h3v4"],
    kalkan: ["M12 2 3 6v6c0 5 4 8 9 10 5-2 9-5 9-10V6l-9-4Z", "M8 12l3 3 5-6"],
    cikis: ["M10 4H4v16h6", "M14 8l4 4-4 4", "M8 12h10"],
    liste: ["M8 6h13M8 12h13M8 18h13", "M3 6h1M3 12h1M3 18h1"],
    grafik: ["M3 20h18M5 16l5-6 4 3 6-9", "M16 4h4v4"]
  };
  NN.ikon = function (name, size) {
    var ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg");
    var attrs = { viewBox: "0 0 24 24", width: size || 20, height: size || 20, fill: "none", stroke: "currentColor", "stroke-width": 1.8, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", class: "nn-ikon" };
    Object.keys(attrs).forEach(function (key) { svg.setAttribute(key, String(attrs[key])); });
    (iconPaths[name] || iconPaths.liste).forEach(function (path) {
      var node = document.createElementNS(ns, "path"); node.setAttribute("d", path); svg.appendChild(node);
    });
    return svg;
  };
  NN.binaSiluet = function () {
    var ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 200 100"); svg.setAttribute("class", "hero-siluet"); svg.setAttribute("aria-hidden", "true");
    var path = document.createElementNS(ns, "path");
    path.setAttribute("d", "M0 100V65h25V42h24v58h12V22h37v78h12V50h28V32h28v68h12V62h22v38Z");
    path.setAttribute("fill", "currentColor"); svg.appendChild(path); return svg;
  };
  NN.bos = function (mesaj) {
    var text = mesaj || "Gösterilecek veri yok.";
    var icon = /rapor/i.test(text) ? "liste" : /bölge/i.test(text) ? "konum" : "grafik";
    return el("div", { className: "bos-durum", role: "status" }, NN.ikon(icon, 28), el("span", { textContent: text }));
  };

  NN.iskelet = function (type, message) {
    var kind = ["kart", "liste", "grafik"].indexOf(type) >= 0 ? type : "kart";
    var shape = el("div", { className: "iskelet-sekil " + kind, "aria-hidden": "true" });
    for (var i = 0; i < 3; i += 1) shape.appendChild(el("span", { className: "iskelet-cizgi" }));
    return el("div", { className: "yukleniyor", role: "status" }, shape, el("span", { textContent: message || "Yükleniyor..." }));
  };
  NN.yukleniyor = function (mesaj) {
    var type = /grafik|trend|saat/i.test(mesaj || "") ? "grafik" : /liste|bölgeler/i.test(mesaj || "") ? "liste" : "kart";
    return NN.iskelet(type, mesaj);
  };

  // Sunucunun bir dakikalık önbelleğinden sonra görünümü yenile.
  NN.canliYenile = function (element, update, signal) {
    function schedule() {
      if (!element.isConnected || (signal && signal.aborted)) return;
      window.setTimeout(function () {
        if (!element.isConnected || (signal && signal.aborted)) return;
        var focused = element.contains(document.activeElement) && document.activeElement.matches(":focus-visible");
        if (document.hidden || !element.getClientRects().length || focused) { schedule(); return; }
        Promise.resolve().then(update).catch(function () {}).finally(schedule);
      }, 65000);
    }
    schedule();
  };

  NN.hata = function (mesaj, tekrarDene) {
    var children = [el("p", { textContent: mesaj || "Bir hata oluştu." })];
    if (typeof tekrarDene === "function") {
      children.push(el("button", { type: "button", className: "dugme-ikincil", textContent: "Tekrar dene", onClick: tekrarDene }));
    }
    return el("div", { className: "hata-kutusu", role: "alert" }, children[0], children[1]);
  };

  global.NN = NN;
})(typeof window !== "undefined" ? window : globalThis);
