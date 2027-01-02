(function (global) {
  "use strict";
  var NN = global.NN || {};
  var REQUEST_TIMEOUT_MS = 10000;
  var PING_COUNT = 8;
  var DOWNLOAD_KB = 512;
  var UPLOAD_BYTES = 256 * 1024;

  function yerelMi(hostname) {
    return ["127.0.0.1", "localhost", "::1", "[::1]", "0.0.0.0"].indexOf(String(hostname || "").toLowerCase()) !== -1;
  }

  function yerelSayfa() {
    return yerelMi(global.location && global.location.hostname);
  }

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

  function errorMessage(error) {
    var status = error && Number(error.status);
    if (error && error.name === "AbortError") return "Ölçüm iptal edildi.";
    if (status === 408) return "Ölçüm zaman aşımına uğradı.";
    if (status === 404) return "Ölçüm servisi bulunamadı.";
    if (status === 403) return "Bu ağda ölçüm isteği kabul edilmedi.";
    if (status === 422) return "Ölçüm isteği geçersiz.";
    if (status === 429) return "Çok sık ölçüm, biraz bekle";
    if (status >= 500) return "Sunucuda geçici bir hata oluştu.";
    if (status === 0) return "Sunucuya ulaşılamadı.";
    return "Ölçüm sonucu işlenemedi.";
  }

  async function runMeasurements(signal, update) {
    var latencies = [];
    var failed = 0;
    if (update) update(0, null);
    for (var index = 0; index < PING_COUNT; index += 1) {
      var started = performance.now();
      try {
        await request("/api/public/measure/ping", {}, signal, "json");
        latencies.push(performance.now() - started);
      } catch (error) {
        if (error && error.name === "AbortError") throw error;
        if (error && (error.status === 408 || error.status === 429 || error.status >= 500)) throw error;
        failed += 1;
      }
    }
    if (update) update(0, latencies.length > 0);

    if (update) update(1, null);
    var downStart = performance.now();
    var downData = await request("/api/public/measure/down?kb=" + DOWNLOAD_KB, {}, signal, "arrayBuffer");
    var downMs = performance.now() - downStart;
    if (update) update(1, true);

    if (update) update(2, null);
    var uploadBody = new Uint8Array(UPLOAD_BYTES);
    var upStart = performance.now();
    await request("/api/public/measure/up", {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: uploadBody,
    }, signal, "json");
    var upMs = performance.now() - upStart;
    if (update) update(2, true);

    return hesapla(latencies, failed, PING_COUNT, downData.byteLength, downMs, UPLOAD_BYTES, upMs);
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
      if (error && error.name === "TypeError" && error.status == null) error.status = 0;
      throw error;
    } finally {
      clearTimeout(timeoutId);
      if (parentSignal) parentSignal.removeEventListener("abort", abortParent);
    }
  }

  function progressList() {
    var names = ["Gecikme", "İndirme", "Yükleme"];
    var list = NN.el("ol", { className: "olc-adimlar", "aria-label": "Ölçüm adımları" });
    var items = names.map(function (name, index) {
      var item = NN.el("li", { className: "olc-adim" }, NN.grafik.adimHalka(index + 1, "bekliyor"),
        NN.el("span", { textContent: name + " — bekliyor" }));
      list.appendChild(item);
      return item;
    });
    return {
      element: list,
      update: function (index, ok) {
        var state = ok == null ? "aktif" : ok ? "tamam" : "hata";
        items[index].className = "olc-adim " + state;
        while (items[index].firstChild) items[index].removeChild(items[index].firstChild);
        items[index].appendChild(NN.grafik.adimHalka(index + 1, state));
        items[index].appendChild(NN.el("span", { textContent: names[index] + (state === "aktif" ? " — ölçülüyor" : ok ? " — tamamlandı" : " — ölçüm alınamadı") }));
      },
    };
  }

  function resultView(root, result, zone, savedMessage, onAgain) {
    clear(root);
    var local = yerelSayfa();
    root.appendChild(NN.el("h2", { textContent: local ? "Yerel test sonucu (gerçek ağ ölçümü değildir)" : "Ölçüm sonucu" }));
    var bars = [
      ["Gecikme (sunucuya)", result.rtt_ms, "ms", 500],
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
    });
    var barBox = NN.el("div", { className: "olc-sonuc-cubuklar" });
    bars.forEach(function (bar) { barBox.appendChild(bar); });
    root.appendChild(NN.el("section", { className: "kart olc-sonuc" },
      NN.el("div", { className: "olc-gecikme-halka", role: "img", "aria-label": "Sunucuya gecikme " + (result.rtt_ms == null ? "alınamadı" : result.rtt_ms.toFixed(1) + " milisaniye") },
        NN.el("strong", { textContent: result.rtt_ms == null ? "—" : result.rtt_ms.toFixed(1) }),
        NN.el("span", { textContent: "ms sunucuya gecikme" })
      ),
      barBox,
      NN.grafik && NN.grafik.gecikmeSkalasi ? NN.grafik.gecikmeSkalasi(result.rtt_ms) : null
    ));
    var comparison = zone && zone.medyan_gecikme_ms != null
      ? "Bölge ortalaması " + Number(zone.medyan_gecikme_ms).toFixed(1) + " ms"
      : "Karşılaştırma için veri yok";
    if (zone && zone.medyan_indirme_mbps != null) {
      comparison += " · Bölge medyan indirme hızı " + Number(zone.medyan_indirme_mbps).toFixed(1) + " Mbps";
    }
    if (!local) root.appendChild(NN.el("p", { className: "kart", textContent: comparison }));
    root.appendChild(NN.el("p", { className: "olc-sonuc-mesaj", role: "status", textContent: savedMessage }));
    root.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Bu ölçüm yalnızca bu sunucuyla aranızdaki bağlantıyı ölçer; internet hızı değildir." }));
    var actions = NN.el("div", { className: "satir-sar" });
    actions.appendChild(NN.el("button", { className: "dugme-ikincil", type: "button", textContent: "Tekrar ölç", onClick: onAgain }));
    actions.appendChild(NN.el("a", { className: "dugme-ikincil", href: "#/kesfet", textContent: "Keşfet'e dön" }));
    root.appendChild(actions);
  }

  function showError(root, error, result, onAgain) {
    clear(root);
    var knownStatus = error && (error.status === 0 || error.status === 403 || error.status === 404 || error.status === 408 || error.status === 422 || error.status === 429 || error.status >= 500);
    var message = errorMessage(error);
    if (result) {
      root.appendChild(NN.el("h2", { textContent: "Ölçüm sonucu" }));
      root.appendChild(NN.el("p", { className: "kart", textContent:
        "Gecikme: " + (result.rtt_ms == null ? "ölçülemedi" : result.rtt_ms.toFixed(1) + " ms") +
        " · İndirme: " + (result.down_mbps == null ? "ölçülemedi" : result.down_mbps.toFixed(1) + " Mbps") +
        " · Yükleme: " + (result.up_mbps == null ? "ölçülemedi" : result.up_mbps.toFixed(1) + " Mbps") }));
    }
    root.appendChild(NN.bos(message));
    if (!knownStatus && error && error.name !== "AbortError") {
      var detail = NN.el("details");
      detail.appendChild(NN.el("summary", { textContent: "Ayrıntı" }));
      var safeMessage = String(error.message || "Bilinmeyen hata").replace(/https?:\/\/\S+|[A-Za-z]:\\\S+/g, "[gizlendi]").slice(0, 120);
      detail.appendChild(NN.el("p", { textContent: String(error.name || "Error") + ": " + safeMessage }));
      root.appendChild(detail);
    }
    root.appendChild(NN.el("button", { className: "dugme-ikincil", type: "button", textContent: "Tekrar ölç", onClick: onAgain }));
  }

  function render(root, routeSignal) {
    clear(root);
    // Aynı bilgisayarda tarayıcı-sunucu testi gerçek ağ hızını göstermez.
    if (yerelSayfa()) {
      root.appendChild(NN.el("h2", { textContent: "Gerçek bağlantı ölçümü" }));
      if (NN.canliOnizleme) root.appendChild(NN.canliOnizleme(routeSignal));
      return;
    }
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
      var local = yerelSayfa();
      root.appendChild(NN.el("h2", { textContent: "Bağlantını ölç" }));
      var zoneSelect = NN.el("select", { "aria-label": "Ölçüm bölgesi" });
      zones.forEach(function (zone) {
        zoneSelect.appendChild(NN.el("option", { value: zone.slug, textContent: zone.ad }));
      });
      if (previousSlug) zoneSelect.value = previousSlug;
      var zoneField = NN.el("label", { className: "olc-alan", textContent: "Bulunduğun bölge" });
      zoneField.appendChild(zoneSelect);
      root.appendChild(zoneField);

      var consent = NN.el("input", { type: "checkbox", disabled: local });
      var consentLabel = NN.el("label", { className: "olc-onay" }, consent, NN.el("span", { textContent: "Ölçümün anonim olarak kaydedilmesini kabul ediyorum" }));
      root.appendChild(consentLabel);
      root.appendChild(NN.el("p", { className: "ikincil-not", textContent: "İşaretlemezsen ölçüm yine yapılır ama kaydedilmez." }));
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
        var result = null;
        try {
          result = await runMeasurements(controller.signal, steps.update);
          var zone = zones.find(function (item) { return item.slug === zoneSelect.value; }) || null;
          var message = local ? "Yerel test tamamlandı. Sonuç kaydedilmedi." : "Ölçümün kaydedilmedi.";
          if (!local && consent.checked && (result.rtt_ms != null || result.down_mbps != null || result.up_mbps != null)) {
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
          showError(root, error, result, function () { showForm(zones, zoneSelect.value); });
        } finally {
          if (routeSignal) routeSignal.removeEventListener("abort", handleRouteAbort);
        }
      });
    }
  }

  NN.olc = { hesapla: hesapla, yerelMi: yerelMi, runMeasurements: runMeasurements, errorMessage: errorMessage, renderResult: resultView, render: render };
  global.NN = NN;
})(typeof window !== "undefined" ? window : globalThis);
