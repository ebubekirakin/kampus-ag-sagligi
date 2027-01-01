(function (global) {
  "use strict";
  var NN = global.NN || {};
  var REQUEST_TIMEOUT_MS = 10000;
  var PING_COUNT = 8;
  var DOWNLOAD_KB = 512;
  var UPLOAD_BYTES = 256 * 1024;

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function median(values) {
    var sorted = (values || []).filter(function (value) {
      return typeof value === "number" && Number.isFinite(value);
    }).slice().sort(function (a, b) { return a - b; });
    if (!sorted.length) return null;
    var middle = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
  }

  function hesapla(latencies, failedPings, pingCount, downBytes, downMs, upBytes, upMs) {
    function speed(bytes, milliseconds) {
      if (!Number.isFinite(bytes) || !Number.isFinite(milliseconds) || milliseconds <= 0) return null;
      return bytes * 8 / (milliseconds * 1000);
    }
    return {
      rtt_ms: median(latencies),
      loss_pct: pingCount > 0 ? failedPings * 100 / pingCount : null,
      down_mbps: speed(downBytes, downMs),
      up_mbps: speed(upBytes, upMs),
    };
  }

  async function request(url, options, parentSignal, bodyType) {
    var controller = new AbortController();
    var timedOut = false;
    var timeoutId = setTimeout(function () { timedOut = true; controller.abort(); }, REQUEST_TIMEOUT_MS);
    var abortParent = function () { controller.abort(); };
    if (parentSignal) {
      if (parentSignal.aborted) controller.abort();
      else parentSignal.addEventListener("abort", abortParent, { once: true });
    }
    try {
      var response = await fetch(url, Object.assign({
        credentials: "same-origin",
        cache: "no-store",
        redirect: "error",
        signal: controller.signal,
      }, options || {}));
      if (!response.ok) {
        var error = new Error("İstek başarısız.");
        error.status = response.status;
        throw error;
      }
      if (bodyType === "arrayBuffer") return await response.arrayBuffer();
      if (bodyType === "json") return await response.json();
      return response;
    } catch (error) {
      if (timedOut) {
        var timeoutError = new Error("İstek zaman aşımına uğradı.");
        timeoutError.status = 408;
        throw timeoutError;
      }
      throw error;
    } finally {
      clearTimeout(timeoutId);
      if (parentSignal) parentSignal.removeEventListener("abort", abortParent);
    }
  }

  function progressList() {
    var names = ["Gecikme", "İndirme", "Yükleme"];
    var list = NN.el("ol", { className: "olc-adimlar", "aria-label": "Ölçüm adımları" });
    var items = names.map(function (name) {
      var item = NN.el("li", { className: "olc-adim", textContent: name + " — bekliyor" });
      list.appendChild(item);
      return item;
    });
    return {
      element: list,
      update: function (index, ok) {
        items[index].className = ok ? "olc-adim tamam" : "olc-adim hata";
        items[index].textContent = (ok ? "✓ " : "! ") + names[index] + (ok ? " — tamamlandı" : " — ölçüm alınamadı");
      },
    };
  }

  function resultView(root, result, zone, savedMessage, onAgain) {
    clear(root);
    root.appendChild(NN.el("h2", { textContent: "Ölçüm sonucu" }));
    root.appendChild(NN.el("section", { className: "kart olc-sonuc" },
      NN.el("div", { className: "olc-gecikme-halka", role: "img", "aria-label": "Gecikme " + (result.rtt_ms == null ? "alınamadı" : result.rtt_ms.toFixed(1) + " milisaniye") },
        NN.el("strong", { textContent: result.rtt_ms == null ? "—" : result.rtt_ms.toFixed(1) }),
        NN.el("span", { textContent: "ms gecikme" })
      ),
      NN.el("div", { className: "olc-sonuc-cubuklar" }, [
        ["Gecikme", result.rtt_ms, "ms", 500],
        ["İndirme", result.down_mbps, "Mbps", 100],
        ["Yükleme", result.up_mbps, "Mbps", 100],
      ].map(function (item) {
        var value = item[1];
        var row = NN.el("div", { className: "olc-sonuc-satir" },
          NN.el("div", { className: "satir-sar" },
            NN.el("strong", { textContent: item[0] }),
            NN.el("span", { textContent: value == null ? "Ölçülemedi" : value.toFixed(1) + " " + item[2] })
          ));
        if (value == null) row.appendChild(NN.el("span", { className: "ikincil-not", textContent: "Veri yok" }));
        else row.appendChild(NN.el("progress", { className: "olc-sonuc-cubuk", max: String(item[3]), value: String(Math.max(0, Math.min(item[3], value))), "aria-label": item[0] }));
        return row;
      }))
    ));
    var comparison = zone && zone.medyan_gecikme_ms != null
      ? "Bölge ortalaması " + Number(zone.medyan_gecikme_ms).toFixed(1) + " ms"
      : "Karşılaştırma için veri yok";
    if (zone && zone.medyan_indirme_mbps != null) {
      comparison += " · Bölge medyan indirme hızı " + Number(zone.medyan_indirme_mbps).toFixed(1) + " Mbps";
    }
    root.appendChild(NN.el("p", { className: "kart", textContent: comparison }));
    root.appendChild(NN.el("p", { className: "olc-sonuc-mesaj", role: "status", textContent: savedMessage }));
    var actions = NN.el("div", { className: "satir-sar" });
    actions.appendChild(NN.el("button", { className: "dugme-ikincil", type: "button", textContent: "Tekrar ölç", onClick: onAgain }));
    actions.appendChild(NN.el("a", { className: "dugme-ikincil", href: "#/kesfet", textContent: "Keşfet'e dön" }));
    root.appendChild(actions);
  }

  function render(root, routeSignal) {
    clear(root);
    root.appendChild(NN.el("h2", { textContent: "Bağlantını ölç" }));
    var loading = NN.yukleniyor("Bölgeler yükleniyor…");
    root.appendChild(loading);
    request("/api/public/zones", {}, routeSignal, "json").then(function (zones) {
      clear(root);
      showForm(Array.isArray(zones) ? zones : [], "");
    }).catch(function (error) {
      if (error && error.name === "AbortError") return;
      clear(root);
      root.appendChild(NN.hata(error && error.status === 429 ? "Çok sık ölçüm, biraz bekle" : "Bölgeler yüklenemedi.", function () { render(root, routeSignal); }));
    });

    function showForm(zones, previousSlug) {
      clear(root);
      root.appendChild(NN.el("h2", { textContent: "Bağlantını ölç" }));
      var zoneSelect = NN.el("select", { "aria-label": "Ölçüm bölgesi" });
      zones.forEach(function (zone) {
        zoneSelect.appendChild(NN.el("option", { value: zone.slug, textContent: zone.ad }));
      });
      if (previousSlug) zoneSelect.value = previousSlug;
      var zoneField = NN.el("label", { className: "olc-alan", textContent: "Bulunduğun bölge" });
      zoneField.appendChild(zoneSelect);
      root.appendChild(zoneField);

      var consent = NN.el("input", { type: "checkbox" });
      var consentLabel = NN.el("label", { className: "olc-onay" }, consent, NN.el("span", { textContent: "Ölçümün anonim olarak kaydedilmesini kabul ediyorum" }));
      root.appendChild(consentLabel);
      root.appendChild(NN.el("p", { className: "kart olc-aciklama", textContent: "Bu ölçüm tarayıcından sunucuya gecikme ve hızı ölçer. Sinyal gücü ve modem bilgisi tarayıcıdan alınamaz." }));
      var status = NN.el("p", { role: "status", className: "olc-sonuc-mesaj" });
      root.appendChild(status);
      var start = NN.el("button", { className: "dugme", type: "button", textContent: "Ölçümü başlat", disabled: zones.length === 0 });
      root.appendChild(start);
      if (!zones.length) root.appendChild(NN.bos("Ölçüm için tanımlı bölge yok."));

      start.addEventListener("click", async function () {
        if (zones.length === 0) return;
        start.disabled = true;
        clear(root);
        root.appendChild(NN.el("h2", { textContent: "Ölçüm yapılıyor" }));
        var steps = progressList();
        root.appendChild(steps.element);
        var cancel = NN.el("button", { className: "dugme-ikincil", type: "button", textContent: "İptal" });
        root.appendChild(cancel);
        var controller = new AbortController();
        var handleRouteAbort = function () { controller.abort(); };
        if (routeSignal) {
          if (routeSignal.aborted) controller.abort();
          else routeSignal.addEventListener("abort", handleRouteAbort, { once: true });
        }
        cancel.addEventListener("click", function () { controller.abort(); });
        var latencies = [];
        var failed = 0;
        var rateLimited = false;
        var downBytes = null;
        var downMs = null;
        var upBytes = null;
        var upMs = null;
        try {
          for (var index = 0; index < PING_COUNT; index += 1) {
            var started = performance.now();
            try {
              await request("/api/public/measure/ping", {}, controller.signal, "arrayBuffer");
              latencies.push(performance.now() - started);
            } catch (error) {
              if (error && error.name === "AbortError") throw error;
              failed += 1;
              if (error && error.status === 429) { rateLimited = true; break; }
            }
          }
          steps.update(0, latencies.length > 0);
          if (rateLimited) throw Object.assign(new Error("Çok sık ölçüm, biraz bekle"), { status: 429 });

          var downStart = performance.now();
          try {
            var downData = await request("/api/public/measure/down?kb=" + DOWNLOAD_KB, {}, controller.signal, "arrayBuffer");
            downBytes = downData.byteLength;
            downMs = performance.now() - downStart;
          } catch (error) {
            if (error && error.name === "AbortError") throw error;
            if (error && error.status === 429) throw error;
          }
          steps.update(1, downBytes != null);

          var uploadBody = new Uint8Array(UPLOAD_BYTES);
          var upStart = performance.now();
          try {
            await request("/api/public/measure/up", {
              method: "POST",
              headers: { "Content-Type": "application/octet-stream" },
              body: uploadBody,
            }, controller.signal, "json");
            upBytes = UPLOAD_BYTES;
            upMs = performance.now() - upStart;
          } catch (error) {
            if (error && error.name === "AbortError") throw error;
            if (error && error.status === 429) throw error;
          }
          steps.update(2, upBytes != null);
          var result = hesapla(latencies, failed, PING_COUNT, downBytes, downMs, upBytes, upMs);
          var zone = zones.find(function (item) { return item.slug === zoneSelect.value; }) || null;
          var message = "Ölçümün kaydedilmedi.";
          if (consent.checked && (result.rtt_ms != null || result.down_mbps != null || result.up_mbps != null)) {
            try {
              var saved = await request("/api/public/measure/submit", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ zone: zoneSelect.value, rtt_ms: result.rtt_ms, loss_pct: result.loss_pct,
                  down_mbps: result.down_mbps, up_mbps: result.up_mbps, consent: true }),
              }, controller.signal, "json");
              message = saved.kaydedildi && saved.dogrulandi
                ? "Ölçümün kaydedildi, teşekkürler"
                : "Kampüs ağında olduğun doğrulanamadığı için ölçümün kaydedilmedi; sonuç yalnızca sana gösterildi.";
            } catch (error) {
              if (error && error.name === "AbortError") throw error;
              message = error && error.status === 429
                ? "Çok sık ölçüm, biraz bekle"
                : "Ölçüm kaydedilemedi; sonuç yalnızca sana gösterildi.";
            }
          }
          resultView(root, result, zone, message, function () { showForm(zones, zoneSelect.value); });
        } catch (error) {
          clear(root);
          if (error && error.name === "AbortError") {
            root.appendChild(NN.bos("Ölçüm iptal edildi."));
            return;
          }
          root.appendChild(NN.bos(error && error.status === 429 ? "Çok sık ölçüm, biraz bekle" : "Ölçüm tamamlanamadı."));
          root.appendChild(NN.el("button", { className: "dugme-ikincil", type: "button", textContent: "Tekrar ölç", onClick: function () { showForm(zones, zoneSelect.value); } }));
        } finally {
          if (routeSignal) routeSignal.removeEventListener("abort", handleRouteAbort);
        }
      });
    }
  }

  NN.olc = { hesapla: hesapla, render: render };
  global.NN = NN;
})(typeof window !== "undefined" ? window : globalThis);
