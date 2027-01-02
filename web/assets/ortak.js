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

  NN.bos = function (mesaj) {
    return el("div", { className: "bos-durum", role: "status", textContent: mesaj || "Gösterilecek veri yok." });
  };

  NN.yukleniyor = function (mesaj) {
    return el("div", { className: "yukleniyor", role: "status", textContent: mesaj || "Yükleniyor..." });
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
