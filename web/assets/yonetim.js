(() => {
  "use strict";
  let csrfToken = "";
  const loginPanel = document.getElementById("login-panel");
  const loginForm = document.getElementById("login-form");
  const username = document.getElementById("username");
  const password = document.getElementById("password");
  const error = document.getElementById("login-error");
  const adminPanel = document.getElementById("admin-panel");
  const view = document.getElementById("admin-view");
  const nav = document.getElementById("admin-nav");
  let badgeRequest = 0;
  const routes = [["genel", "Genel bakış"], ["sorunlar", "Sorunlar"], ["trendler", "Trendler"], ["kalite", "Veri kalitesi"], ["yzrapor", "Yapay zekâ raporu"]];
  const loginTitle = loginPanel.querySelector("h1");
  if (loginTitle) loginTitle.textContent = "Yönetici girişi";
  else loginPanel.insertBefore(NN.el("h1", { textContent: "Yönetici girişi" }), loginForm);
  loginPanel.insertBefore(NN.el("p", { textContent: "Bu alan yalnızca yetkili yöneticiler içindir. Öğrenciler için giriş gerekmez." }), loginForm);
  loginPanel.insertBefore(NN.el("a", { className: "dugme-ikincil", href: "/", textContent: "← Öğrenci ekranına git" }), loginForm);
  function loggedOut(message) { badgeRequest += 1; csrfToken = ""; adminPanel.classList.add("hidden"); loginPanel.classList.remove("hidden"); error.textContent = message || ""; }
  NN.api.on401 = () => loggedOut("Oturum süresi doldu, tekrar giriş yap.");
  function refreshDataBadge() {
    const requestId = ++badgeRequest;
    const badge = document.getElementById("data-badge");
    NN.api.get("/api/admin/overview").then(function (data) {
      if (requestId !== badgeRequest) return;
      badge.textContent = data.veri_turu === "simulated" ? "Simüle veri"
        : data.veri_turu === "real" ? "Gerçek veri"
        : data.veri_turu === "all" ? "Tüm veriler" : "Veri türü alınamadı";
    }).catch(function () {
      if (requestId === badgeRequest) badge.textContent = "Veri türü alınamadı";
    });
  }
  function showRoute() {
    refreshDataBadge();
    const route = (location.hash || "#/genel").slice(2) || "genel";
    nav.replaceChildren();
    const icons = { genel: "liste", sorunlar: "uyari", trendler: "grafik", kalite: "kalkan", yzrapor: "bina" };
    routes.forEach(([key, label]) => { const link = NN.el("a", { href: "#/" + key }, NN.ikon(icons[key], 18), NN.el("span", { textContent: label })); if (key === route) link.setAttribute("aria-current", "page"); nav.appendChild(link); });
    view.replaceChildren();
    if (route === "genel") { NN.yonetimGenel.render(view); return; }
    if (route === "sorunlar") { NN.yonetimSorunlar.render(view, () => csrfToken, loggedOut); return; }
    if (route === "trendler" && NN.yonetimTrendler) { NN.yonetimTrendler.render(view); return; }
    if (route === "trendler") { NN.yonetimTrendler.render(view); return; }
    if (route === "kalite") { NN.yonetimKalite.render(view); return; }
    if (route === "yzrapor") { NN.yonetimYz.render(view); return; }
    view.appendChild(NN.bos("Bu sayfa hazırlanıyor."));
  }
  function loggedIn(data) {
    csrfToken = data.csrf_token || ""; loginPanel.classList.add("hidden"); adminPanel.classList.remove("hidden");
    document.getElementById("session-user").textContent = data.username || "";
    const logoutButton = document.getElementById("logout-btn");
    const accountTools = logoutButton.parentElement;
    if (!accountTools.querySelector(".student-screen-link")) {
      accountTools.insertBefore(NN.el("a", { className: "dugme-ikincil student-screen-link", href: "/", textContent: "Öğrenci ekranı" }), logoutButton);
    }
    showRoute();
  }
  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault(); error.textContent = "Giriş yapılıyor…";
    try { const response = await fetch("/api/admin/login", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: username.value.trim(), password: password.value }) }); password.value = ""; const data = await response.json().catch(() => ({})); if (!response.ok) { error.textContent = response.status === 429 ? "Çok fazla deneme, biraz bekle" : "Giriş başarısız."; return; } loggedIn(data); }
    catch (_error) { error.textContent = "Sunucuya ulaşılamadı."; }
  });
  document.getElementById("logout-btn").addEventListener("click", async () => { try { await fetch("/api/admin/logout", { method: "POST", credentials: "same-origin", headers: { "X-CSRF-Token": csrfToken } }); } finally { loggedOut(""); } });
  window.addEventListener("hashchange", () => { if (!adminPanel.classList.contains("hidden")) showRoute(); });
  document.addEventListener("DOMContentLoaded", async () => { try { const response = await fetch("/api/admin/me", { credentials: "same-origin" }); if (response.ok) loggedIn(await response.json()); else loggedOut(""); } catch (_error) { loggedOut(""); } });
})();
