"""Tez için analiz sonuçlarını güvenli ve tekrarlanabilir bir pakete dönüştürür."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import html
import importlib.metadata
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analytics.anomaly import detect_anomalies
from analytics.data import load_measurements
from analytics.evaluate import evaluate_detection
from analytics.forecast import compute_participation_density, evaluate_forecast
from analytics.rules import calculate_zone_scores, diagnose_issues
from backend.config import load_config
from dashboard.helpers import get_score_badge
from storage import get_store

PACKAGE_NAMES = ("fastapi", "uvicorn", "pydantic", "pytest", "httpx", "pandas", "streamlit")
MAC_RE = re.compile(r"(?i)(?<![0-9a-f])(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}(?![0-9a-f])")
IP_RE = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
LONG_HEX_RE = re.compile(r"(?i)(?<![0-9a-f])[0-9a-f]{32,}(?![0-9a-f])")

# Yalnızca paketleyicinin kendi ürettiği dosyalar yenileme sırasında temizlenir.
GENERATED_FILES = {
    "manifest.md", "tez_rakamlari.md", "veri_ozeti.csv", "veri_ozeti.md",
    "bolge_skorlari.csv", "bolge_skorlari.md", "bolge_skorlari.svg", "bolge_skorlari_grafik.md",
    "tespitler.csv", "tespitler.md", "tahmin.csv", "tahmin.md",
    "degerlendirme.csv", "degerlendirme.md", "degerlendirme_notu.md",
    "test_ve_guvenlik.csv", "test_ve_guvenlik.md", "yuk_testi.csv", "yuk_testi.md",
    "yuk_testi.svg", "yuk_testi_grafik.md", "llm.csv", "llm.md",
    "saatlik_gecikme.svg", "saatlik_gecikme.md", "saatlik_gecikme_grafik.md",
    "tahmin_mae.svg", "tahmin_mae.md", "tahmin_mae_grafik.md",
    "olcum_dagilimi.svg", "olcum_dagilimi.md", "olcum_dagilimi_grafik.md",
}


def _clear_previous_outputs(out: Path) -> None:
    """Önceki koşudan kalan, bu aracın bildiği çıktıları kaldırır."""
    for filename in GENERATED_FILES:
        candidate = out / filename
        if candidate.is_file():
            candidate.unlink()


def _fmt(value: object, digits: int = 2) -> str:
    """Eksik ve sayısal değerleri raporda sade biçimde gösterir."""
    if value is None or pd.isna(value):
        return "—"
    if isinstance(value, (float, int)):
        return f"{value:.{digits}f}"
    return str(value)


def _safe_text(value: object, denylist: list[str] | None = None) -> str:
    """Çıktılarda kişisel/ağ tanımlayıcılarını engeller ve metni kaçışlar."""
    text = str(value if value is not None else "—")
    for secret in denylist or []:
        if secret and len(secret) >= 3:
            text = re.sub(re.escape(secret), "[gizlendi]", text, flags=re.IGNORECASE)
    text = MAC_RE.sub("[MAC gizlendi]", text)
    text = IP_RE.sub("[IP gizlendi]", text)
    text = LONG_HEX_RE.sub("[gizli değer gizlendi]", text)
    return text


def privacy_scan(paths: list[Path], denylist: list[str] | None = None) -> list[str]:
    """Üretilen dosyalarda MAC, IP, uzun anahtar benzeri dizgi ve ağ adlarını arar."""
    findings: list[str] = []
    for path in paths:
        raw = path.read_text(encoding="utf-8", errors="replace")
        if MAC_RE.search(raw) or IP_RE.search(raw) or LONG_HEX_RE.search(raw):
            findings.append(f"{path.name}: MAC/IP/uzun onaltılık dizi bulundu")
        if any(s and len(s) >= 3 and s.casefold() in raw.casefold() for s in (denylist or [])):
            findings.append(f"{path.name}: ağ adı listesiyle eşleşme bulundu")
    return findings


def _md_table(headers: list[str], rows: list[dict], data_type: str) -> str:
    """Markdown tablosunu her satırda veri türü etiketiyle oluşturur."""
    full_headers = ["Veri türü", *headers]
    lines = ["| " + " | ".join(full_headers) + " |", "|" + "|".join(["---"] * len(full_headers)) + "|"]
    for row in rows:
        values = [data_type, *(row.get(h, "—") for h in headers)]
        values = [str(v).replace("|", "\\|").replace("\n", " ") for v in values]
        lines.append("| " + " | ".join(values) + " |")
    if not rows:
        lines.append("| " + " | ".join([data_type, *(["Veri yok"] + ["—"] * (len(headers) - 1))]) + " |")
    return "\n".join(lines)


def _write_table(out: Path, stem: str, title: str, headers: list[str], rows: list[dict], data_type: str, source: str, limitation: str) -> None:
    """Aynı tabloda hem CSV hem Markdown üretir."""
    safe_headers = ["veri_turu", "Kaynak", *headers]
    csv_path = out / f"{stem}.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=safe_headers, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({"veri_turu": data_type, "Kaynak": source, **row})
        if not rows:
            # Boş CSV'de bile veri türünü görünür tutan tek açıklama satırı.
            writer.writerow({"veri_turu": data_type, "Kaynak": source, safe_headers[2]: "Veri yok"})
    md = f"# {title} — Veri türü: {data_type}\n\n{_md_table(headers, rows, data_type)}\n\nKaynak: `{source}`.\n\nSınırlılık: {limitation}\n"
    (out / f"{stem}.md").write_text(md, encoding="utf-8")


def _svg_base(title: str, data_type: str, width: int, height: int) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img">',
        f"<title>{html.escape(title)} — Veri türü: {html.escape(data_type)}</title>",
        f'<rect width="{width}" height="{height}" fill="#f8fafc"/>',
        '<g font-family="system-ui, Segoe UI, sans-serif" fill="#172033">',
        f'<text x="28" y="34" font-size="20" font-weight="700">{html.escape(title)}</text>',
        f'<text x="28" y="58" font-size="12" fill="#475569">Veri türü: {html.escape(data_type)}</text>',
    ]


def _save_svg(out: Path, filename: str, title: str, data_type: str, body: list[str], caption: str, figure_number: int) -> None:
    lines = _svg_base(title, data_type, 960, 500) + body + ["</g>", "</svg>"]
    content = "\n".join(lines)
    ET.fromstring(content)
    (out / filename).write_text(content, encoding="utf-8")
    (out / f"{Path(filename).stem}_grafik.md").write_text(
        f"# Veri türü: {data_type}\n\nŞekil {figure_number}: {caption}\n", encoding="utf-8"
    )


def _chart_scores(out: Path, data_type: str, scores: list[dict], config: dict) -> None:
    body, items = [], [s for s in scores if s.get("score") is not None]
    for index, item in enumerate(items[:15]):
        y = 95 + index * 24
        _, label, color = get_score_badge(item["score"], config)
        width = max(0, min(600, float(item["score"]) * 6))
        body += [f'<text x="28" y="{y+14}" font-size="12">{html.escape(str(item["zone"]))}</text>',
                 f'<rect x="330" y="{y}" width="{width:.1f}" height="17" rx="4" fill="{color}"/>',
                 f'<text x="940" y="{y+14}" text-anchor="end" font-size="12">{float(item["score"]):.1f} — {html.escape(label)}</text>']
    if not items:
        body.append('<text x="30" y="100">Gösterilecek skor yok</text>')
    body.append('<text x="560" y="470" font-size="12">Sağlık skoru (0–100)</text>')
    _save_svg(out, "bolge_skorlari.svg", "Bölge sağlık skorları", data_type, body, "Bölge sağlık skorları; renk yanında durum etiketi de verilmiştir.", 1)


def _chart_hourly(out: Path, data_type: str, df: pd.DataFrame) -> None:
    body = ['<text x="28" y="76" font-size="11" fill="#475569">Düz çizgi: hafta içi · Kesikli çizgi: hafta sonu</text>']
    zones = sorted(df["zone"].dropna().unique()) if not df.empty and "zone" in df else []
    palette = ("#0f766e", "#7c3aed", "#2563eb", "#c2410c", "#be123c", "#475569")
    for zi, zone in enumerate(zones[:6]):
        zdf = df[(df.zone == zone) & df.rtt_ms.notna()]
        color = palette[zi % len(palette)]
        for weekend, dash in ((False, ""), (True, ' stroke-dasharray="5 4"')):
            slot = zdf[zdf.is_weekend == weekend].groupby("hour").rtt_ms.median()
            points = [f"{70 + h*34},{430 - min(295, float(val)*2):.1f}" for h, val in slot.items()]
            if len(points) > 1:
                body.append(f'<polyline fill="none" stroke="{color}"{dash} stroke-width="2" points="{" ".join(points)}"/>')
        lx, ly = 28 + (zi % 3) * 305, 95 + (zi // 3) * 16
        body.append(f'<text x="{lx}" y="{ly}" font-size="11" fill="{color}">■ {html.escape(str(zone))}</text>')
    body += ['<path d="M70 122 V430 H900" fill="none" stroke="#64748b"/>',
             '<text x="470" y="475" font-size="12">Saat (00–23)</text>',
             '<text transform="translate(22 300) rotate(-90)" font-size="12">Medyan gecikme (ms)</text>']
    if not zones:
        body.append('<text x="30" y="140">Gösterilecek ölçüm yok</text>')
    _save_svg(out, "saatlik_gecikme.svg", "Saatlik medyan gecikme", data_type, body, "Bölgelerin saatlik medyan gecikmesi; düz çizgi hafta içini, kesikli çizgi hafta sonunu gösterir.", 2)


def _chart_forecast(out: Path, data_type: str, forecast: dict) -> None:
    body = []
    for i, row in enumerate(forecast.get("zone_comparison", [])[:12]):
        y = 100 + i * 28
        x = 340
        s = max(0, min(250, float(row["mae_seasonal"]) * 4))
        b = max(0, min(250, float(row["mae_baseline"]) * 4))
        body += [f'<text x="28" y="{y+13}" font-size="11">{html.escape(str(row["zone"]))}</text>',
                 f'<rect x="{x}" y="{y}" width="{s:.1f}" height="9" fill="#0f766e"/><text x="{x+s+5:.1f}" y="{y+9}" font-size="9">Mevsimsel</text>',
                 f'<rect x="{x}" y="{y+12}" width="{b:.1f}" height="9" fill="#7c3aed"/><text x="{x+b+5:.1f}" y="{y+21}" font-size="9">Tek medyan</text>']
    if not body:
        body.append('<text x="30" y="100">Tahmin için yeterli veri yok</text>')
    body.append('<text x="28" y="470" font-size="12">MAE (ms) — kısa çubuk daha düşük hatayı gösterir</text>')
    _save_svg(out, "tahmin_mae.svg", "Tahmin hata karşılaştırması", data_type, body, "Bölge bazında mevsimsel ve tek medyan tahmin MAE karşılaştırması.", 3)


def _chart_distribution(out: Path, data_type: str, distribution: dict) -> None:
    body = []
    values = distribution.get("hourly_distribution", {})
    maximum = max(values.values(), default=0) or 1
    for hour, (label, count) in enumerate(values.items()):
        x = 75 + hour * 34
        height = 300 * count / maximum
        body += [f'<rect x="{x}" y="{420-height:.1f}" width="22" height="{height:.1f}" fill="#0f766e"/>',
                 f'<text x="{x+11}" y="440" text-anchor="middle" font-size="9">{hour:02d}</text>']
    body += ['<path d="M70 100 V420 H900" fill="none" stroke="#64748b"/>',
             '<text x="430" y="475" font-size="12">Saat</text>',
             '<text transform="translate(22 300) rotate(-90)" font-size="12">Ölçüm sayısı</text>']
    _save_svg(out, "olcum_dagilimi.svg", "Saatlik ölçüm dağılımı", data_type, body, "Saatlere göre ölçüm katılım sayısı; bu değer ağ yoğunluğu değildir.", 4)


def _chart_load(out: Path, data_type: str, load_rows: list[dict]) -> None:
    body = []
    max_rps = max((float(row.get("rps") or 0) for row in load_rows), default=0.0) or 1.0
    for i, row in enumerate(load_rows):
        x, y = 260, 130 + i * 100
        rps = row.get("rps")
        value = max(0.0, 500.0 * float(rps or 0) / max_rps) if rps is not None else 0.0
        label = f"{_fmt(rps, 1)} istek/sn" if rps is not None else str(row.get("message", "ölçüm yok"))
        body += [f'<text x="28" y="{y+15}" font-size="14">WAL {"açık" if row["wal"] else "kapalı"}</text>',
                 f'<rect x="{x}" y="{y}" width="{value:.1f}" height="24" fill="#0f766e"/>',
                 f'<text x="{x+value+8:.1f}" y="{y+17}" font-size="12">{html.escape(label)}</text>']
    body.append('<text x="410" y="430" font-size="12">İstek hızı (istek/saniye)</text>')
    _save_svg(out, "yuk_testi.svg", "Yük testi karşılaştırması", data_type, body, "Tek makinede loopback üzerinden ölçülen WAL açık/kapalı istek hızları.", 5)


def _validation_rows(options: dict, data_type: str) -> list[dict]:
    rows = []
    for flag, key, title in (("with_tests", "tests", "Testler"), ("with_qa", "qa", "HTTP QA")):
        result = options.get(key)
        rows.append({"Kontrol": title, "Sonuç": result.get("summary", "çalıştırılmadı") if result else "çalıştırılmadı"})
    return rows


def _load_llm(out: Path, data_type: str, reports_dir: Path | None = None) -> tuple[list[dict], list[str]]:
    rows, warnings = [], []
    folder = reports_dir or (ROOT / "data" / "llm_reports")
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        if path.name == "injection_result.json":
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            warnings.append("Okunamayan LLM kayıt dosyası atlandı.")
            continue
        if record.get("mocked") is True:
            warnings.append("mocked=true olan LLM kaydı tabloya alınmadı.")
            continue
        validation = record.get("validation") or {}
        rows.append({"Model": record.get("model", "mevcut değil"),
                     "Süre (sn)": record.get("duration_seconds", "mevcut değil"),
                     "Token/sn": record.get("tokens_per_second", "mevcut değil"),
                     "mocked": record.get("mocked", "belirtilmemiş"),
                     "Kayıt veri türü": record.get("data_type", "mevcut değil"),
                     "Üretim zamanı": record.get("created_at", "mevcut değil"),
                     "Sayı": (validation.get("numbers") or {}).get("status", "mevcut değil"),
                     "Varlık": (validation.get("entities") or {}).get("status", "mevcut değil"),
                     "Gizlilik": (validation.get("privacy") or {}).get("status", "mevcut değil"),
                     "Kapsam": (validation.get("coverage") or {}).get("status", "mevcut değil"),
                     "Enjeksiyon": "injection_result.json içeriğinde mocked=false ise ayrıca raporlanır"})
    # Enjeksiyon JSON'undan yalnızca durum ve mocked bayrağı okunur.
    injection = folder / "injection_result.json"
    if injection.exists():
        try:
            inj = json.loads(injection.read_text(encoding="utf-8"))
            status = inj.get("injection_status", "mevcut değil") if inj.get("mocked") is False else "mocked kayıt; hariç"
            for row in rows:
                row["Enjeksiyon"] = status
        except (OSError, json.JSONDecodeError):
            warnings.append("Enjeksiyon sonucu okunamadı.")
    return rows, warnings


def _run_command(args: list[str], timeout: int = 180) -> dict:
    """Alt komutu sınırlı süreyle çalıştırıp yalnızca kısa özet satırını döndürür."""
    try:
        command = list(args)
        local_python = ROOT / "venv" / "Scripts" / "python.exe"
        if command and command[0] == sys.executable and local_python.exists():
            command[0] = str(local_python)
        completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=timeout, env=os.environ.copy())
        text = completed.stdout + "\n" + completed.stderr
        match = re.findall(r"\d+ passed[^\n]*|\d+ failed[^\n]*|HTTP denetim özeti[^\n]*|bulgu[^\n]*", text, re.IGNORECASE)
        summary = match[-1].strip() if match else f"çıkış kodu {completed.returncode}; kısa özet bulunamadı"
        return {"exit_code": completed.returncode, "summary": _safe_text(summary), "ok": completed.returncode == 0}
    except subprocess.TimeoutExpired:
        return {"exit_code": None, "summary": f"zaman aşımı ({timeout} sn)", "ok": False}


def build_pack(data_type: str, out: Path, options: dict | None = None) -> list[Path]:
    """Mevcut analiz fonksiyonlarıyla tabloları, grafikleri ve tez özetini üretir."""
    options = options or {}
    out.mkdir(parents=True, exist_ok=True)
    _clear_previous_outputs(out)
    config = load_config()
    store = get_store(config)
    counts = store.count_summary("all")
    selected_counts = store.count_summary(data_type)
    df, metadata = load_measurements(data_type=data_type, verified_only=True)
    scores = calculate_zone_scores(df, config)
    issues = diagnose_issues(df, config)
    anomalies = detect_anomalies(df, config)
    forecast = evaluate_forecast(df, config)
    participation = compute_participation_density(df, config)

    ssids = [str(x) for x in df.ssid.dropna().unique()] if "ssid" in df.columns else []
    ssids += [str(x) for x in config.get("campus_ssids", [])]
    aliases = {value: f"AP-{i}" for i, value in enumerate(sorted(set(df.bssid.dropna().astype(str)) if "bssid" in df else []), 1)}
    output: list[Path] = []
    period = "—" if df.empty else f"{metadata['min_time']} — {metadata['max_time']}"

    # Tablo a: kayıt sayıları, bölge örnekleri ve saatlik katılım.
    summary_rows = [
        {"Ölçüt": "DB toplam", "Değer": counts["total"]},
        {"Ölçüt": "DB simüle", "Değer": counts["simulated"]},
        {"Ölçüt": "DB gerçek", "Değer": counts["real"]},
        {"Ölçüt": "DB doğrulanmış", "Değer": counts["verified"]},
        {"Ölçüt": "DB doğrulanmamış", "Değer": counts["unverified"]},
    ]
    if data_type in ("real", "all"):
        summary_rows += [
            {"Ölçüt": "Sunucu doğrulaması", "Değer": selected_counts.get("server_verified", 0)},
            {"Ölçüt": "Elle doğrulama", "Değer": selected_counts.get("manual_verified", 0)},
        ]
    summary_rows += [{"Ölçüt": f"Bölge örnek sayısı: {_safe_text(z, ssids)}", "Değer": int(n)} for z, n in df.zone.value_counts().items()] if not df.empty else []
    summary_rows += [{"Ölçüt": f"Saat katılımı {h}", "Değer": n} for h, n in participation.get("hourly_distribution", {}).items()]
    _write_table(out, "veri_ozeti", "Veri özeti", ["Ölçüt", "Değer"], summary_rows, data_type, "storage.MeasurementStore.count_summary ve analytics.forecast.compute_participation_density", "Analiz yalnızca doğrulanmış kayıtları içerir; katılım yoğunluğu ağ yoğunluğu değildir.")

    score_rows = [{"Bölge": _safe_text(s["zone"], ssids), "Skor": _fmt(s["score"], 1), "Durum": s["status"], "Medyan RTT (ms)": _fmt(s["median_rtt_ms"], 1), "P90 RTT (ms)": _fmt(s["p90_rtt_ms"], 1), "Medyan kayıp (%)": _fmt(s["median_loss_pct"], 2), "Medyan indirme (Mbps)": _fmt(s["median_down_mbps"], 1), "Medyan sinyal (dBm)": _fmt(s["median_signal_dbm"], 1), "Örnek sayısı": s["sample_count"], "Yetersiz veri": "Evet" if s["status"] == "yetersiz veri" else "Hayır"} for s in scores]
    _write_table(out, "bolge_skorlari", "Bölge skorları", list(score_rows[0]) if score_rows else ["Bölge", "Skor", "Durum", "Medyan RTT (ms)", "P90 RTT (ms)", "Medyan kayıp (%)", "Medyan indirme (Mbps)", "Medyan sinyal (dBm)", "Örnek sayısı", "Yetersiz veri"], score_rows, data_type, "analytics.rules.calculate_zone_scores", "Skor, seçili ve doğrulanmış kayıtlar ile config eşiklerinden hesaplanır.")

    issue_rows = [{"Tür": i.get("title"), "Bölge": _safe_text(i.get("zone"), ssids), "AP": aliases.get(i.get("bssid"), "—"), "Zaman": i.get("time_window"), "Kanıt": _safe_text(i.get("details"), ssids)} for i in issues]
    ordered_anomalies = sorted(anomalies, key=lambda a: abs(float(a.get("robust_z", 0))), reverse=True)[:10]
    issue_rows += [{"Tür": "Anomali: " + str(a.get("metric")), "Bölge": _safe_text(a.get("zone"), ssids), "AP": "—", "Zaman": a.get("time_window"), "Kanıt": _safe_text(a.get("details"), ssids) + f" (z={a.get('robust_z')})"} for a in ordered_anomalies]
    _write_table(out, "tespitler", "Tespitler ve en şiddetli anomaliler", ["Tür", "Bölge", "AP", "Zaman", "Kanıt"], issue_rows, data_type, "analytics.rules.diagnose_issues ve analytics.anomaly.detect_anomalies", "Kural tespitleri ve MAD anomalileri istatistiksel işaretlerdir; tek başına kesin arıza kanıtı değildir.")

    forecast_rows = [{"Bölge": _safe_text(row["zone"], ssids), "Mevsimsel MAE (ms)": row["mae_seasonal"], "Tek medyan MAE (ms)": row["mae_baseline"], "Mevsimsel daha kötü": "Evet" if row["mae_seasonal"] > row["mae_baseline"] else "Hayır", "Test örneği": row["test_samples"]} for row in forecast.get("zone_comparison", [])]
    _write_table(out, "tahmin", "Tahmin MAE karşılaştırması", ["Bölge", "Mevsimsel MAE (ms)", "Tek medyan MAE (ms)", "Mevsimsel daha kötü", "Test örneği"], forecast_rows, data_type, "analytics.forecast.evaluate_forecast", "Son günler test kümesidir; bu sonuç simüle/gerçek veri türünün seçimine bağlıdır.")

    eval_summary = None
    if data_type == "simulated" and not df.empty:
        with tempfile.TemporaryDirectory(prefix="netnabiz-eval-") as temp:
            result = evaluate_detection(data_type="simulated", output_md=Path(temp) / "evaluation.md")
        eval_summary = {"Bulunan senaryo": sum(r["status"] == "Bulundu" for r in result["results"]), "Toplam senaryo": len(result["results"]), "İlişkili ek bulgu": len(result["related_findings"]), "İlgisiz yanlış alarm": len(result["false_positives"])}
        eval_rows = [{"Senaryo": _safe_text(r.get("title"), ssids), "Bölge": _safe_text(r.get("zone"), ssids), "Durum": r["status"], "Olası neden": r.get("possible_reason") or "—"} for r in result["results"]]
        eval_rows += [{"Senaryo": "İlişkili ek bulgu", "Bölge": "—", "Durum": "Sayı", "Olası neden": len(result["related_findings"])} , {"Senaryo": "İlgisiz yanlış alarm", "Bölge": "—", "Durum": "Sayı", "Olası neden": len(result["false_positives"])}]
        _write_table(out, "degerlendirme", "Ground truth değerlendirmesi", ["Senaryo", "Bölge", "Durum", "Olası neden"], eval_rows, data_type, "analytics.evaluate.evaluate_detection (yalnızca bu adımda ground_truth.json)", "Cevap anahtarı simülasyon senaryolarına aittir; gerçek saha başarısını garanti etmez.")
    else:
        (out / "degerlendirme_notu.md").write_text(f"# Veri türü: {data_type}\n\nGerçek veride cevap anahtarı yok; ground truth değerlendirme tablosu üretilmedi.\n", encoding="utf-8")

    test_result = options.get("tests")
    qa_result = options.get("qa")
    _write_table(out, "test_ve_guvenlik", "Test ve güvenlik kontrolleri", ["Kontrol", "Sonuç"], _validation_rows(options, data_type), data_type, "pytest / tools/qa/audit_http.py (yalnızca istenirse çalıştırılır)", "Çalıştırılmadı yazan kontroller için bu pakette doğrulama yapılmamıştır.")

    load_rows = options.get("load_results", [])
    load_table = [{"WAL": "Açık" if r["wal"] else "Kapalı", "Durum": "Başarılı" if r.get("ok", True) else "Çalıştırılamadı", "İstek/sn": _fmt(r.get("rps")), "Ortalama (ms)": _fmt(r.get("avg_latency_ms")), "P95 (ms)": _fmt(r.get("p95_latency_ms")), "Hata": r.get("error_count", "—")} for r in load_rows]
    _write_table(out, "yuk_testi", "Yük testi", ["WAL", "Durum", "İstek/sn", "Ortalama (ms)", "P95 (ms)", "Hata"], load_table, data_type, "tools.load_test.run_benchmark_pass", "Bu bilgisayarda, tek makinede, loopback üzerinden ölçülür; dış ağ performansı değildir.")

    llm_rows, llm_warnings = _load_llm(out, data_type) if options.get("with_llm") else ([], [])
    _write_table(out, "llm", "Kayıtlı LLM rapor metadata özeti", ["Model", "Süre (sn)", "Token/sn", "mocked", "Kayıt veri türü", "Üretim zamanı", "Sayı", "Varlık", "Gizlilik", "Kapsam", "Enjeksiyon"], llm_rows, data_type, "data/llm_reports/*.json (yalnızca metadata alanları)", "Kaydedilmiş doğrulamalar modelin her cümlesinin doğru olduğunu garanti etmez.")
    if llm_warnings:
        with (out / "llm.md").open("a", encoding="utf-8") as file:
            file.write("\nUyarı: " + " ".join(llm_warnings) + "\n")

    _chart_scores(out, data_type, scores, config)
    _chart_hourly(out, data_type, df)
    _chart_forecast(out, data_type, forecast)
    _chart_distribution(out, data_type, participation)
    if load_rows:
        _chart_load(out, data_type, load_rows)

    options_used = [f"--data {data_type}"] + [f"--{k.replace('_','-')}" for k, enabled in options.items() if enabled is True]
    try:
        # Kısa commit kimliği, uzun hash deseninin gizli değer taramasına takılmasını önler.
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=5).stdout.strip() or "mevcut değil"
        clean = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, timeout=5).stdout.strip() == ""
    except (OSError, subprocess.SubprocessError):
        commit, clean = "mevcut değil", False
    versions = []
    for name in PACKAGE_NAMES:
        try:
            version = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            version = "kurulu değil"
        versions.append(f"{name} {version}")
    package_versions = ", ".join(versions)
    manifest_rows = [
        ("Üretim zamanı", datetime.now(timezone.utc).isoformat()), ("Git commit", commit),
        ("Çalışma ağacı", "temiz" if clean else "değişiklik var"), ("Veri türü", data_type),
        ("DB toplam / simüle / gerçek", f"{counts['total']} / {counts['simulated']} / {counts['real']}"),
        ("DB doğrulanmış / doğrulanmamış", f"{counts['verified']} / {counts['unverified']}"),
        ("Analiz kayıt aralığı", period), ("utc_offset_hours", metadata.get("utc_offset_hours", config.get("analytics", {}).get("utc_offset_hours", 3))),
        ("Python", sys.version.split()[0]), ("Paket sürümleri", package_versions), ("Çalıştırılan seçenekler", ", ".join(options_used)),
    ]
    if data_type in ("real", "all"):
        manifest_rows += [
            ("Sunucu doğrulaması / elle doğrulama", f"{selected_counts.get('server_verified', 0)} / {selected_counts.get('manual_verified', 0)}"),
            ("Elle doğrulama notu", f"{selected_counts.get('manual_verified', 0)} kayıt toplayıcı beyanıyla elle doğrulandı"),
        ]
    (out / "manifest.md").write_text(f"# Sonuç paketi — Veri türü: {data_type}\n\n" + "\n".join(f"- **{k}:** {_safe_text(v, ssids)}" for k, v in manifest_rows) + "\n", encoding="utf-8")

    if not df.empty and not counts["verified"] and data_type == "real":
        principal = "Henüz doğrulanmış gerçek veri yok."
    elif df.empty and data_type == "real":
        principal = "Henüz doğrulanmış gerçek veri yok."
    else:
        principal = f"Seçili analiz kayıt sayısı: {len(df)}. Dönem: {period}."
    critical = [f"- {key}: {value} (kaynak: {file})" for key, value, file in [
        ("DB toplam", counts["total"], "veri_ozeti.csv"), ("DB simüle", counts["simulated"], "veri_ozeti.csv"),
        ("DB gerçek", counts["real"], "veri_ozeti.csv"), ("Doğrulanmış", counts["verified"], "veri_ozeti.csv"),
        ("Doğrulanmamış", counts["unverified"], "veri_ozeti.csv"),
    ]]
    if data_type in ("real", "all"):
        critical += [
            f"- Sunucu doğrulaması: {selected_counts.get('server_verified', 0)} (kaynak: veri_ozeti.csv)",
            f"- Elle doğrulama: {selected_counts.get('manual_verified', 0)} (kaynak: veri_ozeti.csv)",
        ]
    critical += [f"- Mevsimsel MAE: {_fmt(forecast.get('mae_seasonal'))} ms; tek medyan MAE: {_fmt(forecast.get('mae_baseline'))} ms (kaynak: tahmin.csv)"]
    if eval_summary:
        critical += [f"- Senaryo: {eval_summary['Bulunan senaryo']}/{eval_summary['Toplam senaryo']}; ilişkili ek bulgu: {eval_summary['İlişkili ek bulgu']}; ilgisiz yanlış alarm: {eval_summary['İlgisiz yanlış alarm']} (kaynak: degerlendirme.csv)"]
    else:
        critical += ["- Ground truth değerlendirmesi: mevcut değil (gerçek veride cevap anahtarı yok veya seçili veri boş)."]
    critical += [f"- Test özeti: {test_result['summary'] if test_result else 'mevcut değil'} (kaynak: test_ve_guvenlik.csv)",
                 f"- HTTP QA özeti: {qa_result['summary'] if qa_result else 'mevcut değil'} (kaynak: test_ve_guvenlik.csv)"]
    if load_rows and all(row.get("ok", True) and row.get("rps") is not None for row in load_rows):
        critical += [f"- Yük testi: WAL açık {load_rows[0]['rps']:.1f} istek/sn, kapalı {load_rows[1]['rps']:.1f} istek/sn (kaynak: yuk_testi.csv ve yuk_testi.svg)"]
    elif load_rows:
        critical += ["- Yük testi: tamamlanamadı; ayrıntı yuk_testi.csv içinde (kaynak: yuk_testi.csv ve yuk_testi.svg)."]
    else:
        critical += ["- Yük testi: mevcut değil (çalıştırılmadı)."]
    if llm_rows:
        durations = [float(row["Süre (sn)"]) for row in llm_rows if isinstance(row.get("Süre (sn)"), (float, int))]
        critical += [f"- LLM süre aralığı: {min(durations):.2f}–{max(durations):.2f} sn; kayıtlı doğrulamalar ve enjeksiyon durumu llm.csv içinde (kaynak: llm.csv)." if durations else "- LLM süresi: mevcut değil; llm.csv."]
    else:
        critical += ["- LLM: mevcut değil (kayıtlı gerçek rapor seçeneği kullanılmadı veya kayıt bulunamadı)."]
    (out / "tez_rakamlari.md").write_text(f"# Tez rakamları — Veri türü: {data_type}\n\n{principal}\n\n" + "\n".join(critical) + "\n", encoding="utf-8")

    if data_type == "real" and df.empty:
        # Gerçek kayıt yokken boş grafik ve anlamsız MAE tabloları yerine kısa sonuç bırak.
        (out / "tez_rakamlari.md").write_text(
            "# Tez rakamları — Veri türü: real\n\nHenüz doğrulanmış gerçek veri yok. "
            f"DB toplamı {counts['total']}, doğrulanmış kayıt {counts['verified']}. "
            f"Sunucu doğrulaması {selected_counts.get('server_verified', 0)}, elle doğrulama {selected_counts.get('manual_verified', 0)}. "
            "Gerçek veri analiz tabloları, tahmin ve grafikler bu nedenle üretilmedi.\n",
            encoding="utf-8",
        )
        keep = {"manifest.md", "veri_ozeti.md", "veri_ozeti.csv", "tez_rakamlari.md", "degerlendirme_notu.md"}
        if options.get("with_tests") or options.get("with_qa"):
            keep |= {"test_ve_guvenlik.md", "test_ve_guvenlik.csv"}
        if options.get("with_load"):
            keep |= {"yuk_testi.md", "yuk_testi.csv", "yuk_testi.svg", "yuk_testi_grafik.md"}
        if options.get("with_llm"):
            keep |= {"llm.md", "llm.csv"}
        for candidate in out.iterdir():
            if candidate.is_file() and candidate.name not in keep:
                candidate.unlink()

    # Başlık ve gizlilik kontrolleri üretim tamamlandıktan sonra tüm dosyalara uygulanır.
    output = [p for p in out.iterdir() if p.is_file()]
    for path in output:
        content = path.read_text(encoding="utf-8", errors="replace")
        if data_type.casefold() not in content.casefold():
            # CSV her satırda veri türünü taşır; boş CSV'de başlık yeterlidir.
            if path.suffix == ".csv" and "veri_turu" in content:
                continue
            raise RuntimeError(f"Veri türü başlığı eksik: {path.name}")
    findings = privacy_scan(output, ssids)
    if findings:
        raise RuntimeError("Gizlilik taraması başarısız: " + "; ".join(findings))
    return sorted(output)


def main() -> int:
    started_at = time.perf_counter()
    parser = argparse.ArgumentParser(description="NetNabız tez sonuç paketi üreticisi")
    parser.add_argument("--data", required=True, choices=("simulated", "real", "all"))
    parser.add_argument("--out", default="data/report_pack")
    parser.add_argument("--with-tests", action="store_true")
    parser.add_argument("--with-qa", action="store_true")
    parser.add_argument("--with-load", action="store_true")
    parser.add_argument("--with-llm", action="store_true")
    args = parser.parse_args()
    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    options: dict = {"with_tests": args.with_tests, "with_qa": args.with_qa, "with_load": args.with_load, "with_llm": args.with_llm}
    if args.with_tests:
        options["tests"] = _run_command([sys.executable, "-m", "pytest", "-q"], timeout=300)
    if args.with_qa:
        options["qa"] = _run_command([sys.executable, "tools/qa/audit_http.py"], timeout=180)
    if args.with_load:
        from tools.load_test import run_benchmark_pass
        options["load_results"] = []
        for wal in (True, False):
            try:
                r = run_benchmark_pass(total_requests=1000, concurrency=20, wal_mode=wal)
                options["load_results"].append({"wal": wal, "ok": True, "rps": r["rps"], "avg_latency_ms": r["avg_latency_ms"], "p95_latency_ms": r["p95_latency_ms"], "error_count": r["error_count"]})
            except Exception as error:
                options["load_results"].append({"wal": wal, "ok": False, "rps": None, "avg_latency_ms": None, "p95_latency_ms": None, "error_count": "—", "message": _safe_text(str(error))[:180]})
    try:
        files = build_pack(args.data, out, options)
    except Exception as error:
        print(f"Sonuç paketi üretilemedi: {error}", file=sys.stderr)
        return 1
    print(f"Sonuç paketi hazır — Veri türü: {args.data}")
    for path in files:
        print(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)
    elapsed = time.perf_counter() - started_at
    print(f"Süre: {elapsed:.2f} sn; test={options.get('tests', {}).get('summary', 'çalıştırılmadı')}; QA={options.get('qa', {}).get('summary', 'çalıştırılmadı')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
