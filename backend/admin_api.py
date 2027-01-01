"""Oturum zorunlu yönetici veri uçları (salt okunur analiz + sorun durumu kaydı)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import threading
import time
from typing import Any, Literal, Optional

from fastapi import Depends, HTTPException, Query
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from analytics.anomaly import detect_anomalies
from analytics.data import load_measurements
from analytics.forecast import evaluate_forecast, predict_seasonal_rtt
from analytics.rules import calculate_zone_scores, diagnose_issues
from analytics.summary import build_ap_alias_map, mask_issues_bssids
from backend.auth import require_admin_csrf, require_admin_session
from backend.config import BASE_DIR, load_config
from backend.public_api import _make_slugs
from project_utils import normalize_zone_name
from storage import get_store

_CACHE_SECONDS = 60
_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_lock = threading.Lock()

_SEVERITY_ORDER = {"yuksek": 0, "orta": 1, "dusuk": 2}
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def clear_admin_memory() -> None:
    """Testlerde yönetici analiz önbelleğini temizler."""
    with _lock:
        _cache.clear()


class IssueStatusUpdate(BaseModel):
    """Sorun durumu güncelleme gövde modeli."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["acik", "inceleniyor", "cozuldu"]
    note: Optional[str] = Field(default=None, max_length=300)


def _detect_env_data_type(config: dict, counts: dict[str, int]) -> str:
    """public_data ayarını kullanmadan ortamdaki DB'nin veri türünü belirler."""
    sim_count = int(counts.get("simulated", 0))
    real_count = int(counts.get("real", 0))
    if real_count > 0 and sim_count == 0:
        return "real"
    if sim_count > 0 and real_count == 0:
        return "simulated"
    if real_count > 0 and sim_count > 0:
        return "all"
    if config.get("verification_mode") == "ssid":
        return "real"
    return "simulated"


def _issue_id(tur: str, zone: str, ap_alias: str | None, time_window: str) -> str:
    raw = f"{tur}|{zone}|{ap_alias or ''}|{time_window}"
    return sha256(raw.encode("utf-8")).hexdigest()[:12]


def _build_admin_snapshot(config: dict) -> dict[str, Any]:
    store = get_store(config)
    counts = store.count_summary("all")
    data_type = _detect_env_data_type(config, counts)
    try:
        frame, metadata = load_measurements(data_type=data_type, verified_only=True)
    except FileNotFoundError:
        frame = pd.DataFrame()
        metadata = {"min_time": None, "max_time": None}

    alias_map = build_ap_alias_map(frame)
    scores = calculate_zone_scores(frame, config)
    raw_issues = mask_issues_bssids(diagnose_issues(frame, config), alias_map)
    raw_anomalies = mask_issues_bssids(detect_anomalies(frame, config), alias_map)
    forecast = evaluate_forecast(frame, config)

    zones = sorted(
        set(
            normalize_zone_name(z)
            for z in config.get("zones", [])
            if isinstance(z, str) and z.strip()
        )
    )
    slugs = _make_slugs(zones)

    base_issues: list[dict[str, Any]] = []
    for item in raw_issues:
        issue_type = str(item.get("type") or "")
        tur = str(item.get("title") or issue_type)
        severity = "yuksek" if issue_type == "faulty_ap" or tur.casefold() == "arızalı erişim noktası" else "orta"
        zone = normalize_zone_name(str(item.get("zone") or ""))
        ap_alias = item.get("bssid") or None
        time_window = str(item.get("time_window") or "")
        base_issues.append({
            "issue_id": _issue_id(tur, zone, ap_alias, time_window),
            "tur": tur,
            "bolge_slug": slugs.get(zone, ""),
            "bolge_adi": zone,
            "ap_takma_adi": ap_alias,
            "zaman_penceresi": time_window,
            "kanit": str(item.get("details") or ""),
            "onem": severity,
        })

    for item in raw_anomalies:
        metric = str(item.get("metric") or "rtt_ms")
        tur = f"Anomali: {metric}"
        zone = normalize_zone_name(str(item.get("zone") or ""))
        ap_alias = item.get("bssid") or None
        time_window = str(item.get("time_window") or "")
        base_issues.append({
            "issue_id": _issue_id(tur, zone, ap_alias, time_window),
            "tur": tur,
            "bolge_slug": slugs.get(zone, ""),
            "bolge_adi": zone,
            "ap_takma_adi": ap_alias,
            "zaman_penceresi": time_window,
            "kanit": str(item.get("details") or ""),
            "onem": "dusuk",
        })

    valid_scores = [float(s["score"]) for s in scores if s.get("score") is not None]
    kampus_skoru = round(float(pd.Series(valid_scores).median()), 1) if valid_scores else None

    zone_hour_table = []
    for zone in zones:
        hourly: list[float | None] = []
        if not frame.empty and "zone" in frame.columns and "rtt_ms" in frame.columns:
            zdf = frame[(frame["zone"] == zone) & (~frame["is_weekend"]) & frame["rtt_ms"].notna()]
            for hour in range(24):
                vals = zdf[zdf["hour"] == hour]["rtt_ms"]
                hourly.append(round(float(vals.median()), 1) if len(vals) >= 3 else None)
        else:
            hourly = [None] * 24
        zone_hour_table.append({
            "slug": slugs.get(zone, ""),
            "ad": zone,
            "saatlik_medyan_gecikme_ms": hourly,
        })

    ap_rows: list[dict[str, Any]] = []
    ap_loss_threshold = float(config.get("analytics", {}).get("ap_loss_threshold_pct", 8.0))
    if not frame.empty and "bssid" in frame.columns:
        ap_df = frame[frame["bssid"].notna()].copy()
        for raw_bssid, alias in sorted(alias_map.items(), key=lambda kv: kv[1]):
            sub = ap_df[ap_df["bssid"] == raw_bssid]
            if sub.empty:
                continue
            top_zone = normalize_zone_name(str(sub["zone"].mode().iloc[0])) if "zone" in sub.columns and not sub["zone"].dropna().empty else ""
            loss_vals = sub["loss_pct"].dropna() if "loss_pct" in sub.columns else pd.Series(dtype=float)
            ap_rows.append({
                "ap_takma_adi": alias,
                "bolge_slug": slugs.get(top_zone, ""),
                "bolge_adi": top_zone,
                "medyan_kayip_pct": round(float(loss_vals.median()), 2) if not loss_vals.empty else None,
                "ornek_sayisi": int(len(sub)),
                "esik_kayip_pct": ap_loss_threshold,
            })

    return {
        "veri_turu": data_type,
        "counts": counts,
        "frame": frame,
        "metadata": metadata,
        "zones": zones,
        "slugs": slugs,
        "kampus_skoru": kampus_skoru,
        "zone_hour_table": zone_hour_table,
        "base_issues": base_issues,
        "forecast": forecast,
        "ap_rows": ap_rows,
        "ap_loss_threshold": ap_loss_threshold,
    }


def _get_snapshot(config: dict) -> dict[str, Any]:
    db_key = str(Path(str(config.get("database_path", "data/netnabiz.db"))).resolve())
    counts = get_store(config).count_summary("all")
    data_type = _detect_env_data_type(config, counts)
    cache_key = (db_key, data_type)
    now = time.monotonic()
    with _lock:
        cached = _cache.get(cache_key)
        if cached and now - cached[0] < _CACHE_SECONDS:
            return cached[1]
    snapshot = _build_admin_snapshot(config)
    with _lock:
        _cache[cache_key] = (now, snapshot)
    return snapshot


def _merge_issue_statuses(base_issues: list[dict[str, Any]], config: dict) -> list[dict[str, Any]]:
    """Önbellekten bağımsız olarak her istekte güncel sorun durumlarını birleştirir."""
    statuses = get_store(config).get_issue_statuses()
    merged = []
    for item in base_issues:
        saved = statuses.get(item["issue_id"])
        merged.append({
            **item,
            "durum": saved["status"] if saved else "acik",
            "not": saved["note"] if saved else None,
            "guncelleme_zamani": saved["updated_at"] if saved else None,
        })
    return merged


def admin_overview(_session: dict = Depends(require_admin_session)) -> dict[str, Any]:
    """Yönetici genel bakış KPI'ları, bölge × saat tablosu ve öncelikli sorunları döner."""
    config = load_config()
    snap = _get_snapshot(config)
    merged_issues = _merge_issue_statuses(snap["base_issues"], config)
    open_count = sum(1 for item in merged_issues if item["durum"] == "acik" and item["onem"] in ("yuksek", "orta"))
    statistical_count = sum(1 for item in merged_issues if item["durum"] == "acik" and item["onem"] == "dusuk")
    prioritized = sorted(
        merged_issues,
        key=lambda item: (
            1 if item["durum"] == "cozuldu" else 0,
            _SEVERITY_ORDER.get(item["onem"], 9),
        ),
    )[:3]
    counts = snap["counts"]
    return {
        "veri_turu": snap["veri_turu"],
        "kpi": {
            "kampus_skoru": snap["kampus_skoru"],
            "acik_sorun_sayisi": open_count,
            "istatistiksel_sapma_sayisi": statistical_count,
            "toplam_olcum": int(counts.get("total", 0)),
            "elle_dogrulanan_sayisi": int(counts.get("manual_verified", 0)),
        },
        "bolge_saat_tablosu": snap["zone_hour_table"],
        "oncelikli_sorunlar": prioritized,
    }


def admin_issues(
    status: Optional[Literal["acik", "inceleniyor", "cozuldu"]] = Query(default=None),
    _session: dict = Depends(require_admin_session),
) -> dict[str, Any]:
    """Kural teşhislerini ve anomalileri güncel durumlarıyla listeler."""
    config = load_config()
    snap = _get_snapshot(config)
    merged = _merge_issue_statuses(snap["base_issues"], config)
    if status is not None:
        merged = [item for item in merged if item["durum"] == status]
    return {"veri_turu": snap["veri_turu"], "sorunlar": merged}


def admin_update_issue_status(
    issue_id: str,
    body: IssueStatusUpdate,
    _session: dict = Depends(require_admin_csrf),
) -> dict[str, Any]:
    """Bir sorunun durumunu ve temizlenmiş düz metin notunu günceller."""
    config = load_config()
    snap = _get_snapshot(config)
    valid_ids = {item["issue_id"] for item in snap["base_issues"]}
    if issue_id not in valid_ids:
        raise HTTPException(status_code=404, detail="Sorun kaydı bulunamadı.")

    cleaned_note: Optional[str] = None
    if body.note is not None:
        stripped = _CONTROL_CHARS_RE.sub("", body.note).strip()
        cleaned_note = stripped if stripped else None

    updated_at = datetime.now(timezone.utc).isoformat()
    saved = get_store(config).set_issue_status(issue_id, body.status, cleaned_note, updated_at)
    return saved


def admin_trends(
    zone: str = Query(..., min_length=1),
    metric: Literal["latency", "loss", "download"] = Query(default="latency"),
    days: int = Query(default=14, ge=1, le=30),
    _session: dict = Depends(require_admin_session),
) -> dict[str, Any]:
    """Seçilen bölge ve metrik için saatlik/günlük trend ve tahmin karşılaştırması döner."""
    config = load_config()
    snap = _get_snapshot(config)
    slug_to_zone = {slug: name for name, slug in snap["slugs"].items()}
    zone_name = slug_to_zone.get(zone)
    if not zone_name:
        raise HTTPException(status_code=404, detail="Bölge bulunamadı.")

    col_map = {"latency": "rtt_ms", "loss": "loss_pct", "download": "down_mbps"}
    col = col_map[metric]
    frame: pd.DataFrame = snap["frame"]

    hourly_weekday: list[float | None] = [None] * 24
    hourly_weekend: list[float | None] = [None] * 24
    daily_series: list[dict[str, Any]] = []

    if not frame.empty and col in frame.columns:
        zdf = frame[(frame["zone"] == zone_name) & frame[col].notna()].copy()
        for weekend, target in ((False, hourly_weekday), (True, hourly_weekend)):
            sub = zdf[zdf["is_weekend"] == weekend]
            for hour in range(24):
                vals = sub[sub["hour"] == hour][col]
                if not vals.empty:
                    target[hour] = round(float(vals.median()), 2)

        if not zdf.empty:
            grouped = zdf.groupby("day_str")[col].median().sort_index()
            for day_str, val in grouped.tail(days).items():
                daily_series.append({"tarih": str(day_str), "deger": round(float(val), 2)})

    forecast_item = next(
        (
            item
            for item in snap["forecast"].get("zone_comparison", [])
            if normalize_zone_name(str(item.get("zone", ""))) == zone_name
        ),
        None,
    )
    forecast_out = None
    if metric == "latency" and not frame.empty:
        zone_rows = frame[(frame["zone"] == zone_name) & frame["rtt_ms"].notna()].copy()
        last_day = zone_rows["day_str"].max() if not zone_rows.empty else None
        if last_day:
            final_day = pd.to_datetime(last_day)
            test_rows = zone_rows[pd.to_datetime(zone_rows["day_str"]) >= final_day - pd.Timedelta(days=2)]
            actual: list[float | None] = [None] * 24
            predicted: list[float | None] = [None] * 24
            for hour in range(24):
                vals = test_rows[(test_rows["hour"] == hour) & (test_rows["is_weekend"] == False)]["rtt_ms"]
                if len(vals) >= 3:
                    actual[hour] = round(float(vals.median()), 2)
                    estimate = predict_seasonal_rtt(frame, zone_name, False, hour)
                    predicted[hour] = round(float(estimate), 2) if estimate is not None else None
            pairs = [(a, p) for a, p in zip(actual, predicted) if a is not None and p is not None]
            forecast_out = {"gercek": actual, "tahmin": predicted, "mae": round(sum(abs(a-p) for a,p in pairs) / len(pairs), 2) if pairs else None}

    return {
        "veri_turu": snap["veri_turu"],
        "bolge_slug": zone,
        "bolge_adi": zone_name,
        "metrik": metric,
        "gun_sayisi": days,
        "saatlik_medyan": {"hafta_ici": hourly_weekday, "hafta_sonu": hourly_weekend},
        "gunluk_medyan": daily_series,
        "tahmin": forecast_out,
    }


def admin_aps(_session: dict = Depends(require_admin_session)) -> dict[str, Any]:
    """AP takma adı bazında medyan kayıp ve örnek sayılarını döner."""
    config = load_config()
    snap = _get_snapshot(config)
    return {
        "veri_turu": snap["veri_turu"],
        "esik_kayip_pct": snap["ap_loss_threshold"],
        "erisim_noktalari": snap["ap_rows"],
    }


def admin_data_quality(_session: dict = Depends(require_admin_session)) -> dict[str, Any]:
    """Kayıt sayıları, doğrulama dağılımı ve bölge kapsama eksiklerini döner."""
    config = load_config()
    snap = _get_snapshot(config)
    counts = snap["counts"]
    frame: pd.DataFrame = snap["frame"]

    ilk_olcum = None
    son_olcum = None
    if not frame.empty and "timestamp" in frame.columns:
        ts_sorted = frame["timestamp"].dropna().astype(str).sort_values()
        if not ts_sorted.empty:
            ilk_olcum = str(ts_sorted.iloc[0])
            son_olcum = str(ts_sorted.iloc[-1])

    bolgeler = []
    for zone in snap["zones"]:
        if not frame.empty and "zone" in frame.columns:
            zdf = frame[frame["zone"] == zone].copy()
        else:
            zdf = pd.DataFrame()
        olcum_sayisi = int(len(zdf))
        if not zdf.empty and "dt_utc" in zdf.columns:
            dt_tr = pd.to_datetime(zdf["dt_utc"], utc=True) + timedelta(hours=3)
            farkli_gun = int(dt_tr.dt.strftime("%Y-%m-%d").nunique())
            hours_tr = dt_tr.dt.hour
            slots = {
                "sabah": int(((hours_tr >= 6) & (hours_tr < 11)).sum()),
                "ogle": int(((hours_tr >= 11) & (hours_tr < 14)).sum()),
                "ogleden_sonra": int(((hours_tr >= 14) & (hours_tr < 18)).sum()),
                "aksam": int(((hours_tr >= 18) & (hours_tr <= 23)).sum()),
            }
        else:
            farkli_gun = 0
            slots = {"sabah": 0, "ogle": 0, "ogleden_sonra": 0, "aksam": 0}

        eksikler = []
        if olcum_sayisi < 30:
            eksikler.append(f"30 ölçüm hedefi için {30 - olcum_sayisi} eksik")
        if farkli_gun < 3:
            eksikler.append(f"3 farklı gün hedefi için {3 - farkli_gun} gün eksik")
        missing_slots = [name for name, cnt in slots.items() if cnt == 0]
        if missing_slots:
            eksikler.append("Eksik saat dilimleri: " + ", ".join(missing_slots))

        bolgeler.append({
            "slug": snap["slugs"].get(zone, ""),
            "ad": zone,
            "olcum_sayisi": olcum_sayisi,
            "farkli_gun_sayisi": farkli_gun,
            "saat_dilimi_kapsami": slots,
            "eksikler": eksikler,
        })

    return {
        "veri_turu": snap["veri_turu"],
        "sayilar": {
            "toplam": int(counts.get("total", 0)),
            "simule": int(counts.get("simulated", 0)),
            "gercek": int(counts.get("real", 0)),
            "sunucu_dogrulamasi": int(counts.get("server_verified", 0)),
            "elle_dogrulama": int(counts.get("manual_verified", 0)),
            "dogrulanmamis": int(counts.get("unverified", 0)),
        },
        "ilk_olcum": ilk_olcum,
        "son_olcum": son_olcum,
        "bolgeler": bolgeler,
    }


def admin_llm_report(
    _session: dict = Depends(require_admin_session),
    reports_dir: Optional[Path] = None,
) -> dict[str, Any]:
    """Kayıtlı en son gerçek (mocked olmayan) LLM raporunu döner; modeli çağırmaz."""
    folder = reports_dir or (BASE_DIR / "data" / "llm_reports")
    candidates: list[dict[str, Any]] = []
    if folder.exists():
        for path in sorted(folder.glob("*.json")):
            if path.name == "injection_result.json":
                continue
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(record, dict) or record.get("mocked") is not False:
                continue
            candidates.append(record)

    if not candidates:
        return {"var": False}

    latest = max(candidates, key=lambda item: str(item.get("created_at") or ""))
    injection_status = None
    inj_file = folder / "injection_result.json"
    if inj_file.exists():
        try:
            inj = json.loads(inj_file.read_text(encoding="utf-8"))
            if isinstance(inj, dict) and inj.get("mocked") is False:
                injection_status = inj.get("injection_status")
        except (OSError, json.JSONDecodeError):
            injection_status = None

    return {
        "var": True,
        "veri_turu": latest.get("data_type"),
        "model": latest.get("model"),
        "sure_sn": latest.get("duration_seconds"),
        "uretim_zamani": latest.get("created_at"),
        "rapor_metni": latest.get("report_text"),
        "dogrulama": latest.get("validation"),
        "enjeksiyon": injection_status,
    }
