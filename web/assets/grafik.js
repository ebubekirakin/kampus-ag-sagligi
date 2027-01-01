(function (global) {
  "use strict";

  var NN = global.NN || {};
  var SVG_NS = "http://www.w3.org/2000/svg";

  function svgEl(tag, attrs, text) {
    var node = document.createElementNS(SVG_NS, tag);
    var obj = attrs || {};
    var keys = Object.keys(obj);
    for (var i = 0; i < keys.length; i += 1) {
      node.setAttribute(keys[i], String(obj[keys[i]]));
    }
    if (text !== undefined && text !== null) {
      node.textContent = String(text);
    }
    return node;
  }

  function statusColor(durum) {
    if (durum === "iyi") return "#166534";
    if (durum === "orta") return "#92400e";
    if (durum === "zayif") return "#991b1b";
    return "#334155";
  }

  function halka(skor, durum) {
    var info = NN.durum ? NN.durum(skor, durum) : { durum: durum || "veri-yok", etiket: "Veri yok" };
    var val = skor === null || skor === undefined || Number.isNaN(Number(skor)) ? null : Math.max(0, Math.min(100, Number(skor)));
    var r = 42;
    var c = 2 * Math.PI * r;
    var offset = val === null ? c : c * (1 - val / 100);
    var svg = svgEl("svg", {
      viewBox: "0 0 120 120",
      width: "120",
      height: "120",
      role: "img",
      "aria-label": "Skor " + (val === null ? "Veri yok" : val.toFixed(1)) + " — " + info.etiket,
    });
    svg.appendChild(svgEl("title", {}, "Skor: " + (val === null ? "Veri yok" : val.toFixed(1)) + " (" + info.etiket + ")"));
    svg.appendChild(svgEl("circle", { cx: "60", cy: "60", r: r, fill: "none", stroke: "#e2e8f0", "stroke-width": "10" }));
    svg.appendChild(svgEl("circle", {
      cx: "60",
      cy: "60",
      r: r,
      fill: "none",
      stroke: statusColor(info.durum),
      "stroke-width": "10",
      "stroke-dasharray": c.toFixed(1),
      "stroke-dashoffset": offset.toFixed(1),
      transform: "rotate(-90 60 60)",
    }));
    svg.appendChild(svgEl("text", { x: "60", y: "58", "text-anchor": "middle", "font-size": "20", "font-weight": "700", fill: "#0f172a" }, val === null ? "—" : val.toFixed(0)));
    svg.appendChild(svgEl("text", { x: "60", y: "78", "text-anchor": "middle", "font-size": "12", fill: statusColor(info.durum) }, info.etiket));
    return svg;
  }

  function cizgi(seriler, secenekler) {
    if (!seriler || !seriler.length) {
      return NN.bos ? NN.bos("Grafik için veri yok.") : document.createTextNode("Grafik için veri yok.");
    }
    var opts = secenekler || {};
    var w = opts.genislik || 560;
    var h = opts.yukseklik || 220;
    var pad = 36;
    var allVals = [];
    for (var s = 0; s < seriler.length; s += 1) {
      var pts = seriler[s].degerler || [];
      for (var p = 0; p < pts.length; p += 1) {
        if (pts[p] !== null && pts[p] !== undefined) {
          allVals.push(Number(pts[p]));
        }
      }
    }
    if (!allVals.length) {
      return NN.bos ? NN.bos("Grafik için ölçüm yok.") : document.createTextNode("Grafik için ölçüm yok.");
    }
    var ymax = opts.ymax || Math.max.apply(null, allVals) || 1;
    var svg = svgEl("svg", { viewBox: "0 0 " + w + " " + h, class: "grafik-svg", role: "img", "aria-label": opts.baslik || "Zaman serisi grafiği" });
    svg.appendChild(svgEl("title", {}, opts.baslik || "Zaman serisi grafiği"));
    svg.appendChild(svgEl("path", { d: "M" + pad + " 16 V" + (h - pad) + " H" + (w - 16), fill: "none", stroke: "#94a3b8" }));

    if (typeof opts.esik === "number") {
      var ey = h - pad - ((opts.esik / ymax) * (h - pad - 20));
      svg.appendChild(svgEl("line", { x1: pad, y1: ey.toFixed(1), x2: w - 16, y2: ey.toFixed(1), stroke: "#b91c1c", "stroke-dasharray": "4 4" }));
    }

    var colors = ["#0f766e", "#4338ca", "#b91c1c"];
    for (var si = 0; si < seriler.length; si += 1) {
      var values = seriler[si].degerler || [];
      var coords = [];
      var step = values.length > 1 ? (w - pad - 24) / (values.length - 1) : 0;
      for (var vi = 0; vi < values.length; vi += 1) {
        if (values[vi] === null || values[vi] === undefined) continue;
        var x = pad + vi * step;
        var y = h - pad - ((Number(values[vi]) / ymax) * (h - pad - 20));
        coords.push(x.toFixed(1) + "," + y.toFixed(1));
      }
      if (coords.length > 1) {
        svg.appendChild(svgEl("polyline", {
          fill: "none",
          stroke: seriler[si].renk || colors[si % colors.length],
          "stroke-width": "2.5",
          "stroke-dasharray": si % 2 === 1 ? "6 4" : "",
          points: coords.join(" "),
        }));
      }
    }
    return svg;
  }

  function cubuk(ogeler, secenekler) {
    if (!ogeler || !ogeler.length) {
      return NN.bos ? NN.bos("Çubuk grafik için veri yok.") : document.createTextNode("Çubuk grafik için veri yok.");
    }
    var opts = secenekler || {};
    var w = 520;
    var h = 40 + ogeler.length * 32;
    var maxVal = Math.max.apply(null, ogeler.map(function (o) { return Number(o.deger || 0); })) || 1;
    var svg = svgEl("svg", { viewBox: "0 0 " + w + " " + h, class: "grafik-svg", role: "img", "aria-label": opts.baslik || "Çubuk grafik" });
    svg.appendChild(svgEl("title", {}, opts.baslik || "Çubuk grafik"));
    for (var i = 0; i < ogeler.length; i += 1) {
      var item = ogeler[i];
      var y = 16 + i * 32;
      if (item.deger === null || item.deger === undefined) {
        svg.appendChild(svgEl("rect", { x: "180", y: y, width: "240", height: "20", rx: "4", fill: "#f1f5f9", stroke: "#64748b", "stroke-dasharray": "4 3" }));
        svg.appendChild(svgEl("title", {}, "Veri yok"));
        svg.appendChild(svgEl("text", { x: "188", y: y + 15, "font-size": "12", fill: "#475569" }, "Veri yok"));
        continue;
      }
      var bw = Math.max(2, (Number(item.deger || 0) / maxVal) * 240);
      svg.appendChild(svgEl("text", { x: "8", y: y + 15, "font-size": "12", fill: "#0f172a" }, item.etiket));
      svg.appendChild(svgEl("rect", { x: "180", y: y, width: bw.toFixed(1), height: "20", rx: "4", fill: statusColor(item.durum) }));
      svg.appendChild(svgEl("text", { x: (188 + bw).toFixed(1), y: y + 15, "font-size": "12", fill: "#0f172a" }, String(item.deger) + (item.birim ? " " + item.birim : "")));
    }
    return svg;
  }

  function isiTablosu(satirlar, sutunlar, degerler) {
    if (!satirlar || !satirlar.length) {
      return NN.bos ? NN.bos("Isı tablosu için veri yok.") : document.createTextNode("Isı tablosu için veri yok.");
    }
    var table = NN.el("table", { className: "tablo" });
    var thead = NN.el("thead");
    var headRow = NN.el("tr", {}, NN.el("th", { textContent: "Bölge" }));
    for (var c = 0; c < sutunlar.length; c += 1) {
      headRow.appendChild(NN.el("th", { textContent: sutunlar[c] }));
    }
    thead.appendChild(headRow);
    table.appendChild(thead);

    var tbody = NN.el("tbody");
    for (var r = 0; r < satirlar.length; r += 1) {
      var tr = NN.el("tr", {}, NN.el("th", { scope: "row", textContent: satirlar[r] }));
      var rowVals = degerler[r] || [];
      for (var j = 0; j < sutunlar.length; j += 1) {
        var v = rowVals[j];
        var cls = "isi veri-yok";
        var label = "Veri yok";
        if (v !== null && v !== undefined) {
          if (v <= 40) { cls = "isi iyi"; label = "İyi"; }
          else if (v <= 80) { cls = "isi orta"; label = "Orta"; }
          else { cls = "isi zayif"; label = "Zayıf"; }
        }
        tr.appendChild(NN.el("td", {}, NN.el("span", { className: cls, textContent: v === null || v === undefined ? label : String(v) + " (" + label + ")" })));
      }
      tbody.appendChild(tr);
    }
    table.appendChild(tbody);
    return table;
  }

  function kampusPlani(binalar, onSec) {
    if (!binalar || !binalar.length) {
      return NN.bos ? NN.bos("Kampüs planı için bölge yok.") : document.createTextNode("Kampüs planı için bölge yok.");
    }
    var wrap = NN.el("div", { className: "izgara" });
    for (var i = 0; i < binalar.length; i += 1) {
      var bina = binalar[i];
      var card = NN.el("section", { className: "kart yigin" }, NN.el("h3", { textContent: bina.bina }));
      var katlar = bina.katlar || [];
      for (var k = 0; k < katlar.length; k += 1) {
        var kat = katlar[k];
        var row = NN.el("div", { className: "satir-sar" }, NN.el("span", { className: "ikincil-not", textContent: kat.kat }));
        var bolgeler = kat.bolgeler || [];
        for (var b = 0; b < bolgeler.length; b += 1) {
          (function (bolge) {
            var info = NN.durum ? NN.durum(bolge.skor, bolge.durum) : { etiket: "Veri yok", sinif: "rozet veri-yok" };
            var btn = NN.el("button", {
              type: "button",
              className: info.sinif,
              textContent: bolge.ad + " (" + info.etiket + ")",
              onClick: function () {
                if (typeof onSec === "function") onSec(bolge);
              },
            });
            row.appendChild(btn);
          })(bolgeler[b]);
        }
        card.appendChild(row);
      }
      wrap.appendChild(card);
    }
    return wrap;
  }

  NN.grafik = {
    halka: halka,
    cizgi: cizgi,
    cubuk: cubuk,
    isiTablosu: isiTablosu,
    kampusPlani: kampusPlani,
  };
  global.NN = NN;
})(typeof window !== "undefined" ? window : globalThis);
