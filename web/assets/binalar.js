(function (global) {
  "use strict";
  var NN = global.NN || {};

  // Türkçe adları eşleştirme için ortak biçime getir.
  function normalize(text) {
    return String(text || "").toLocaleLowerCase("tr").replace(/ı/g, "i")
      .normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/\s+/g, " ").trim();
  }

  var floors = ["3. Kat", "2. Kat", "1. Kat", "Zemin Kat"];
  var templates = [
    { id: "kutuphane", ad: "Kütüphane", bina: /kutuphane/, katlar: floors.slice(), bodrum: false },
    { id: "teknoloji-a", grup: "Teknoloji Fakültesi", ad: "A Blok", bina: /teknoloji fakultesi.*\ba blok\b/, katlar: floors.slice(), bodrum: false,
      katKurali: function (name) { return name.indexOf("laboratuvar") !== -1 ? "1. Kat" : null; } },
    { id: "teknoloji-b", grup: "Teknoloji Fakültesi", ad: "B Blok", bina: /teknoloji fakultesi.*\bb blok\b/, katlar: floors.concat("Bodrum Kat"), bodrum: true }
  ];

  function floorName(text) {
    var name = normalize(text);
    if (/\bbodrum\b/.test(name)) return "Bodrum Kat";
    if (/\bzemin\b/.test(name)) return "Zemin Kat";
    var number = name.match(/(?:^|[^0-9])([1-3])\s*\.?\s*kat\b/);
    return number ? number[1] + ". Kat" : null;
  }

  function matchBuildings(zones) {
    var matched = [];
    var unmatched = [];
    templates.forEach(function (template) {
      var byFloor = {};
      template.katlar.forEach(function (floor) { byFloor[floor] = []; });
      matched.push({ sablon: template, katlar: byFloor });
    });
    (zones || []).forEach(function (zone) {
      var name = normalize([zone.bina, zone.ad].filter(Boolean).join(" "));
      var entry = matched.find(function (item) { return item.sablon.bina.test(name); });
      var floor = entry && ((entry.sablon.katKurali && entry.sablon.katKurali(name)) || floorName(zone.kat) || floorName(zone.ad));
      if (!entry || !floor || !entry.katlar[floor]) unmatched.push(zone);
      else entry.katlar[floor].push(zone);
    });
    return { binalar: matched.filter(function (entry) {
      return Object.keys(entry.katlar).some(function (floor) { return entry.katlar[floor].length > 0; });
    }), eslesmeyen: unmatched };
  }

  NN.binalar = { eslestir: matchBuildings };
  global.NN = NN;
})(typeof window !== "undefined" ? window : globalThis);
