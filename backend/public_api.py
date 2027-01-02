"""Anonim, salt okunur öğrenci API'si."""

from hashlib import sha256
import re
import threading
import time
import unicodedata
from typing import Any

import pandas as pd
from fastapi import HTTPException, Request

from analytics.data import load_measurements
from analytics.forecast import compute_participation_density, predict_seasonal_rtt
from analytics.rules import calculate_zone_scores
from backend.config import load_config
from dashboard.helpers import get_score_badge
from project_utils import normalize_zone_name, parse_building_floor

_CACHE_SECONDS = 60
_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_rate_windows: dict[str, tuple[int, int]] = {}
_lock = threading.Lock()


def clear_public_memory() -> None:
    """Testlerde yalnızca bellekteki önbellek ve istek sayaçlarını temizler."""
    with _lock:
        _cache.clear()
        _rate_windows.clear()


def _check_rate_limit(request: Request) -> None:
    """İstemci adresini yalnızca işlem belleğinde tutarak dakikada 60 istek sınırlar."""
    host = request.client.host if request.client else "unknown"
    now = time.monotonic()
    window = int(now // 60)
    with _lock:
        for old_host, (old_window, _count) in list(_rate_windows.items()):
            if window - old_window > 1:
                _rate_windows.pop(old_host, None)
        old_window, count = _rate_windows.get(host, (window, 0))
        if old_window != window:
            old_window, count = window, 0
        if count >= 60:
            retry_after = max(1, 60 - int(now % 60))
            raise HTTPException(status_code=429, detail="İstek sınırı aşıldı.", headers={"Retry-After": str(retry_after)})
        _rate_windows[host] = (old_window, count + 1)


def _slug_base(value: str) -> str:
    translations = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u"})
    normalized = unicodedata.normalize("NFKD", value.casefold().translate(translations))
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return slug or "bolge"


def _make_slugs(zones: list[str]) -> dict[str, str]:
    bases: dict[str, list[str]] = {}
    for zone in sorted(set(zones)):
        bases.setdefault(_slug_base(zone), []).append(zone)
    result: dict[str, str] = {}
    for base, names in bases.items():
        for name in names:
            result[name] = base if len(names) == 1 else f"{base}-{sha256(name.encode('utf-8')).hexdigest()[:8]}"
    return result


def _area_name(zone: str, building: str, floor: str) -> str:
    """Bina ve katı ortak yardımcıdan alıp kalan bölümü alan adı yapar."""
    parts = normalize_zone_name(zone).split()
    building_parts = building.split()
    index = len(building_parts)
    if parts and parts[0].casefold() == "bilinmiyor":
        index = 0
    if index < len(parts) and parts[index].casefold() in {"1.", "2.", "3.", "4.", "5.", "zemin", "giriş", "bodrum", "asma"}:
        index += 1
        if index < len(parts) and parts[index].casefold() == "kat":
            index += 1
    area = " ".join(parts[index:]).strip()
    return area or normalize_zone_name(zone)


def _status(score: float | None, config: dict) -> tuple[str, str]:
    _color, label, _hex = get_score_badge(score, config)
    if score is None:
        return "veri-yok", "Veri yetersiz"
    return {"İyi": ("iyi", "İyi"), "Orta": ("orta", "Orta"), "Zayıf": ("zayif", "Zayıf")}[label]


def _bucket(count: int) -> str:
    if count < 20:
        return "20'den az"
    if count < 50:
        return "20-49"
    return "50+"


def _build_snapshot(config: dict) -> dict[str, Any]:
    data_type = config.get("public_data", "simulated")
    try:
        frame, metadata = load_measurements(data_type=data_type, verified_only=True)
    except FileNotFoundError:
        frame = pd.DataFrame()
        metadata = {"max_time": None}

    scores = calculate_zone_scores(frame, config)
    score_by_zone = {item["zone"]: item for item in scores}
    zones = sorted(set(normalize_zone_name(zone) for zone in config.get("zones", []) if isinstance(zone, str) and zone.strip()))
    slugs = _make_slugs(zones)
    min_samples = int(config.get("analytics", {}).get("min_samples", 20))
    public_zones = []

    for zone in zones:
        item = score_by_zone.get(zone, {"score": None, "sample_count": 0})
        count = int(item.get("sample_count", 0))
        enough = count >= min_samples and item.get("score") is not None
        score = item.get("score") if enough else None
        status, label = _status(score, config)
        building, floor = parse_building_floor(zone)
        area = _area_name(zone, building, floor)
        public_zones.append({
            "slug": slugs[zone], "ad": zone, "bina": building, "kat": floor, "alan": area,
            "skor": score, "durum": status, "etiket": label,
            "medyan_gecikme_ms": item.get("median_rtt_ms") if enough else None,
            "medyan_indirme_mbps": item.get("median_down_mbps") if enough else None,
            "medyan_sinyal_dbm": item.get("median_signal_dbm") if enough else None,
            "olcum_kovasi": _bucket(count), "veri_turu": data_type,
        })

    scored = [item for item in public_zones if item["skor"] is not None]
    campus_score = round(float(pd.Series([item["skor"] for item in scored]).median()), 1) if scored else None
    campus_status, campus_label = _status(campus_score, config)
    if campus_score is None:
        campus_label = "Veri yok"
    best = max(scored, key=lambda item: item["skor"]) if scored else None
    weak = min(scored, key=lambda item: item["skor"]) if scored else None
    participation = compute_participation_density(frame, config) if not frame.empty else {"hourly_distribution": {}}
    peak = participation.get("peak_hour")
    if peak in (None, "-"):
        distribution = participation.get("hourly_distribution", {})
        peak = max(distribution, key=distribution.get) if distribution and max(distribution.values()) else None
    highlights = []
    if best:
        highlights.append(f"En iyi bölge: {best['ad']} (skor {best['skor']:.1f}).")
    else:
        highlights.append("Yeterli doğrulanmış ölçüm olmadığı için en iyi bölge hesaplanamadı.")
    if weak and weak["skor"] < float(config.get("analytics", {}).get("score_yellow", 50.0)):
        highlights.append(f"Dikkat: {weak['ad']} bölgesinde skor düşük.")
    else:
        highlights.append("Yeterli veride zayıf skor sınıfında bölge görünmüyor.")
    highlights.append(f"En yoğun ölçüm katılım saati: {peak}." if peak else "Ölçüm katılımı için yeterli veri yok.")
    max_time = metadata.get("max_time")
    updated = max_time.strftime("%Y-%m-%d saat %H:00") if max_time is not None else None
    # Önbellekte yalnızca saatlik grafik için gereken alanları tut; cihaz ve ağ
    # tanımlayıcıları bu genel API'nin belleğinde de gereksiz yere kalmasın.
    public_frame = frame[["zone", "rtt_ms", "hour", "is_weekend"]].copy() if not frame.empty else frame
    return {"veri_turu": data_type, "web_olcum_acik": bool(config.get("web_measure_enabled", False)), "bolgeler": public_zones, "kampus_skoru": campus_score,
            "kampus_durum": campus_status, "kampus_etiket": campus_label,
            "en_iyi_bolge": best["ad"] if best else None, "one_cikanlar": highlights,
            "son_guncelleme": updated, "_frame": public_frame}


def _snapshot() -> dict[str, Any]:
    config = load_config()
    data_type = config.get("public_data", "simulated")
    cache_key = f"{data_type}|{config.get('database_path', '')}"
    now = time.monotonic()
    with _lock:
        cached = _cache.get(cache_key)
        if cached and now - cached[0] < _CACHE_SECONDS:
            return cached[1]
    snapshot = _build_snapshot(config)
    with _lock:
        _cache[cache_key] = (now, snapshot)
    return snapshot


def _public_zone_detail(snapshot: dict[str, Any], zone: dict[str, Any]) -> dict[str, Any]:
    result = dict(zone)
    frame = snapshot["_frame"]
    rows = frame[frame["zone"] == zone["ad"]] if not frame.empty else frame
    hourly: dict[str, list[float | None]] = {}
    quiet = busy = None
    for weekend, key in ((False, "hafta_ici"), (True, "hafta_sonu")):
        values: list[float | None] = []
        eligible: list[tuple[int, float]] = []
        for hour in range(24):
            if zone["skor"] is None or rows.empty:
                count = 0
                median = None
            else:
                hour_rows = rows[(rows["is_weekend"] == weekend) & (rows["hour"] == hour)]["rtt_ms"].dropna()
                count = len(hour_rows)
                median = round(float(hour_rows.median()), 1) if count >= 3 else None
            values.append(median)
            if median is not None:
                eligible.append((hour, median))
        hourly[key] = values
        if eligible:
            quiet_hour = min(eligible, key=lambda entry: entry[1])[0]
            busy_hour = max(eligible, key=lambda entry: entry[1])[0]
            quiet = f"{quiet_hour:02d}:00-{(quiet_hour + 1) % 24:02d}:00"
            busy = f"{busy_hour:02d}:00-{(busy_hour + 1) % 24:02d}:00"
    result["saatlik_medyan_gecikme_ms"] = hourly
    result["en_sakin_saat_araligi"] = quiet
    result["en_yogun_saat_araligi"] = busy
    return result


def public_summary(request: Request) -> dict[str, Any]:
    _check_rate_limit(request)
    snapshot = _snapshot()
    return {key: snapshot[key] for key in ("kampus_skoru", "kampus_durum", "kampus_etiket",
                                           "en_iyi_bolge", "one_cikanlar", "veri_turu", "son_guncelleme", "web_olcum_acik")}


def public_zones(request: Request) -> list[dict[str, Any]]:
    _check_rate_limit(request)
    return _snapshot()["bolgeler"]


def public_zone_detail(slug: str, request: Request) -> dict[str, Any]:
    _check_rate_limit(request)
    snapshot = _snapshot()
    zone = next((item for item in snapshot["bolgeler"] if item["slug"] == slug), None)
    if zone is None:
        raise HTTPException(status_code=404, detail="Bölge bulunamadı.")
    return _public_zone_detail(snapshot, zone)


def public_campus_map(request: Request) -> dict[str, Any]:
    _check_rate_limit(request)
    hierarchy: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for zone in _snapshot()["bolgeler"]:
        hierarchy.setdefault(zone["bina"], {}).setdefault(zone["kat"], []).append(
            {"slug": zone["slug"], "ad": zone["ad"], "skor": zone["skor"], "durum": zone["durum"], "etiket": zone["etiket"]}
        )
    return {"binalar": [{"ad": building, "katlar": [{"ad": floor, "bolgeler": zones} for floor, zones in floors.items()]}
                        for building, floors in hierarchy.items()], "veri_turu": _snapshot()["veri_turu"]}


def public_best_spot(day: str, hour: int, request: Request) -> dict[str, Any] | None:
    _check_rate_limit(request)
    if day not in ("weekday", "weekend") or not 0 <= hour <= 23:
        raise HTTPException(status_code=422, detail="day weekday/weekend, hour 0-23 olmalıdır.")
    snapshot = _snapshot()
    frame = snapshot["_frame"]
    candidates = []
    for zone in snapshot["bolgeler"]:
        if zone["skor"] is None:
            continue
        estimate = predict_seasonal_rtt(frame, zone["ad"], day == "weekend", hour)
        if estimate is not None:
            candidates.append((estimate, zone))
    if not candidates:
        return None
    estimate, zone = min(candidates, key=lambda row: (row[0], -row[1]["skor"]))
    return {"slug": zone["slug"], "ad": zone["ad"], "skor": zone["skor"],
            "durum": zone["durum"], "etiket": zone["etiket"],
            "tahmini_gecikme_ms": round(float(estimate), 1),
            "veri_turu": snapshot["veri_turu"]}
