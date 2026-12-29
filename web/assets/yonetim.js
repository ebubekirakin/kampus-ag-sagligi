(() => {
  // CSRF belirteci yalnızca sayfa belleğinde tutulur; kalıcı depolamaya yazılmaz.
  let csrfToken = "";

  const loginForm = document.getElementById("login-form");
  const usernameInput = document.getElementById("username");
  const passwordInput = document.getElementById("password");
  const loginError = document.getElementById("login-error");
  const sessionBox = document.getElementById("admin-session");
  const sessionUser = document.getElementById("session-user");
  const logoutBtn = document.getElementById("logout-btn");

  function showLoggedOut(message) {
    csrfToken = "";
    sessionUser.textContent = "";
    loginError.textContent = message || "";
    sessionBox.classList.add("hidden");
    loginForm.classList.remove("hidden");
  }

  function showLoggedIn(username, token) {
    csrfToken = token || "";
    loginError.textContent = "";
    sessionUser.textContent = "Giriş yapıldı: " + username;
    loginForm.classList.add("hidden");
    sessionBox.classList.remove("hidden");
  }

  async function checkSession() {
    try {
      const resp = await fetch("/api/admin/me", { credentials: "same-origin" });
      if (!resp.ok) {
        showLoggedOut("");
        return;
      }
      const data = await resp.json();
      showLoggedIn(data.username, data.csrf_token);
    } catch (_err) {
      showLoggedOut("");
    }
  }

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    loginError.textContent = "";
    try {
      const resp = await fetch("/api/admin/login", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: usernameInput.value.trim(),
          password: passwordInput.value,
        }),
      });
      passwordInput.value = "";
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        showLoggedOut(data.detail || "Giriş başarısız.");
        return;
      }
      showLoggedIn(data.username, data.csrf_token);
    } catch (_err) {
      showLoggedOut("Sunucuya ulaşılamadı.");
    }
  });

  logoutBtn.addEventListener("click", async () => {
    try {
      await fetch("/api/admin/logout", {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": csrfToken },
      });
    } finally {
      showLoggedOut("");
    }
  });

  document.addEventListener("DOMContentLoaded", checkSession);
})();
