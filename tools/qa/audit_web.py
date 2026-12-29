"""F1a-F1d web ve API güvenlik denetim aracı (gerçek soket veya süreç içi ASGI)."""

from __future__ import annotations

from contextlib import AsyncExitStack
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import admin_api, auth as auth_module, public_api
from backend.config import load_config
from backend.main import add_security_headers, app
from starlette.middleware.exceptions import ExceptionMiddleware
from starlette.requests import Request as StarletteRequest
from starlette.responses import Response as StarletteResponse
from storage.sqlite_store import SQLiteMeasurementStore
from tools import create_admin

MAC_RE = re.compile(r"(?i)(?<![0-9a-f])(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}(?![0-9a-f])")
SUBHOUR_ISO_RE = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}")
JS_DANGER_RE = re.compile(
    r"\b(?:innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval)\b|new\s+Function\b"
)


class _SimpleResponse:
    def __init__(self, status_code: int, raw_headers: list[tuple[bytes, bytes]], body: bytes) -> None:
        self.status_code = status_code
        self.headers = httpx.Headers(
            [(k.decode("latin-1"), v.decode("latin-1")) for k, v in raw_headers]
        )
        self.content = body
        self.text = body.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.text)


class _InProcessClient:
    """Windows sandbox'ta event-loop soketpair takılması olmadan ASGI uygulamasını çağırır."""

    def __init__(self, asgi_app) -> None:
        self.app = asgi_app
        self.cookies: dict[str, str] = {}

    def request(
        self,
        method: str,
        url: str,
        *,
        json: object = None,
        content: bytes | str | None = None,
        headers: dict[str, str] | None = None,
    ) -> _SimpleResponse:
        parsed = urlsplit(url)
        body = b""
        req_headers = {"host": "127.0.0.1"}
        if json is not None:
            body = __import__("json").dumps(json).encode("utf-8")
            req_headers["content-type"] = "application/json"
        elif content is not None:
            body = content.encode("utf-8") if isinstance(content, str) else content
        for k, v in (headers or {}).items():
            req_headers[k.lower()] = v
        if self.cookies:
            req_headers["cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())

        raw_headers = [(k.encode("latin-1"), v.encode("latin-1")) for k, v in req_headers.items()]
        sent_body = False
        status_code = 500
        resp_headers: list[tuple[bytes, bytes]] = []
        chunks: list[bytes] = []

        async def receive():
            nonlocal sent_body
            if sent_body:
                return {"type": "http.disconnect"}
            sent_body = True
            return {"type": "http.request", "body": body, "more_body": False}

        async def send(message):
            nonlocal status_code, resp_headers
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                resp_headers = list(message.get("headers", []))
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": parsed.path or "/",
            "raw_path": (parsed.path or "/").encode("latin-1"),
            "query_string": parsed.query.encode("latin-1"),
            "headers": raw_headers,
            "client": ("127.0.0.1", 12345),
            "server": ("127.0.0.1", 80),
            "root_path": "",
            "fastapi_middleware_astack": AsyncExitStack(),
        }
        import anyio.to_thread
        orig_run_sync = anyio.to_thread.run_sync

        async def _direct_run_sync(func, *args, **kwargs):
            return func(*args)

        anyio.to_thread.run_sync = _direct_run_sync
        try:
            async def _call_next(_req):
                inner_status = 500
                inner_headers: list[tuple[bytes, bytes]] = []
                inner_chunks: list[bytes] = []

                async def inner_send(message):
                    nonlocal inner_status, inner_headers
                    if message["type"] == "http.response.start":
                        inner_status = int(message["status"])
                        inner_headers = list(message.get("headers", []))
                    elif message["type"] == "http.response.body":
                        inner_chunks.append(message.get("body", b""))

                await ExceptionMiddleware(self.app.router, handlers=self.app.exception_handlers)(scope, receive, inner_send)
                resp_obj = StarletteResponse(content=b"".join(inner_chunks), status_code=inner_status)
                for k, v in inner_headers:
                    if k.lower() != b"content-length":
                        resp_obj.raw_headers.append((k, v))
                return resp_obj

            req_obj = StarletteRequest(scope, receive=receive)
            coro = add_security_headers(req_obj, _call_next)
            try:
                coro.send(None)
            except StopIteration as completed:
                star_resp = completed.value
                status_code = star_resp.status_code
                resp_headers = list(star_resp.raw_headers)
                chunks.append(star_resp.body)
        finally:
            anyio.to_thread.run_sync = orig_run_sync
        resp = _SimpleResponse(status_code, resp_headers, b"".join(chunks))
        for set_cookie in resp.headers.get_list("set-cookie"):
            jar = SimpleCookie()
            jar.load(set_cookie)
            for name, morsel in jar.items():
                if morsel["max-age"] == "0":
                    self.cookies.pop(name, None)
                else:
                    self.cookies[name] = morsel.value
        return resp

    def get(self, url: str, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs):
        return self.request("POST", url, **kwargs)

    def patch(self, url: str, **kwargs):
        return self.request("PATCH", url, **kwargs)

    def delete(self, url: str, **kwargs):
        return self.request("DELETE", url, **kwargs)

    def options(self, url: str, **kwargs):
        return self.request("OPTIONS", url, **kwargs)


def _unused_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _prepare_temp_env(scratch: Path) -> tuple[Path, Path, str, str]:
    db_path = scratch / "audit_web.db"
    admin_file = scratch / "admin_users.json"
    create_admin.PBKDF2_ITERATIONS = 1000
    auth_module.PBKDF2_ITERATIONS = 1000
    auth_module.LOGIN_FAILURE_DELAY_SECONDS = 0.0
    create_admin.save_admin_user(admin_file, "qa_admin", "Qa-Web-Denetim-Sifre-123!")

    raw = (ROOT / "config.example.toml").read_text(encoding="utf-8")
    raw = raw.replace('database_path = "data/netnabiz.db"', f'database_path = "{db_path.as_posix()}"')
    raw = raw.replace('admin_users_file = "data/admin_users.json"', f'admin_users_file = "{admin_file.as_posix()}"')
    raw = raw.replace("BU_DEGERI_KENDI_CONFIG_DOSYANDA_DEGISTIR", "qa-gecici-tuz-degeri-123456")
    raw = raw.replace("enable_docs = true", "enable_docs = false")
    cfg_path = scratch / "config.toml"
    cfg_path.write_text(raw, encoding="utf-8")

    store = SQLiteMeasurementStore(db_path)
    store.init_schema()
    base_dt = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
    z1 = "Kütüphane 1. kat Okuma salonu"
    z2 = "Yemekhane Zemin Kat"
    for idx in range(26):
        dt = base_dt + timedelta(hours=idx % 6, days=idx // 6)
        bssid = "aa:bb:cc:dd:ee:01" if idx % 2 == 0 else "aa:bb:cc:dd:ee:02"
        store.insert_measurement({
            "device_hash": f"qa-dev-{idx}",
            "ssid": "QA_GIZLI_AG",
            "bssid": bssid,
            "rssi_dbm": -62.0,
            "rtt_ms": 22.0 + (idx % 5),
            "loss_pct": 18.0 if bssid == "aa:bb:cc:dd:ee:02" else 0.5,
            "down_mbps": 45.0,
            "up_mbps": 12.0,
            "zone": z1,
            "campus_confidence": 1.0,
            "is_verified": 1,
            "is_simulated": 1,
            "timestamp": dt.isoformat(),
        })
    for idx in range(3):
        store.insert_measurement({
            "device_hash": f"qa-low-{idx}",
            "ssid": "QA_GIZLI_AG",
            "bssid": "aa:bb:cc:dd:ee:03",
            "rssi_dbm": -65.0,
            "rtt_ms": 25.0,
            "loss_pct": 1.0,
            "down_mbps": 40.0,
            "up_mbps": 10.0,
            "zone": z2,
            "campus_confidence": 1.0,
            "is_verified": 1,
            "is_simulated": 1,
            "timestamp": (base_dt + timedelta(hours=idx)).isoformat(),
        })

    return cfg_path, db_path, "yerel-gelistirme-anahtari", "yerel-simulator-anahtari"


def _try_start_socket_server(cfg_path: Path) -> tuple[subprocess.Popen | None, str | None]:
    port = _unused_port()
    env = os.environ.copy()
    env["NETNABIZ_CONFIG"] = str(cfg_path)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port), "--no-access-log", "--no-proxy-headers"],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            break
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                r = httpx.get(f"{url}/health", timeout=0.5)
                if r.status_code == 200:
                    return proc, url
        except OSError:
            time.sleep(0.2)
    proc.terminate()
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        proc.kill()
    return None, None


def _collect_admin_routes() -> list[tuple[str, str]]:
    routes: list[tuple[str, str]] = []
    for route in app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/admin/"):
            continue
        for method in sorted(m for m in (getattr(route, "methods", None) or []) if m != "HEAD"):
            routes.append((method, path))
    return routes


def _run_checks(client, api_key: str, sim_key: str) -> list[dict]:
    results: list[dict] = []

    def rec(code: str, title: str, ok: bool, evidence: str) -> None:
        results.append({"code": code, "title": title, "ok": ok, "evidence": evidence})

    # a) Öğrenci uçları yasak alan ve az veri taraması
    pub_urls = [
        "/api/public/summary",
        "/api/public/zones",
        "/api/public/zones/kutuphane-1-kat-okuma-salonu",
        "/api/public/zones/yemekhane-zemin-kat",
        "/api/public/campus-map",
        "/api/public/best-spot?day=weekday&hour=10",
    ]
    pub_resps = [client.get(u) for u in pub_urls]
    pub_text = " ".join(r.text for r in pub_resps)
    forbidden_hit = any(w in pub_text.casefold() for w in ("ssid", "bssid", "device", "ap-", "qa_gizli_ag", "server_verified", "manual_verified"))
    mac_hit = bool(MAC_RE.search(pub_text))
    subhour_hit = bool(SUBHOUR_ISO_RE.search(pub_text))
    zones_payload = pub_resps[1].json()
    zones_list = zones_payload.get("bolgeler", []) if isinstance(zones_payload, dict) else zones_payload
    low_zone = next((z for z in zones_list if z["slug"] == "yemekhane-zemin-kat"), None)
    low_null_ok = bool(low_zone and low_zone["skor"] is None and low_zone["medyan_gecikme_ms"] is None and low_zone["durum"] == "veri-yok")
    rec(
        "a",
        "Öğrenci API yasak alan ve az veri eşiği",
        all(r.status_code == 200 for r in pub_resps) and not forbidden_hit and not mac_hit and not subhour_hit and low_null_ok,
        f"durumlar={[r.status_code for r in pub_resps]}, yasak={forbidden_hit}, mac={mac_hit}, alt_saat={subhour_hit}, az_veri_null={low_null_ok}",
    )

    # b) Tüm /api/admin/* uçları oturumsuz 401; PATCH/POST CSRF ve Origin 403
    admin_routes = _collect_admin_routes()
    unauth_statuses = []
    for method, path in admin_routes:
        if path == "/api/admin/login":
            continue
        target = path.replace("{issue_id}", "000000000000")
        resp = client.request(method, target)
        unauth_statuses.append((method, target, resp.status_code))
    all_401 = bool(unauth_statuses) and all(st == 401 for _, _, st in unauth_statuses)

    login_ok = client.post("/api/admin/login", json={"username": "qa_admin", "password": "Qa-Web-Denetim-Sifre-123!"})
    csrf = login_ok.json().get("csrf_token", "")
    csrf_checks = []
    for method, path in admin_routes:
        if method in ("POST", "PATCH") and path != "/api/admin/login":
            target = path.replace("{issue_id}", "000000000000")
            r_no_csrf = client.request(method, target, json={"status": "inceleniyor"} if method == "PATCH" else None)
            r_bad_origin = client.request(
                method,
                target,
                headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"},
                json={"status": "inceleniyor"} if method == "PATCH" else None,
            )
            csrf_checks.append((method, target, r_no_csrf.status_code, r_bad_origin.status_code))
    csrf_403_ok = bool(csrf_checks) and all(a == 403 and b == 403 for _, _, a, b in csrf_checks)
    rec(
        "b",
        "Yönetici uçları oturum (401) ve CSRF/Origin (403)",
        all_401 and csrf_403_ok,
        f"oturumsuz_uc_sayisi={len(unauth_statuses)}, tumu_401={all_401}, csrf_origin_403={csrf_403_ok}",
    )

    # c) Giriş kuralları
    set_cookie = login_ok.headers.get("set-cookie", "").casefold()
    cookie_ok = "nn_oturum=" in set_cookie and "httponly" in set_cookie and "samesite=strict" in set_cookie and "secure" not in set_cookie
    logout_resp = client.post("/api/admin/logout", headers={"X-CSRF-Token": csrf})
    after_logout = client.get("/api/admin/me")
    big_body = client.post("/api/admin/login", content=json.dumps({"username": "qa_admin", "password": "x" * 2500}), headers={"Content-Type": "application/json"})
    long_user = client.post("/api/admin/login", json={"username": "u" * 65, "password": "Qa-Web-Denetim-Sifre-123!"})

    bad1 = client.post("/api/admin/login", json={"username": "qa_admin", "password": "wrong-password-1"})
    bad2 = client.post("/api/admin/login", json={"username": "no_such_user", "password": "wrong-password-1"})
    generic_ok = bad1.status_code == 401 and bad2.status_code == 401 and bad1.json() == bad2.json()
    for _ in range(4):
        client.post("/api/admin/login", json={"username": "qa_admin", "password": "wrong-password-1"})
    locked = client.post("/api/admin/login", json={"username": "qa_admin", "password": "Qa-Web-Denetim-Sifre-123!"})
    lock_ok = locked.status_code == 429 and bool(locked.headers.get("retry-after"))
    rec(
        "c",
        "Giriş çerez bayrakları, çıkış, sınırlar ve kaba kuvvet kilidi",
        cookie_ok and logout_resp.status_code == 200 and after_logout.status_code == 401 and big_body.status_code == 413 and long_user.status_code == 422 and generic_ok and lock_ok,
        f"cerez={cookie_ok}, cikis_401={after_logout.status_code}, buyuk={big_body.status_code}, uzun={long_user.status_code}, genel={generic_ok}, kilit={locked.status_code}",
    )

    auth_module.login_rate_limiter.clear()
    login2 = client.post("/api/admin/login", json={"username": "qa_admin", "password": "Qa-Web-Denetim-Sifre-123!"})
    csrf2 = login2.json()["csrf_token"]

    # d) Başlıklar, CORS yok, no-store, OPTIONS/izin verilmeyen yöntem
    r_home = client.get("/")
    r_admin_page = client.get("/yonetim")
    r_admin_api = client.get("/api/admin/overview")
    headers_ok = all(
        r.headers.get("x-content-type-options") == "nosniff"
        and r.headers.get("x-frame-options") == "DENY"
        and r.headers.get("referrer-policy") == "no-referrer"
        and "http://" not in r.headers.get("content-security-policy", "")
        and "https://" not in r.headers.get("content-security-policy", "")
        and "access-control-allow-origin" not in {k.casefold() for k in r.headers.keys()}
        for r in (r_home, r_admin_page, r_admin_api)
    )
    no_store_ok = "no-store" in r_admin_page.headers.get("cache-control", "") and "no-store" in r_admin_api.headers.get("cache-control", "")
    r_opt = client.options("/api/public/summary")
    r_del = client.delete("/api/public/summary")
    method_ok = r_opt.status_code in (404, 405) and r_del.status_code in (404, 405)
    rec("d", "Güvenlik başlıkları, no-store, CORS yok, yöntem sınırı", headers_ok and no_store_ok and method_ok, f"baslik={headers_ok}, no_store={no_store_ok}, opt={r_opt.status_code}, del={r_del.status_code}")

    # e) enable_docs=false iken /docs, /redoc, /openapi.json -> 404
    docs_statuses = [client.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")]
    rec("e", "Belgeler kapalıyken 404", docs_statuses == [404, 404, 404], f"durumlar={docs_statuses}")

    # f) Girdi saldırıları -> 500 ve stack trace yok
    attack_urls = [
        "/api/public/zones/' OR 1=1 --",
        "/api/public/zones/<script>alert(1)</script>",
        "/api/public/zones/../../etc/passwd",
        "/api/public/zones/" + ("a" * 300),
        "/api/public/best-spot?day=invalid&hour=abc",
        "/api/admin/trends?zone=<script>&metric=invalid&days=999",
    ]
    attack_resps = [client.get(u) for u in attack_urls]
    no_500 = all(r.status_code < 500 for r in attack_resps)
    no_trace = not any("traceback" in r.text.casefold() for r in attack_resps)
    rec("f", "Girdi saldırılarında 500 ve stack trace yok", no_500 and no_trace, f"durumlar={[r.status_code for r in attack_resps]}")

    # g) Sorun notunda XSS dizgesi düz metin JSON döner ve JS'de tehlikeli DOM sink yok
    issues_resp = client.get("/api/admin/issues")
    issue_id = issues_resp.json()["sorunlar"][0]["issue_id"]
    xss_note = "<script>alert(1)</script>"
    patch_resp = client.patch(f"/api/admin/issues/{issue_id}", json={"status": "inceleniyor", "note": xss_note}, headers={"X-CSRF-Token": csrf2})
    issues_after = client.get("/api/admin/issues")
    saved_item = next(i for i in issues_after.json()["sorunlar"] if i["issue_id"] == issue_id)
    js_hits = []
    for js_file in (ROOT / "web" / "assets").glob("*.js"):
        txt = js_file.read_text(encoding="utf-8")
        if JS_DANGER_RE.search(txt):
            js_hits.append(js_file.name)
    rec(
        "g",
        "XSS notu düz metin JSON ve JS taraması",
        patch_resp.status_code == 200 and "application/json" in issues_after.headers.get("content-type", "") and saved_item["not"] == xss_note and not js_hits,
        f"patch={patch_resp.status_code}, esit={saved_item['not'] == xss_note}, js_bulgu={js_hits}",
    )

    # h) Hız sınırı (429) ve sonrasında sunucu sağlığı
    public_api.clear_public_memory()
    statuses = [client.get("/api/public/summary").status_code for _ in range(62)]
    rate_hit = 429 in statuses
    health = client.get("/health")
    rec("h", "Hız sınırı (429) ve sunucu sağlığı", rate_hit and health.status_code == 200, f"429_goruldu={rate_hit}, health={health.status_code}")

    # i) Mevcut /measurements API anahtarı kuralları
    m_unauth = client.get("/measurements")
    m_sim_wrong = client.post("/measurements", json={"device_hash": "d1", "zone": "Kütüphane 1. kat Okuma salonu", "rtt_ms": 20, "is_simulated": 1}, headers={"X-API-Key": api_key})
    m_sim_ok = client.post("/measurements", json={"device_hash": "d1", "zone": "Kütüphane 1. kat Okuma salonu", "rtt_ms": 20, "is_simulated": 1}, headers={"X-API-Key": sim_key})
    m_real_ok = client.get("/measurements", headers={"X-API-Key": api_key})
    rec("i", "Mevcut /measurements API anahtarı kuralları", m_unauth.status_code == 401 and m_sim_wrong.status_code == 403 and m_sim_ok.status_code == 201 and m_real_ok.status_code == 200, f"get_unauth={m_unauth.status_code}, sim_normal_key={m_sim_wrong.status_code}, sim_ok={m_sim_ok.status_code}, get_ok={m_real_ok.status_code}")

    return results


def run_audit() -> tuple[str, list[dict]]:
    with tempfile.TemporaryDirectory(prefix="netnabiz-audit-web-") as tmp:
        scratch = Path(tmp)
        cfg_path, _db_path, api_key, sim_key = _prepare_temp_env(scratch)
        os.environ["NETNABIZ_CONFIG"] = str(cfg_path)
        load_config.cache_clear()
        public_api.clear_public_memory()
        admin_api.clear_admin_memory()
        auth_module.session_store.clear()
        auth_module.login_rate_limiter.clear()

        proc, url = _try_start_socket_server(cfg_path)
        if proc is not None and url is not None:
            mode = "gerçek soket"
            try:
                with httpx.Client(base_url=url, timeout=5.0) as client:
                    results = _run_checks(client, api_key, sim_key)
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
        else:
            mode = "süreç içi"
            results = _run_checks(_InProcessClient(app), api_key, sim_key)

        return mode, results


def main() -> int:
    mode, results = run_audit()
    print(f"Denetim modu: {mode}")
    failures = 0
    for item in results:
        status = "GEÇTİ" if item["ok"] else "KALDI"
        if not item["ok"]:
            failures += 1
        print(f"[{status}] ({item['code']}) {item['title']} -> {item['evidence']}")
    print(f"Özet ({mode}): {len(results) - failures}/{len(results)} geçti, {failures} bulgu.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
