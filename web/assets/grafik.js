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
    var left = 58, right = w - (opts.zeminBantlari ? 72 : 24), top = 24, bottom = h - 54;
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
    if (opts.zeminBantlari && NN.saatEsikleri) {
      var limits = NN.saatEsikleri;
      [[0, limits.rahat, "#dcfce7", "Rahat"], [limits.rahat, limits.yogun, "#fef3c7", "Orta"], [limits.yogun, ymax, "#fee2e2", "Yoğun"]].forEach(function (band) {
        var low = Math.min(ymax, band[0]), high = Math.min(ymax, band[1]);
        if (high <= low) return;
        svg.appendChild(svgEl("rect", { x: left, y: yAt(high), width: right - left, height: yAt(low) - yAt(high), fill: band[2] }));
        svg.appendChild(svgEl("text", { x: right + 5, y: (yAt(high) + yAt(low)) / 2 + 4, "font-size": 11, fill: "#334155" }, band[3]));
      });
    }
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
        if (!opts.zeminBantlari && threshold && hourly[hour] != null && Number(hourly[hour]) > threshold) {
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
        if (segment.length > 1) svg.appendChild(svgEl("polyline", { fill: "none", stroke: color, "stroke-width": opts.dogrudan ? "4" : "2.5", "stroke-dasharray": si % 2 ? "6 4" : "none", points: segment.join(" ") }));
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
      if (!opts.dogrudan) {
        var lx = left + si * Math.min(160, (right - left) / Math.max(1, seriler.length));
        svg.appendChild(svgEl("rect", { x: lx - 4, y: h - 25, width: Math.min(145, (right - left) / Math.max(1, seriler.length) - 8), height: 22, rx: 4, fill: "#f8fafc", stroke: "#e2e8f0" }));
        svg.appendChild(svgEl("line", { x1: lx, y1: h - 12, x2: lx + 22, y2: h - 12, stroke: color, "stroke-width": "3", "stroke-dasharray": si % 2 ? "6 4" : "none" }));
        svg.appendChild(svgEl("text", { x: lx + 27, y: h - 8, "font-size": "11", fill: "#0f172a" }, seriler[si].etiket || "Seri"));
      }
    }
    if (opts.dogrudan) {
      function direct(index, value, text, offset, color) {
        var px = xAt(index, count), py = yAt(value), boxWidth = Math.min(right - left, text.length * 6.2 + 12);
        var tx = Math.max(left, Math.min(right - boxWidth, px - boxWidth / 2));
        var ty = Math.max(top + 2, Math.min(bottom - 20, py + offset));
        svg.appendChild(svgEl("rect", { x: tx, y: ty, width: boxWidth, height: 20, rx: 4, fill: "#ffffff", stroke: color }));
        svg.appendChild(svgEl("text", { x: tx + 6, y: ty + 14, "font-size": 10, fill: "#0f172a" }, text));
      }
      if (opts.zeminBantlari && count) {
        var values = seriler[0].degerler || [], points = values.map(function (v, i) { return { v: v, i: i }; }).filter(function (p) { return p.v != null && Number.isFinite(Number(p.v)); });
        if (points.length) {
          var hi = points.reduce(function (a, b) { return Number(a.v) >= Number(b.v) ? a : b; });
          var lo = points.reduce(function (a, b) { return Number(a.v) <= Number(b.v) ? a : b; });
          var highLabel = NN.saatBandi(hi.v) === "yogun" ? saatAraligi(values, hi.i, "yogun") + " yoğun" : "En yüksek";
          direct(hi.i, hi.v, highLabel + ", en kötü " + hi.v + " " + (opts.birim || ""), 4, "#b45309");
          direct(lo.i, lo.v, saatText(lo.i) + " en sakin: " + lo.v + " " + (opts.birim || ""), -24, "#15803d");
        }
      } else if (opts.xEtiketler && seriler.length === 1) {
        var daily = seriler[0].degerler.map(function (v, i) { return { v: v, i: i }; })
          .filter(function (p) { return p.v != null && Number.isFinite(Number(p.v)); });
        if (daily.length) {
          var high = daily.reduce(function (a, b) { return Number(a.v) >= Number(b.v) ? a : b; });
          var low = daily.reduce(function (a, b) { return Number(a.v) <= Number(b.v) ? a : b; });
          direct(high.i, high.v, "En yüksek " + opts.xEtiketler[high.i] + ": " + high.v + " " + (opts.birim || ""), 4, colors[0]);
          if (low.i !== high.i) direct(low.i, low.v, "En düşük " + opts.xEtiketler[low.i] + ": " + low.v + " " + (opts.birim || ""), -24, colors[0]);
        }
      } else {
        seriler.forEach(function (series, index) {
          var values = series.degerler || [], last = values.length - 1;
          while (last >= 0 && values[last] == null) last -= 1;
          if (last >= 0) direct(last, values[last], (series.etiket || "Seri") + ": " + values[last] + " " + (opts.birim || ""), -24 - index * 22, colors[index % colors.length]);
        });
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
      var peakIndex = -1;
      rowVals.forEach(function (value, index) {
        if (value != null && Number.isFinite(Number(value)) && (peakIndex < 0 || Number(value) > Number(rowVals[peakIndex]))) peakIndex = index;
      });
      for (var j = 0; j < sutunlar.length; j += 1) {
        var v = rowVals[j];
        var cls = "isi veri-yok";
        var label = "Veri yok";
        if (v !== null && v !== undefined) {
          var band = NN.saatBandi(v);
          if (band === "rahat") { cls = "isi iyi"; label = "Rahat"; }
          else if (band === "orta") { cls = "isi orta"; label = "Orta"; }
          else { cls = "isi zayif"; label = "Yoğun"; }
        }
        if (j === peakIndex) cls += " en-yogun";
        tr.appendChild(NN.el("td", {}, NN.el("span", { className: cls, textContent: v === null || v === undefined ? label : String(v) + " (" + label + ")" + (j === peakIndex ? " · En yüksek" : "") })));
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

  function saatText(hour) { return String(hour).padStart(2, "0") + ":00"; }

  function saatSinirlari(values, index, band) {
    var start = index, end = index + 1;
    while (start > 0 && NN.saatBandi(values[start - 1]) === band) start -= 1;
    while (end < values.length && NN.saatBandi(values[end]) === band) end += 1;
    return { start: start, end: end };
  }

  function saatAraligi(values, index, band) {
    var range = saatSinirlari(values, index, band);
    return saatText(range.start) + "-" + saatText(range.end);
  }

  function saatSeridiOzeti(values) {
    var valid = (values || []).map(function (value, hour) { return { value: value, hour: hour }; })
      .filter(function (p) { return p.value != null && Number.isFinite(Number(p.value)); });
    if (!valid.length) return "";
    var quiet = valid.reduce(function (a, b) { return Number(a.value) <= Number(b.value) ? a : b; });
    var busy = valid.reduce(function (a, b) { return Number(a.value) >= Number(b.value) ? a : b; });
    var quietBand = NN.saatBandi(quiet.value);
    var calm = quietBand === "rahat" ? saatAraligi(values, quiet.hour, quietBand) : saatText(quiet.hour);
    var text = "En sakin saat " + calm;
    return text + (NN.saatBandi(busy.value) === "yogun"
      ? "; " + saatAraligi(values, busy.hour, "yogun") + " arası yoğun."
      : "; yoğun eşik üzerinde saat yok.");
  }

  function saatSeridi(values, options) {
    var opts = options || {}, data = values || [];
    var width = 720, cell = 28, left = 24, y = 24, height = opts.kucuk ? 32 : 42;
    var prefix = "saat-seridi-" + (++sectionId);
    var svg = svgEl("svg", { viewBox: "0 0 " + width + " 94", class: "saat-seridi-svg", role: "img", "aria-label": "Saatlik medyan gecikme şeridi" });
    var defs = svgEl("defs");
    var hatch = svgEl("pattern", { id: prefix, width: "7", height: "7", patternUnits: "userSpaceOnUse" });
    hatch.appendChild(svgEl("rect", { width: 7, height: 7, fill: "#e2e8f0" }));
    hatch.appendChild(svgEl("path", { d: "M0 7 L7 0", stroke: "#94a3b8" }));
    defs.appendChild(hatch); svg.appendChild(defs);
    var colors = { rahat: "#86efac", orta: "#fcd34d", yogun: "#fca5a5", "veri-yok": "url(#" + prefix + ")" };
    var labels = { rahat: "Rahat", orta: "Orta", yogun: "Yoğun", "veri-yok": "Veri yok" };
    var valid = [];
    for (var hour = 0; hour < 24; hour += 1) {
      var value = data[hour], band = NN.saatBandi(value), x = left + hour * cell;
      var box = svgEl("rect", { x: x + 1, y: y, width: cell - 2, height: height, rx: 3, fill: colors[band], stroke: "#64748b" });
      box.appendChild(svgEl("title", {}, saatText(hour) + ", " + (band === "veri-yok" ? "Veri yok" : value + " ms, " + labels[band])));
      svg.appendChild(box);
      if (band !== "veri-yok") valid.push({ hour: hour, value: Number(value), band: band });
      if (!opts.kucuk && hour % 3 === 0 && band !== "veri-yok") {
        svg.appendChild(svgEl("text", { x: x + cell / 2, y: y + height / 2 + 4, "text-anchor": "middle", "font-size": 10, fill: "#0f172a" }, String(Math.round(Number(value)))));
      }
      if ([0, 6, 12, 18, 23].indexOf(hour) !== -1) {
        svg.appendChild(svgEl("text", { x: x + cell / 2, y: y + height + 16, "text-anchor": "middle", "font-size": 12, fill: "#334155" }, String(hour).padStart(2, "0")));
      }
    }
    if (valid.length) {
      var quiet = valid.reduce(function (a, b) { return a.value <= b.value ? a : b; });
      var quietRange = quiet.band === "rahat" ? saatSinirlari(data, quiet.hour, quiet.band) : { start: quiet.hour, end: quiet.hour + 1 };
      svg.appendChild(svgEl("rect", { x: left + quietRange.start * cell, y: y - 2, width: (quietRange.end - quietRange.start) * cell, height: height + 4, rx: 4, fill: "none", stroke: "#0f172a", "stroke-width": 2, "stroke-dasharray": "4 2" }));
    }
    if (opts.simdi != null && opts.simdi >= 0 && opts.simdi < 24) {
      var nowX = left + opts.simdi * cell + cell / 2;
      svg.appendChild(svgEl("path", { d: "M" + (nowX - 5) + " 17 L" + (nowX + 5) + " 17 L" + nowX + " 23 Z", fill: "#0f172a" }));
      svg.appendChild(svgEl("text", { x: Math.max(42, Math.min(width - 42, nowX)), y: 12, "text-anchor": "middle", "font-size": 11, fill: "#0f172a" }, "Şimdi"));
    }
    var wrap = NN.el("div", { className: "saat-seridi" }, svg);
    wrap.appendChild(NN.el("p", { className: "ikincil-not", textContent: "Rahat < " + NN.saatEsikleri.rahat + " ms · Orta " + NN.saatEsikleri.rahat + "–" + NN.saatEsikleri.yogun + " ms · Yoğun > " + NN.saatEsikleri.yogun + " ms · Taralı: Veri yok · Kesikli çerçeve: en sakin aralık" }));
    var summary = saatSeridiOzeti(data);
    if (summary) wrap.appendChild(NN.el("p", { className: "saat-seridi-ozet", textContent: summary }));
    return wrap;
  }

  function adimHalka(number, state) {
    var svg = svgEl("svg", { viewBox: "0 0 48 48", class: "adim-halka " + state, "aria-hidden": "true" });
    svg.appendChild(svgEl("circle", { cx: 24, cy: 24, r: 19, fill: "none", stroke: "#cbd5e1", "stroke-width": 4 }));
    if (state === "aktif" || state === "tamam") {
      svg.appendChild(svgEl("circle", { cx: 24, cy: 24, r: 19, fill: "none", stroke: state === "tamam" ? "#15803d" : "#0f766e", "stroke-width": 4, "stroke-linecap": "round", "stroke-dasharray": state === "aktif" ? "65 120" : "120 120", class: "adim-halka-cizgi" }));
    }
    svg.appendChild(svgEl("text", { x: 24, y: 29, "text-anchor": "middle", "font-size": 15, "font-weight": 700, fill: "#0f172a" }, state === "tamam" ? "✓" : String(number)));
    return svg;
  }

  function gecikmeSkalasi(value) {
    var bounds = NN.saatEsikleri, max = bounds.yogun * 2, left = 12, span = 336;
    function x(v) { return left + Math.max(0, Math.min(max, v)) / max * span; }
    var svg = svgEl("svg", { viewBox: "0 0 360 65", class: "gecikme-skala-svg", role: "img", "aria-label": value == null ? "Gecikme ölçülemedi" : "Gecikme " + value + " milisaniye" });
    [[0, bounds.rahat, "#86efac"], [bounds.rahat, bounds.yogun, "#fcd34d"], [bounds.yogun, max, "#fca5a5"]].forEach(function (part) {
      svg.appendChild(svgEl("rect", { x: x(part[0]), y: 23, width: x(part[1]) - x(part[0]), height: 12, fill: part[2] }));
    });
    [0, bounds.rahat, bounds.yogun, max].forEach(function (tick) {
      svg.appendChild(svgEl("text", { x: x(tick), y: 51, "text-anchor": tick === 0 ? "start" : tick === max ? "end" : "middle", "font-size": 10, fill: "#334155" }, tick + (tick === max ? "+ ms" : "")));
    });
    if (value != null && Number.isFinite(Number(value))) {
      var px = x(Number(value));
      var marker = svgEl("path", { d: "M" + (px - 5) + " 14 L" + (px + 5) + " 14 L" + px + " 22 Z", fill: "#0f172a" });
      marker.appendChild(svgEl("title", {}, value + " ms"));
      svg.appendChild(marker);
    }
    return NN.el("div", { className: "gecikme-skala" }, svg,
      NN.el("p", { className: "ikincil-not", textContent: "Rahat · Orta · Yoğun" }));
  }

  var sectionId = 0;
  var heatStops = [[0, [220, 38, 38]], [45, [249, 115, 22]], [60, [250, 204, 21]], [78, [74, 222, 128]], [100, [22, 163, 74]]];

  function heatColor(score) {
    var value = Math.max(0, Math.min(100, Number(score)));
    for (var i = 1; i < heatStops.length; i += 1) {
      if (value <= heatStops[i][0]) {
        var low = heatStops[i - 1], high = heatStops[i];
        var ratio = (value - low[0]) / (high[0] - low[0]);
        return "rgb(" + low[1].map(function (channel, j) { return Math.round(channel + ratio * (high[1][j] - channel)); }).join(",") + ")";
      }
    }
    return "rgb(22,163,74)";
  }

  function binaKesit(result, options) {
    var opts = options || {}, template = result.sablon;
    var prefix = "bina-kesit-" + (++sectionId);
    var floors = template.katlar;
    var most = Math.max.apply(null, floors.map(function (floor) { return (result.katlar[floor] || []).length; }).concat(1));
    var width = Math.max(520, 100 + most * 150 + 12);
    var height = 48 + floors.length * 100 + 12;
    var svg = svgEl("svg", { viewBox: "0 0 " + width + " " + height, width: width, height: height, class: "bina-kesit-svg", role: "group", "aria-label": template.ad + " kat kesiti" });
    var defs = svgEl("defs");
    var filter = svgEl("filter", { id: prefix + "-blur", x: "-40%", y: "-60%", width: "180%", height: "220%" });
    filter.appendChild(svgEl("feGaussianBlur", { stdDeviation: "13" }));
    defs.appendChild(filter);
    var pattern = svgEl("pattern", { id: prefix + "-hatch", width: "8", height: "8", patternUnits: "userSpaceOnUse" });
    pattern.appendChild(svgEl("rect", { width: "8", height: "8", fill: "#e2e8f0" }));
    pattern.appendChild(svgEl("path", { d: "M-2 2 L2 -2 M0 8 L8 0 M6 10 L10 6", stroke: "#94a3b8", "stroke-width": "1" }));
    defs.appendChild(pattern);
    svg.appendChild(defs);
    svg.appendChild(svgEl("path", { d: "M92 35 L" + ((width + 92) / 2) + " 8 L" + (width - 8) + " 35 Z", fill: "#cbd5e1", stroke: "#475569", "stroke-width": "2" }));
    var selection = opts.selection || {};
    function label(parent, x, y, value, size, weight) {
      parent.appendChild(svgEl("text", { x: x, y: y, "text-anchor": "middle", "font-size": size, "font-weight": weight || "400", fill: "#0f172a", stroke: "#ffffff", "stroke-width": "3", "paint-order": "stroke" }, value));
    }
    function lines(text, max) {
      var words = String(text || "Bölge").split(/\s+/), rows = [""];
      words.forEach(function (word) {
        var last = rows.length - 1;
        if (rows[last] && (rows[last] + " " + word).length > max) rows.push(word);
        else rows[last] += (rows[last] ? " " : "") + word;
      });
      return rows.slice(0, 2).map(function (row) { return row.length > max + 3 ? row.slice(0, max) + "…" : row; });
    }
    floors.forEach(function (floor, fi) {
      var y = 36 + fi * 100, rooms = result.katlar[floor] || [];
      var basement = floor === "Bodrum Kat";
      if (basement) svg.appendChild(svgEl("rect", { x: 0, y: y, width: width, height: 100, fill: "#d6cbb9" }));
      if (floor === "Zemin Kat" || basement) {
        svg.appendChild(svgEl("line", { x1: 0, y1: basement ? y : y + 100, x2: width, y2: basement ? y : y + 100, stroke: "#78634b", "stroke-width": "3" }));
      }
      label(svg, 45, y + 52, floor, 12, "600");
      if (!rooms.length) {
        svg.appendChild(svgEl("rect", { x: 94, y: y + 3, width: width - 104, height: 94, rx: 5, fill: "url(#" + prefix + "-hatch)", stroke: "#94a3b8" }));
        label(svg, (width + 84) / 2, y + 54, "Ölçüm yok", 14, "600");
        return;
      }
      var roomWidth = (width - 104) / rooms.length;
      rooms.forEach(function (zone, ri) {
        var x = 94 + ri * roomWidth, measured = zone.skor != null && Number.isFinite(Number(zone.skor));
        var group = svgEl("g", { role: "button", tabindex: "0", "aria-label": (zone.ad || "Bölge") + ", " + (measured ? "skor " + zone.skor + ", " + (zone.etiket || "") : "Ölçüm yok"), "aria-pressed": String(opts.secili === zone.slug), class: "bina-oda" });
        var roomId = prefix + "-room-" + fi + "-" + ri;
        var clip = svgEl("clipPath", { id: roomId });
        clip.appendChild(svgEl("rect", { x: x + 2, y: y + 3, width: roomWidth - 4, height: 94, rx: 5 }));
        defs.appendChild(clip);
        group.appendChild(svgEl("rect", { x: x + 2, y: y + 3, width: roomWidth - 4, height: 94, rx: 5, fill: measured ? heatColor(zone.skor) : "url(#" + prefix + "-hatch)", "fill-opacity": measured ? "0.55" : "1" }));
        if (measured) {
          var glow = svgEl("g", { "clip-path": "url(#" + roomId + ")" });
          glow.appendChild(svgEl("ellipse", { cx: x + roomWidth / 2, cy: y + 48, rx: roomWidth * 0.4, ry: 32, fill: heatColor(zone.skor), filter: "url(#" + prefix + "-blur)" }));
          group.appendChild(glow);
        }
        var border = svgEl("rect", { x: x + 2, y: y + 3, width: roomWidth - 4, height: 94, rx: 5, fill: "none", stroke: opts.secili === zone.slug ? "#0f172a" : "#64748b", "stroke-width": opts.secili === zone.slug ? 4 : 1 });
        group.appendChild(border);
        var cx = x + roomWidth / 2;
        var area = zone.alan || zone.ad;
        lines(area, Math.max(10, Math.floor(roomWidth / 7))).forEach(function (line, index) { label(group, cx, y + 18 + index * 13, line, 11, "600"); });
        label(group, cx, y + 61, measured ? Number(zone.skor).toFixed(0) : "—", 23, "700");
        var roomLabel = zone.etiket || (NN.durum ? NN.durum(zone.skor, zone.durum).etiket : "");
        label(group, cx, y + 82, measured ? roomLabel : "Ölçüm yok", 12, "600");
        function select() {
          if (selection.active) { selection.active.border.setAttribute("stroke-width", "1"); selection.active.border.setAttribute("stroke", "#64748b"); selection.active.group.setAttribute("aria-pressed", "false"); }
          border.setAttribute("stroke", "#0f172a"); border.setAttribute("stroke-width", "4"); group.setAttribute("aria-pressed", "true");
          selection.active = { border: border, group: group };
          if (typeof opts.onSec === "function") opts.onSec(zone);
        }
        if (opts.secili === zone.slug) selection.active = { border: border, group: group };
        group.addEventListener("click", select);
        group.addEventListener("keydown", function (event) { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); select(); } });
        group.appendChild(svgEl("title", {}, zone.ad));
        svg.appendChild(group);
      });
    });
    return svg;
  }

  NN.grafik = {
    halka: halka,
    cizgi: cizgi,
    cubuk: cubuk,
    isiTablosu: isiTablosu,
    kampusPlani: kampusPlani,
    binaKesit: binaKesit,
    saatSeridi: saatSeridi,
    saatSeridiOzeti: saatSeridiOzeti,
    adimHalka: adimHalka,
    gecikmeSkalasi: gecikmeSkalasi,
  };
  global.NN = NN;
})(typeof window !== "undefined" ? window : globalThis);
