"""
NetNabız FastAPI Ana Sunucu Modülü.
Ölçümleri alır, doğrular ve SQLite veritabanına kaydeder.
"""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import math
import mimetypes
import threading
import time
from ipaddress import ip_address, ip_network
from pathlib import Path
from secrets import compare_digest, token_bytes
from typing import Literal, Optional
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, field_validator, model_validator

from backend import auth as auth_module
from backend.auth import (
    SESSION_COOKIE_NAME,
    get_direct_client_ip,
    login_rate_limiter,
    require_admin_csrf,
    require_admin_session,
    session_store,
    verify_admin_credentials,
)
from backend.config import load_config
from backend.database import init_db
from storage import get_store
from project_utils import normalize_zone_name, parse_building_floor

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
SECURITY_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; frame-ancestors 'none'"
)
_web_measure_lock = threading.Lock()
_live_preview_lock = threading.Lock()
_web_measure_rate: dict[tuple[str, str], tuple[int, int]] = {}


def _web_measure_enabled() -> bool:
    if not load_config().get("web_measure_enabled", False):
        raise HTTPException(status_code=404, detail="Bulunamadı.")


def _web_measure_rate_limit(request: Request, operation: str) -> None:
    """Web ölçüm IP'sini yalnızca hız sınırı belleğinde tutar."""
    host = get_direct_client_ip(request)
    now = time.monotonic()
    window = int(now // 60)
    limit = 5 if operation == "submit" else 60
    key = (host, operation)
    with _web_measure_lock:
        old_window, count = _web_measure_rate.get(key, (window, 0))
        if old_window != window:
            old_window, count = window, 0
        if count >= limit:
            raise HTTPException(status_code=429, detail="İstek sınırı aşıldı.",
                                headers={"Retry-After": str(max(1, 60 - int(now % 60)))})
        _web_measure_rate[key] = (old_window, count + 1)
        for old_key, (old, _count) in list(_web_measure_rate.items()):
            if window - old > 1:
                _web_measure_rate.pop(old_key, None)


def _check_measure_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin:
        from urllib.parse import urlparse
        host = request.headers.get("host", "")
        if not host or urlparse(origin).netloc.casefold() != host.casefold():
            raise HTTPException(status_code=403, detail="Origin başlığı Host ile eşleşmiyor.")


def _check_measure_upload_length(content_length: str | None) -> None:
    if content_length and content_length.isdigit() and int(content_length) > 1024 * 1024:
        raise HTTPException(status_code=413, detail="Gövde 1 MB sınırını aşıyor.")


class WebMeasureSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    zone: str = Field(min_length=1, max_length=200)
    rtt_ms: Optional[float] = Field(default=None, ge=0, le=10000, allow_inf_nan=False)
    loss_pct: Optional[float] = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    down_mbps: Optional[float] = Field(default=None, ge=0, le=10000, allow_inf_nan=False)
    up_mbps: Optional[float] = Field(default=None, ge=0, le=10000, allow_inf_nan=False)
    consent: StrictBool

    @field_validator("zone")
    @classmethod
    def normalize_zone(cls, value: str) -> str:
        return normalize_zone_name(value)

    @model_validator(mode="after")
    def require_measurement(self):
        if all(getattr(self, field) is None for field in ("rtt_ms", "loss_pct", "down_mbps", "up_mbps")):
            raise ValueError("En az bir ölçüm alanı doldurulmalıdır.")
        return self


def validate_public_data(config: dict) -> str:
    """Web arayüzünün herkese açık veri kaynağını doğrular."""
    public_data = config.get("public_data", "simulated")
    if public_data not in ("simulated", "real"):
        raise RuntimeError('public_data geçersiz; "simulated" veya "real" olmalı.')
    return public_data


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Sunucu açılırken veritabanını hazırlar."""
    config = load_config()
    validate_verification_mode(config)
    validate_public_data(config)
    init_db()
    yield

app = FastAPI(
    title="NetNabız API",
    description="Kampüs Wi-Fi Sağlığı Ölçüm ve İzleme API",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Tüm yanıtlara temel güvenlik başlıkları ekler ve hataları sadeleştirir."""
    try:
        if request.url.path.startswith("/api/public/measure/") and not load_config().get("web_measure_enabled", False):
            response = JSONResponse(status_code=404, content={"detail": "Bulunamadı."})
        else:
            response = await call_next(request)
    except Exception:
        response = JSONResponse(
            status_code=500,
            content={"detail": "Sunucu iç hatası oluştu."},
        )

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    path = request.url.path
    docs_enabled = bool(load_config().get("enable_docs", False))
    if not (docs_enabled and path in ("/docs", "/redoc", "/openapi.json")):
        response.headers["Content-Security-Policy"] = SECURITY_CSP
    if path == "/yonetim" or path.startswith("/yonetim/") or path == "/api/admin" or path.startswith("/api/admin/"):
        response.headers["Cache-Control"] = "no-store"
    if path.startswith("/api/public/"):
        response.headers["Cache-Control"] = (
            "no-store" if path.startswith("/api/public/measure/") or response.status_code == 429
            else "public, max-age=60"
        )
    return response


@app.get("/", include_in_schema=False)
def student_page():
    """Öğrenci web iskeletini döner."""
    return FileResponse(WEB_DIR / "index.html", media_type="text/html; charset=utf-8")


@app.get("/yonetim", include_in_schema=False)
@app.get("/yonetim/", include_in_schema=False)
def admin_page():
    """Yönetici web iskeletini döner."""
    return FileResponse(WEB_DIR / "yonetim" / "index.html", media_type="text/html; charset=utf-8")


def _require_local_docs() -> None:
    if not load_config().get("enable_docs", False):
        raise HTTPException(status_code=404, detail="Bulunamadı.")


@app.get("/docs", include_in_schema=False)
def local_docs_page():
    """CDN kullanmadan yerel OpenAPI belgesine bağlantı verir."""
    _require_local_docs()
    return HTMLResponse(
        '<!doctype html><html lang="tr"><meta charset="utf-8">'
        '<title>NetNabız API belgeleri</title><p>Yerel API şeması: '
        '<a href="/openapi.json">/openapi.json</a></p></html>'
    )


@app.get("/redoc", include_in_schema=False)
def local_redoc_page():
    """Harici kaynak yüklemeden yerel şema adresini gösterir."""
    _require_local_docs()
    return HTMLResponse(
        '<!doctype html><html lang="tr"><meta charset="utf-8">'
        '<title>NetNabız API şeması</title><p>Yerel API şeması: '
        '<a href="/openapi.json">/openapi.json</a></p></html>'
    )


@app.get("/openapi.json", include_in_schema=False)
def local_openapi():
    """OpenAPI JSON şemasını yalnızca yerel belgeler açıldığında döner."""
    _require_local_docs()
    return JSONResponse(app.openapi())


@app.get("/stil", include_in_schema=False)
def style_gallery_page():
    """Bileşen galerisini yalnızca enable_docs=true iken sunar."""
    _require_local_docs()
    return FileResponse(WEB_DIR / "stil.html", media_type="text/html; charset=utf-8")


def _json_safe(value):
    """Doğrulama hatası ayrıntılarındaki JSON dışı sayıları güvenli metne çevirir."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, BaseException):
        return str(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


@app.exception_handler(RequestValidationError)
def validation_error_handler(request: Request, exc: RequestValidationError):
    """NaN/Infinity gibi girdilerde de doğrulama yanıtını 422 olarak döndürür."""
    return JSONResponse(
        status_code=422,
        content={"detail": _json_safe(exc.errors())},
    )


# Pydantic veri modeli: API'ye gelen JSON isteğinin doğrulanması
class MeasurementCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_hash: str = Field(..., min_length=1, max_length=128, description="Cihaz kimliğinin SHA-256 hash değeri")
    source: Literal["desktop", "web", "android"] = Field(
        default="desktop", description="Ölçüm kaynağı: desktop, web veya android"
    )
    ssid: Optional[str] = Field(default=None, max_length=64, description="Bağlı bulunulan Wi-Fi adı")
    bssid: Optional[str] = Field(default=None, max_length=64, description="Modem/Erişim noktası MAC adresi")
    rssi_dbm: Optional[float] = Field(default=None, ge=-120.0, le=0.0, allow_inf_nan=False, description="Sinyal gücü (dBm)")
    rtt_ms: Optional[float] = Field(default=None, ge=0.0, le=10000.0, allow_inf_nan=False, description="Gecikme (ping süresi ms)")
    loss_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0, allow_inf_nan=False, description="Paket kaybı yüzdesi (0-100)")
    down_mbps: Optional[float] = Field(default=None, ge=0.0, le=10000.0, allow_inf_nan=False, description="İndirme hızı (Mbps)")
    up_mbps: Optional[float] = Field(default=None, ge=0.0, le=10000.0, allow_inf_nan=False, description="Yükleme hızı (Mbps)")
    building: Optional[str] = Field(default=None, max_length=100, description="Bina adı")
    floor: Optional[str] = Field(default=None, max_length=50, description="Kat bilgisi")
    zone: str = Field(..., min_length=1, max_length=200, description="Bölge adı")

    @field_validator("zone")
    @classmethod
    def normalize_zone(cls, value: str) -> str:
        """Gelen bölge adındaki fazla boşlukları temizler."""
        normalized = normalize_zone_name(value)
        if not normalized:
            raise ValueError("Bölge adı boş olamaz.")
        return normalized
    campus_confidence: float = Field(default=1.0, ge=0.0, le=1.0, allow_inf_nan=False, description="Kampüs ağı güven skoru (0.0 - 1.0)")
    is_verified: int = Field(default=1, ge=0, le=1, description="Doğrulanmış kampüs ölçümü mü (1 veya 0)")
    is_simulated: int = Field(
        default=0,
        ge=0,
        le=1,
        description="Simülasyon verisi mi (1) gerçek ölçüm mü (0)",
    )
    timestamp: Optional[str] = Field(default=None, max_length=64, description="Ölçüm zamanı (ISO 8601 formatı)")

    @field_validator("timestamp")
    @classmethod
    def validate_timestamp(cls, value: Optional[str]) -> Optional[str]:
        if not value or not value.strip():
            return None
        try:
            parsed_dt = datetime.fromisoformat(value.strip())
        except Exception as exc:
            raise ValueError(f"Geçersiz ISO 8601 zaman damgası: {value}") from exc

        # Zaman damgasını UTC'ye standardize et
        if parsed_dt.tzinfo is None:
            utc_dt = parsed_dt.replace(tzinfo=timezone.utc)
        else:
            utc_dt = parsed_dt.astimezone(timezone.utc)

        # Gelecekte 5 dakikadan fazla ileri zamanlı olamaz
        max_future = datetime.now(timezone.utc) + timedelta(minutes=5)
        if utc_dt > max_future:
            raise ValueError("Ölçüm zamanı gelecekte 5 dakikadan fazla ileri olamaz.")

        return utc_dt.isoformat()

    @model_validator(mode="after")
    def validate_at_least_one_metric(self) -> "MeasurementCreate":
        """Gecikme, kayıp, indirme veya yükleme alanlarından en az biri dolu olmalıdır."""
        if (
            self.rtt_ms is None
            and self.loss_pct is None
            and self.down_mbps is None
            and self.up_mbps is None
        ):
            raise ValueError(
                "En az bir ağ ölçümü (rtt_ms, loss_pct, down_mbps veya up_mbps) doldurulmalıdır."
            )
        return self


def hash_device_id(device_hash: str | bytes, salt: str) -> str:
    """İstemciden gelen device_hash değerini sunucudaki hash_salt ile HMAC-SHA256 kullanarak yeniden hash'ler."""
    example_salt = "BU_DEGERI_KENDI_CONFIG_DOSYANDA_DEGISTIR"
    if (
        not isinstance(salt, str)
        or not salt.strip()
        or salt.strip() == example_salt
    ):
        raise ValueError(
            "hash_salt boş veya örnek değer olamaz; config.toml dosyasına özel bir değer yazın."
        )
    return hmac.new(
        salt.encode("utf-8"), device_hash if isinstance(device_hash, bytes) else device_hash.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def validate_verification_mode(config: dict) -> str:
    """Doğrulama modunun desteklendiğini uygulama açılışında kontrol eder."""
    mode = config.get("verification_mode", "ip")
    if mode not in ("ip", "ssid"):
        raise RuntimeError('verification_mode geçersiz; "ip" veya "ssid" olmalı.')
    return mode


def calculate_campus_confidence(
    client_ip: Optional[str], config: dict, ssid: Optional[str] = None
) -> float:
    """
    Seçilen moda göre istemci IP'si veya SSID beyanından güven skoru hesaplar.
    IP modunda X-Forwarded-For başlığı taklit edilebileceğinden dikkate alınmaz.
    """
    mode = validate_verification_mode(config)
    if mode == "ssid":
        allowed_ssids = config.get("campus_ssids", [])
        return 0.7 if ssid and isinstance(allowed_ssids, list) and ssid in allowed_ssids else 0.0

    if not client_ip:
        return 0.0

    dev_mode = config.get("dev_mode", False)
    if dev_mode and client_ip in ("127.0.0.1", "::1", "localhost", "testclient"):
        return 1.0

    try:
        ip = ip_address(client_ip)
    except ValueError:
        return 0.0

    campus_ranges = config.get("campus_ip_ranges", [])
    for cidr in campus_ranges:
        try:
            if ip in ip_network(cidr):
                return 1.0
        except (TypeError, ValueError):
            continue

    return 0.0


def check_api_key(supplied_key: Optional[str]) -> None:
    """Ölçüm verisine erişmeden önce ortak anahtarı doğrular."""
    expected_key = load_config().get("api_key", "")
    supplied_bytes = supplied_key.encode("utf-8") if supplied_key else b""
    expected_bytes = expected_key.encode("utf-8") if expected_key else b""
    if not expected_bytes or not supplied_bytes or not compare_digest(supplied_bytes, expected_bytes):
        raise HTTPException(status_code=401, detail="Geçersiz veya eksik API anahtarı.")


def check_write_api_key(supplied_key: Optional[str], is_simulated: int, config: dict) -> None:
    """Ölçüm yazma isteğinde gerçek/simüle ayrımına göre anahtar doğrular."""
    supplied_bytes = supplied_key.encode("utf-8") if supplied_key else b""
    if is_simulated == 1:
        sim_key = config.get("simulator_api_key", "")
        sim_bytes = sim_key.encode("utf-8") if isinstance(sim_key, str) and sim_key.strip() else b""
        if not sim_bytes:
            raise HTTPException(
                status_code=403,
                detail="Simülasyon yazımı kapalı (simulator_api_key tanımlı değil).",
            )
        if not supplied_bytes or not compare_digest(supplied_bytes, sim_bytes):
            raise HTTPException(
                status_code=403,
                detail="Simüle ölçüm yazmak için geçerli simulator_api_key gereklidir.",
            )
        return

    expected_key = config.get("api_key", "")
    expected_bytes = expected_key.encode("utf-8") if isinstance(expected_key, str) else b""
    if not expected_bytes or not supplied_bytes or not compare_digest(supplied_bytes, expected_bytes):
        raise HTTPException(status_code=401, detail="Geçersiz veya eksik API anahtarı.")


@app.get("/health")
def health_check():
    """Sistemin ayakta olduğunu teyit eden sağlık kontrolü."""
    return {"status": "ok"}


@app.get("/zones")
def list_zones():
    """Tanımlı kampüs bölgelerinin listesini döner."""
    config = load_config()
    return [
        normalize_zone_name(z)
        for z in config.get("zones", [])
        if isinstance(z, str) and normalize_zone_name(z)
    ]


@app.get("/api/public/measure/live-preview")
def web_measure_live_preview(request: Request):
    """Sunucunun çalıştığı bilgisayardaki son sayısal önizlemeyi döndürür."""
    _web_measure_enabled()
    _web_measure_rate_limit(request, "basic")
    preview_path = WEB_DIR.parent / "data" / "canli_sunum.json"
    return {**read_live_preview(preview_path), "baslatilabilir": bool(load_config().get("live_measure_enabled", False))}


@app.post("/api/public/measure/live-preview")
def start_live_preview(request: Request):
    """Yerel sunum seçeneği açıksa sunucu bilgisayarında bir ölçüm başlatır."""
    _web_measure_enabled()
    if not load_config().get("live_measure_enabled", False):
        raise HTTPException(status_code=404, detail="Canlı sunum ölçümü bu ortamda kapalı.")
    _check_measure_origin(request)
    _web_measure_rate_limit(request, "basic")
    if not _live_preview_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Bir canlı ölçüm zaten sürüyor.")
    try:
        from tools.canli_olcum import run_preview
        return {"var": True, **run_preview()}
    except (OSError, ValueError, KeyError):
        raise HTTPException(status_code=503, detail="Canlı ölçüm başlatılamadı. Yerel ayarları kontrol edin.") from None
    finally:
        _live_preview_lock.release()


def read_live_preview(preview_path: Path) -> dict:
    """Eksik veya okunamayan sunum sonucunu boş durum olarak bildirir."""
    try:
        preview = json.loads(preview_path.read_text(encoding="utf-8"))
        stamp = datetime.fromisoformat(preview["timestamp"])
        result = {"var": True, "timestamp": stamp.isoformat()}
        for key in ("rtt_ms", "loss_pct", "down_mbps", "up_mbps"):
            value = preview.get(key)
            valid = type(value) in (int, float) and math.isfinite(value) and value >= 0
            result[key] = value if valid and (key != "loss_pct" or value <= 100) else None
        return result
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return {"var": False}


@app.get("/api/public/measure/ping")
def web_measure_ping(request: Request):
    _web_measure_enabled()
    _web_measure_rate_limit(request, "basic")
    return {"ok": True}


@app.get("/api/public/measure/down")
def web_measure_down(request: Request, kb: int = Query(default=512, ge=1, le=2048)):
    _web_measure_enabled()
    _web_measure_rate_limit(request, "basic")
    if not 1 <= kb <= 2048:
        raise HTTPException(status_code=422, detail="kb 1 ile 2048 arasında olmalıdır.")
    return Response(content=token_bytes(kb * 1024), media_type="application/octet-stream",
                    headers={"Cache-Control": "no-store"})


@app.post("/api/public/measure/up")
async def web_measure_up(request: Request):
    _web_measure_enabled()
    _check_measure_origin(request)
    _web_measure_rate_limit(request, "basic")
    _check_measure_upload_length(request.headers.get("content-length"))
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > 1024 * 1024:
            raise HTTPException(status_code=413, detail="Gövde 1 MB sınırını aşıyor.")
    return JSONResponse({"bytes": total}, headers={"Cache-Control": "no-store"})


@app.post("/api/public/measure/submit")
def web_measure_submit(payload: WebMeasureSubmit, request: Request):
    _web_measure_enabled()
    _check_measure_origin(request)
    _web_measure_rate_limit(request, "submit")
    if payload.consent is not True:
        raise HTTPException(status_code=422, detail="Açık rıza gereklidir.")
    config = load_config()
    allowed = [normalize_zone_name(item) for item in config.get("zones", []) if isinstance(item, str)]
    from backend.public_api import _make_slugs
    slug_map = _make_slugs(allowed)
    zone = next((name for name, slug in slug_map.items() if slug == payload.zone), None)
    if zone is None:
        raise HTTPException(status_code=422, detail="Bilinmeyen bölge slug.")

    client_ip = get_direct_client_ip(request)
    confidence = 0.0
    if config.get("dev_mode", False) and client_ip in ("127.0.0.1", "::1", "localhost", "testclient"):
        confidence = 0.7
    else:
        try:
            ip = ip_address(client_ip)
            if any(ip in ip_network(cidr) for cidr in config.get("campus_ip_ranges", [])):
                confidence = 0.7
        except (ValueError, TypeError):
            confidence = 0.0
    if confidence == 0.0:
        return {"kaydedildi": False, "dogrulandi": False}
    building, floor = parse_building_floor(zone)
    try:
        device_hash = hash_device_id(token_bytes(16), config.get("hash_salt", ""))
        get_store().insert_measurement({
            "device_hash": device_hash, "source": "web", "ssid": None, "bssid": None,
            "rssi_dbm": None, "rtt_ms": payload.rtt_ms, "loss_pct": payload.loss_pct,
            "down_mbps": payload.down_mbps, "up_mbps": payload.up_mbps,
            "building": building, "floor": floor, "zone": zone,
            "campus_confidence": confidence, "is_verified": 1, "is_simulated": 0,
            "timestamp": datetime.now(timezone.utc).isoformat(), "verification_method": "server",
            "verification_note": None,
        })
    except Exception as error:
        raise HTTPException(status_code=500, detail="Kayıt sırasında sunucu iç hatası oluştu.") from error
    return {"kaydedildi": True, "dogrulandi": True}


@app.post("/measurements", status_code=201)
def create_measurement(
    measurement: MeasurementCreate,
    request: Request,
    x_api_key: Optional[str] = Header(default=None),
):
    """Yeni bir ölçüm kaydeder."""
    config = load_config()
    check_write_api_key(x_api_key, measurement.is_simulated, config)

    # Bölge kontrolü (config'teki zones listesinde olmalı; yoksa 422)
    allowed_zones = [
        normalize_zone_name(z)
        for z in config.get("zones", [])
        if isinstance(z, str) and normalize_zone_name(z)
    ]
    if not allowed_zones or measurement.zone not in allowed_zones:
        raise HTTPException(
            status_code=422,
            detail=(
                "Ayar dosyasında geçerli bölge tanımlanmamış."
                if not allowed_zones
                else f"Geçersiz bölge: '{measurement.zone}'. Tanımlı bölgelerden biri seçilmelidir."
            ),
        )

    # Building ve floor boşsa zone adından otomatik türet
    building = measurement.building
    floor = measurement.floor
    if not building or not floor:
        parsed_b, parsed_f = parse_building_floor(measurement.zone)
        building = building or parsed_b
        floor = floor or parsed_f

    # Cihaz hash'ini sunucu tarafındaki hash_salt ile HMAC-SHA256 yaparak sakla
    salt = config.get("hash_salt", "")
    try:
        stored_device_hash = hash_device_id(measurement.device_hash, salt)
    except ValueError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    # campus_confidence ve is_verified sunucuda hesaplanır
    if measurement.is_simulated == 0:
        # Gerçek ölçüm: İstemciden gelen güven ve doğrulama değerleri YOK SAYILIR.
        # IP modunda doğrudan bağlantı adresi kullanılır, forwarded başlıkları yok sayılır.
        client_ip = request.client.host if request.client else None
        campus_confidence = calculate_campus_confidence(client_ip, config, measurement.ssid)
        is_verified = 1 if campus_confidence >= 0.5 else 0
    else:
        # is_simulated == 1: Simülasyonun kampüs dışı test senaryolarını temsil edebilmesi için
        # gönderilen değerler olduğu gibi kabul edilir.
        campus_confidence = (
            measurement.campus_confidence
            if measurement.campus_confidence is not None
            else 1.0
        )
        is_verified = (
            measurement.is_verified
            if measurement.is_verified is not None
            else (1 if campus_confidence >= 0.5 else 0)
        )

    # Zaman damgası: boşsa sunucu anı (UTC)
    ts = measurement.timestamp or datetime.now(timezone.utc).isoformat()

    record = {
        "device_hash": stored_device_hash,
        "source": measurement.source,
        "ssid": measurement.ssid,
        "bssid": measurement.bssid,
        "rssi_dbm": measurement.rssi_dbm,
        "rtt_ms": measurement.rtt_ms,
        "loss_pct": measurement.loss_pct,
        "down_mbps": measurement.down_mbps,
        "up_mbps": measurement.up_mbps,
        "building": building,
        "floor": floor,
        "zone": measurement.zone,
        "campus_confidence": campus_confidence,
        "is_verified": is_verified,
        "is_simulated": measurement.is_simulated,
        "timestamp": ts,
        "verification_method": "server",
        "verification_note": None,
    }

    try:
        store = get_store()
        record_id = store.insert_measurement(record)
        return {"status": "created", "id": record_id}
    except Exception as error:
        is_database_lock = (
            error.__class__.__name__ == "OperationalError"
            and ("locked" in str(error).casefold() or "busy" in str(error).casefold())
        )
        if is_database_lock:
            raise HTTPException(
                status_code=503,
                detail="Veritabanı şu anda yoğun. Lütfen kısa süre sonra yeniden deneyin.",
                headers={"Retry-After": "1"},
            ) from error
        raise HTTPException(status_code=500, detail="Kayıt sırasında sunucu iç hatası oluştu.") from error


@app.get("/measurements")
def list_measurements(
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    is_simulated: Optional[int] = Query(default=None, description="0: Gerçek, 1: Simüle"),
    zone: Optional[str] = Query(default=None, description="Bölge filtresi"),
    x_api_key: Optional[str] = Header(default=None),
):
    """Paylaşılan anahtarla yetkilendirilmiş isteklere ölçümleri döner."""
    check_api_key(x_api_key)
    store = get_store()
    return store.fetch_measurements(
        is_simulated=is_simulated,
        zone=zone,
        limit=limit,
        offset=offset,
    )


class _MimeFixedStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if path.endswith(".js"):
            response.headers["content-type"] = "application/javascript; charset=utf-8"
        elif path.endswith(".css"):
            response.headers["content-type"] = "text/css; charset=utf-8"
        return response


app.mount(
    "/assets",
    _MimeFixedStaticFiles(directory=WEB_DIR / "assets", check_dir=True),
    name="web-assets",
)


from backend.public_api import (
    public_best_spot,
    public_campus_map,
    public_summary,
    public_zone_detail,
    public_zones,
)

app.add_api_route("/api/public/summary", public_summary, methods=["GET"], include_in_schema=True)
app.add_api_route("/api/public/zones", public_zones, methods=["GET"], include_in_schema=True)
app.add_api_route("/api/public/zones/{slug}", public_zone_detail, methods=["GET"], include_in_schema=True)
app.add_api_route("/api/public/campus-map", public_campus_map, methods=["GET"], include_in_schema=True)
app.add_api_route("/api/public/best-spot", public_best_spot, methods=["GET"], include_in_schema=True)


MAX_ADMIN_LOGIN_BODY_BYTES = 2048


class AdminLoginRequest(BaseModel):
    """Yönetici giriş isteği modeli."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=256)


@app.post("/api/admin/login")
async def admin_login(request: Request):
    """Yönetici kimliğini doğrular ve oturum çerezi ile CSRF belirteci döner."""
    raw_body = await request.body()
    if len(raw_body) > MAX_ADMIN_LOGIN_BODY_BYTES:
        raise HTTPException(status_code=413, detail="İstek gövdesi çok büyük.")

    try:
        parsed_json = json.loads(raw_body.decode("utf-8"))
        login_data = AdminLoginRequest.model_validate(parsed_json)
    except (UnicodeDecodeError, json.JSONDecodeError, ValidationError) as error:
        raise HTTPException(status_code=422, detail="Geçersiz giriş verisi.") from error

    client_ip = get_direct_client_ip(request)
    locked, retry_after = login_rate_limiter.check_locked(login_data.username, client_ip)
    if locked:
        return JSONResponse(
            status_code=429,
            content={"detail": "Çok fazla başarısız giriş denemesi. Lütfen daha sonra tekrar deneyin."},
            headers={"Retry-After": str(retry_after)},
        )

    config = load_config()
    if not verify_admin_credentials(login_data.username, login_data.password, config):
        login_rate_limiter.record_failure(login_data.username, client_ip)
        if auth_module.LOGIN_FAILURE_DELAY_SECONDS > 0:
            await asyncio.sleep(auth_module.LOGIN_FAILURE_DELAY_SECONDS)
        raise HTTPException(status_code=401, detail="Kullanıcı adı veya şifre hatalı.")

    login_rate_limiter.reset(login_data.username, client_ip)
    session_hours = float(config.get("session_hours", 8))
    session_id, csrf_token = session_store.create_session(login_data.username, session_hours)
    secure_cookie = bool(config.get("secure_cookies", False))

    response = JSONResponse(
        status_code=200,
        content={"username": login_data.username, "csrf_token": csrf_token},
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_id,
        httponly=True,
        samesite="strict",
        path="/",
        secure=secure_cookie,
    )
    return response


@app.post("/api/admin/logout")
def admin_logout(session: dict = Depends(require_admin_csrf)):
    """Yönetici oturumunu sunucudan siler ve çerezi temizler."""
    session_store.delete_session(session["session_id"])
    secure_cookie = bool(load_config().get("secure_cookies", False))
    response = JSONResponse(status_code=200, content={"status": "ok"})
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="strict",
        secure=secure_cookie,
    )
    return response


@app.get("/api/admin/me")
def admin_me(session: dict = Depends(require_admin_session)):
    """Geçerli oturumun kullanıcı adını ve CSRF belirtecini döner."""
    return {"username": session["username"], "csrf_token": session["csrf_token"]}


@app.get("/api/admin/ping")
def admin_ping(session: dict = Depends(require_admin_session)):
    """Oturum zorunluluğunu doğrulayan basit yönetici ucu."""
    return {"status": "ok", "username": session["username"]}


from backend.admin_api import (
    admin_aps,
    admin_data_quality,
    admin_issues,
    admin_llm_report,
    admin_overview,
    admin_trends,
    admin_update_issue_status,
)

app.add_api_route("/api/admin/overview", admin_overview, methods=["GET"], include_in_schema=True)
app.add_api_route("/api/admin/issues", admin_issues, methods=["GET"], include_in_schema=True)
app.add_api_route("/api/admin/issues/{issue_id}", admin_update_issue_status, methods=["PATCH"], include_in_schema=True)
app.add_api_route("/api/admin/trends", admin_trends, methods=["GET"], include_in_schema=True)
app.add_api_route("/api/admin/aps", admin_aps, methods=["GET"], include_in_schema=True)
app.add_api_route("/api/admin/data-quality", admin_data_quality, methods=["GET"], include_in_schema=True)
app.add_api_route("/api/admin/llm-report", admin_llm_report, methods=["GET"], include_in_schema=True)

