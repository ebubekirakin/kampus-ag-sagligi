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
    var h = Math.max(opts.yukseklik || 260, 260);
    var left = 58, right = w - 24, top = 24, bottom = h - 54;
    var allVals = [];
    for (var s = 0; s < seriler.length; s += 1) {
      var pts = seriler[s].degerler || [];
      for (var p = 0; p < pts.length; p += 1) {
        if (pts[p] !== null && pts[p] !== undefined && Number.isFinite(Number(pts[p]))) {
          allVals.push(Number(pts[p]));
        }
      }
    }
    if (!allVals.length) {
      return NN.bos ? NN.bos("Grafik için ölçüm yok.") : document.createTextNode("Grafik için ölçüm yok.");
    }
    var peak = Math.max.apply(null, allVals);
    var threshold = typeof opts.esik === "number" && opts.esik > 0 ? opts.esik : null;
    var upper = Math.max(peak, threshold || 0, 1) * 1.1;
    var stepSize = Math.pow(10, Math.floor(Math.log10(upper))) / 10;
    var ymax = threshold && peak > threshold * 3 ? threshold * 3 : Math.ceil(upper / stepSize) * stepSize;
    function yAt(value) { return bottom - Math.max(0, Math.min(ymax, value)) / ymax * (bottom - top); }
    function xAt(index, count) { return count > 1 ? left + index * (right - left) / (count - 1) : left; }
    var svg = svgEl("svg", { viewBox: "0 0 " + w + " " + h, class: "grafik-svg", role: "img", "aria-label": opts.baslik || "Zaman serisi grafiği" });
    svg.appendChild(svgEl("title", {}, opts.baslik || "Zaman serisi grafiği"));
    for (var tick = 0; tick <= 4; tick += 1) {
      var value = ymax * tick / 4, y = yAt(value);
      svg.appendChild(svgEl("line", { x1: left, y1: y, x2: right, y2: y, stroke: "#e2e8f0" }));
      svg.appendChild(svgEl("text", { x: left - 6, y: y + 4, "text-anchor": "end", "font-size": "10", fill: "#475569" }, String(Number(value.toFixed(1))) + (opts.birim ? " " + opts.birim : "")));
    }
    svg.appendChild(svgEl("path", { d: "M" + left + " " + top + " V" + bottom + " H" + right, fill: "none", stroke: "#94a3b8" }));
    var count = (seriler[0].degerler || []).length;
    if (opts.saatlik && count === 24) {
      var hourly = seriler[0].degerler;
      var half = (right - left) / 46;
      for (var hour = 0; hour < count; hour += 1) {
        var hx = xAt(hour, count);
        var start = Math.max(left, hx - half), end = Math.min(right, hx + half);
        if (threshold && hourly[hour] != null && Number(hourly[hour]) > threshold) {
          svg.appendChild(svgEl("rect", { x: start, y: top, width: end - start, height: bottom - top, fill: "#fef3c7" }));
          if (hourly[hour - 1] == null || Number(hourly[hour - 1]) <= threshold) {
            svg.appendChild(svgEl("text", { x: start + 2, y: top + 11, "font-size": "9", fill: "#92400e" }, "Yoğun"));
          }
        }
        if (hourly[hour] == null) {
          var missing = svgEl("circle", { cx: hx, cy: bottom - 3, r: 2, fill: "#64748b" });
          missing.appendChild(svgEl("title", {}, String(hour).padStart(2, "0") + ": veri yok"));
          svg.appendChild(missing);
          if (hour === 0 || hourly[hour - 1] != null) {
            svg.appendChild(svgEl("text", { x: Math.min(hx + 2, right - 36), y: bottom - 9, "font-size": "8", fill: "#475569" }, "veri yok"));
          }
        }
      }
    }
    var labels = opts.xEtiketler || [];
    var indices = opts.saatlik && count === 24 ? [0, 6, 12, 18, 23] : [];
    if (!indices.length && count) {
      for (var t = 0; t < Math.min(count, 5); t += 1) indices.push(Math.round(t * (count - 1) / Math.max(1, Math.min(count, 5) - 1)));
    }
    indices.forEach(function (index) {
      var label = opts.saatlik ? String(index).padStart(2, "0") : String(labels[index] == null ? index + 1 : labels[index]);
      svg.appendChild(svgEl("text", { x: xAt(index, count), y: bottom + 17, "text-anchor": "middle", "font-size": "11", fill: "#475569" }, label));
    });
    if (threshold) {
      var ey = yAt(threshold);
      svg.appendChild(svgEl("line", { x1: left, y1: ey, x2: right, y2: ey, stroke: "#b91c1c", "stroke-dasharray": "4 4" }));
      svg.appendChild(svgEl("text", { x: right - 3, y: Math.max(top + 11, ey - 4), "text-anchor": "end", "font-size": "10", fill: "#991b1b" }, "Yoğun eşik: " + threshold + " " + (opts.birim || "")));
    }

    var colors = ["#0f766e", "#4338ca", "#b91c1c"];
    if (opts.tepeEtiketi && count) {
      var first = seriler[0].degerler || [];
      var maxIndex = -1;
      first.forEach(function (v, i) {
        if (v != null && (maxIndex < 0 || Number(v) > Number(first[maxIndex]))) maxIndex = i;
      });
      if (maxIndex >= 0) {
        var px = xAt(maxIndex, count), py = yAt(Number(first[maxIndex]));
        svg.appendChild(svgEl("text", { x: Math.max(left + 4, Math.min(right - 48, px)), y: Math.max(top + 12, py - 8), "font-size": "11", fill: "#0f172a" }, String(first[maxIndex]) + " " + (opts.birim || "")));
      }
    }
    for (var si = 0; si < seriler.length; si += 1) {
      var values = seriler[si].degerler || [];
      var segment = [];
      var color = seriler[si].renk || colors[si % colors.length];
      function flush() {
        if (segment.length > 1) svg.appendChild(svgEl("polyline", { fill: "none", stroke: color, "stroke-width": "2.5", "stroke-dasharray": si % 2 ? "6 4" : "none", points: segment.join(" ") }));
        else if (segment.length === 1) {
          var point = segment[0].split(",");
          svg.appendChild(svgEl("circle", { cx: point[0], cy: point[1], r: "3.5", fill: color }));
        }
        segment = [];
      }
      for (var vi = 0; vi < values.length; vi += 1) {
        if (values[vi] == null || !Number.isFinite(Number(values[vi]))) { flush(); continue; }
        var x = xAt(vi, values.length), actual = Number(values[vi]), py = yAt(actual);
        if (actual > ymax) {
          flush();
          var marker = svgEl("polygon", { points: x + "," + top + " " + (x - 5) + "," + (top + 9) + " " + (x + 5) + "," + (top + 9), fill: color });
          marker.appendChild(svgEl("title", {}, String(actual) + " " + (opts.birim || "")));
          svg.appendChild(marker);
        } else segment.push(x.toFixed(1) + "," + py.toFixed(1));
      }
      flush();
      var lx = left + si * Math.min(160, (right - left) / Math.max(1, seriler.length));
      svg.appendChild(svgEl("rect", { x: lx - 4, y: h - 25, width: Math.min(145, (right - left) / Math.max(1, seriler.length) - 8), height: 22, rx: 4, fill: "#f8fafc", stroke: "#e2e8f0" }));
      svg.appendChild(svgEl("line", { x1: lx, y1: h - 12, x2: lx + 22, y2: h - 12, stroke: color, "stroke-width": "3", "stroke-dasharray": si % 2 ? "6 4" : "none" }));
      svg.appendChild(svgEl("text", { x: lx + 27, y: h - 8, "font-size": "11", fill: "#0f172a" }, seriler[si].etiket || "Seri"));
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
    function floorRank(name) {
      var text = String(name || "").toLocaleLowerCase("tr");
      if (text.indexOf("bodrum") !== -1) return -100;
      if (text.indexOf("zemin") !== -1 || text.indexOf("giriş") !== -1) return 0;
      var number = text.match(/-?\d+/);
      return number ? Number(number[0]) : -1;
    }
    var wrap = NN.el("div", { className: "kampus-plan-grid" });
    for (var i = 0; i < binalar.length; i += 1) {
      var bina = binalar[i];
      var card = NN.el("section", { className: "kart kampus-bina" }, NN.el("h3", { textContent: bina.ad || "Bina" }));
      var katlar = (bina.katlar || []).slice().sort(function (a, b) { return floorRank(b.ad) - floorRank(a.ad); });
      for (var k = 0; k < katlar.length; k += 1) {
        var kat = katlar[k];
        var row = NN.el("section", { className: "kampus-kat" }, NN.el("h4", { textContent: kat.ad || "Kat" }));
        var tiles = NN.el("div", { className: "kampus-karolar" });
        var bolgeler = kat.bolgeler || [];
        for (var b = 0; b < bolgeler.length; b += 1) {
          (function (bolge) {
            var info = NN.durum ? NN.durum(bolge.skor, bolge.durum) : { etiket: "Veri yok", sinif: "rozet veri-yok" };
            var btn = NN.el("button", {
              type: "button",
              className: "kampus-karo " + (info.durum || "veri-yok"),
              onClick: function () {
                if (typeof onSec === "function") onSec(bolge);
              },
            });
            var area = String(bolge.ad || "Bölge").replace(String(bina.ad || ""), "").replace(String(kat.ad || ""), "").trim() || bolge.ad;
            btn.appendChild(NN.el("strong", { className: "kampus-karo-skor", textContent: bolge.skor == null ? "—" : Number(bolge.skor).toFixed(0) }));
            btn.appendChild(NN.el("span", { textContent: info.etiket }));
            btn.appendChild(NN.el("span", { className: "kampus-karo-ad", textContent: area }));
            tiles.appendChild(btn);
          })(bolgeler[b]);
        }
        row.appendChild(tiles);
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
