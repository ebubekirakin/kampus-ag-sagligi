# Öğrenci API sözleşmesi

Bu belge, giriş gerektirmeyen ve yalnızca okuma yapan öğrenci uçlarını açıklar. Tüm yanıtlar `Cache-Control: public, max-age=60` başlığını taşır. İstemci başına dakikada 60 istek sınırı vardır; sınır aşılırsa `429` ve `Retry-After` döner. İstemci adresi yalnızca işlem belleğindeki hız sınırı sayacında kullanılır; `X-Forwarded-For` dikkate alınmaz. Sunucu erişim kaydı IP yazmaması için `--no-access-log` ile başlatılmalıdır.

Yalnızca doğrulanmış ve `public_data` ayarında seçilmiş veri türü (`simulated` veya `real`) kullanılır. `analytics.min_samples` değerinden az kaydı olan bölgede skor ve ölçüm değerleri `null`, durum `veri-yok` olur. Kayıt miktarı yalnızca aralık olarak (`20'den az`, `20-49`, `50+`) verilir. Saatlik gecikme için en az üç ölçüm gerekir; az ölçüm olan saatler `null` döner. Tarih bilgisi varsa son güncelleme saat düzeyinde verilir.

API hiçbir yanıtta ağ adı, modem adresi, cihaz kimliği, erişim noktası adı/takma adı, ham ölçüm satırı, kayıt kimliği, dakika/saniye düzeyinde zaman, doğrulama yöntemi/sayısı, yönetici teşhisi veya yapay zekâ metni döndürmez. Bölge adı ve bina/kat/alan adları kampüsün yapılandırılmış genel konum etiketleridir.

## Web ölçümü

`web_measure_enabled = true` iken aşağıdaki uçlar açılır; ayar `false` (varsayılanı olmayan özel ayar) ise tümü `404` döner. Tüm yanıtlar `Cache-Control: no-store` taşır. İstemci IP'si yalnızca bellekte hız sınırı ve kampüs ağı hesabı için kullanılır; forwarded başlıkları yok sayılır. POST isteklerinde `Origin` gönderilmişse `Host` ile eşleşmelidir; CORS etkin değildir.

`GET /api/public/measure/live-preview` sunucu bilgisayarındaki son canlı sunum ölçümünün zamanını ve dört sayısal değerini döndürür. Sonuç yoksa `{"var": false}` döner. Önizleme ana ölçüm tablosuna yazılmaz ve harita skoruna katılmaz.

`POST /api/public/measure/live-preview` etkin yerel sunum ortamında sunucu bilgisayarının bağlantısını ölçer ve son önizlemeyi döndürür. İnternet trafiği oluşturur. Başlatma kapalıysa `404`, başka bir ölçüm sürüyorsa `409` döner. Bu işlem ana ölçüm tablosuna kayıt yapmaz.

- `GET /api/public/measure/ping`: `{"ok": true}` döner. İstemci başına dakikada 60 istek.
- `GET /api/public/measure/down?kb=N`: 1–2048 KB rastgele bayt (`application/octet-stream`) döner; varsayılan `N=512`, aralık dışı değer `422` olur. İstemci başına dakikada 60 istek.
- `POST /api/public/measure/up`: En fazla 1 MB gövdeyi okuyup atar ve `{"bytes": n}` döner; sınır aşımı `413` olur. İstemci başına dakikada 60 istek.
- `POST /api/public/measure/submit`: JSON gövdesi `{ "zone": "slug", "rtt_ms": null, "loss_pct": null, "down_mbps": null, "up_mbps": null, "consent": true }` biçimindedir. `zone` yapılandırılmış bölge slug'ı, en az bir ölçüm geçerli ve `consent` true olmalıdır; ek alan, bilinmeyen bölge, geçersiz/sonlu olmayan sayı veya eksik rıza `422` olur. Doğrudan bağlantı IP'si kampüs aralığındaysa sunucu `source="web"`, `is_simulated=0`, `campus_confidence=0.7` ve `is_verified=1` ile kaydeder; değilse kayıt oluşturmaz. Yanıt sırasıyla `{"kaydedildi": true, "dogrulandi": true}` veya iki alanı false olan nesnedir. İstemci başına dakikada 5 istek.

Hız sınırı aşımlarında `429` ve `Retry-After` döner.

## `GET /api/public/summary`

Kampüs skorunu, en iyi bölgeyi, kodla oluşturulan kısa öne çıkanları, veri türünü ve saat düzeyindeki son güncelleme bilgisini verir.

Örnek yanıt:

```json
{
  "kampus_skoru": 82.4,
  "kampus_durum": "iyi",
  "kampus_etiket": "İyi",
  "en_iyi_bolge": "Ornek Bina 1. kat Calisma alani",
  "one_cikanlar": [
    "En iyi bölge: Ornek Bina 1. kat Calisma alani (skor 82.4).",
    "Yeterli veride zayıf skor sınıfında bölge görünmüyor.",
    "En yoğun ölçüm katılım saati: 12."
  ],
  "veri_turu": "simulated",
  "web_olcum_acik": false,
  "son_guncelleme": "2026-12-01 saat 12:00"
}
```

`web_olcum_acik`, web ölçümünün etkin olup olmadığını belirten bir boolean değeridir. Boş veri durumunda skor ve bölge `null`, `kampus_durum` `veri-yok`, `kampus_etiket` `Veri yok`, öne çıkanlar açıklayıcı metin ve son güncelleme `null` olur.

## `GET /api/public/zones`

Her yapılandırılmış bölge için ASCII slug, genel konum adları, skor/durum/etiket, medyan gecikme/indirme/sinyal, ölçüm kovası ve veri türünü verir. Gizlilik eşiğinin altındaki sayısal alanlar `null` olur.

Örnek yanıt:

```json
[
  {
    "slug": "ornek-bina-1-kat-calisma-alani",
    "ad": "Ornek Bina 1. kat Calisma alani",
    "bina": "Ornek Bina",
    "kat": "1. kat",
    "alan": "Calisma alani",
    "skor": 82.4,
    "durum": "iyi",
    "etiket": "İyi",
    "medyan_gecikme_ms": 24.0,
    "medyan_indirme_mbps": 48.2,
    "medyan_sinyal_dbm": -61.0,
    "olcum_kovasi": "20-49",
    "veri_turu": "simulated"
  }
]
```

## `GET /api/public/zones/{slug}`

Bölge özetine ek olarak hafta içi ve hafta sonu için 24 elemanlı saatlik medyan gecikme dizileri verir. Bilinmeyen slug `404` döner.

```json
{
  "slug": "ornek-bina-1-kat-calisma-alani",
  "ad": "Ornek Bina 1. kat Calisma alani",
  "bina": "Ornek Bina",
  "kat": "1. kat",
  "alan": "Calisma alani",
  "skor": 82.4,
  "durum": "iyi",
  "etiket": "İyi",
  "medyan_gecikme_ms": 24.0,
  "medyan_indirme_mbps": 48.2,
  "medyan_sinyal_dbm": -61.0,
  "veri_turu": "simulated",
  "saatlik_medyan_gecikme_ms": {"hafta_ici": [null, 22.0], "hafta_sonu": [null, 25.0]},
  "en_sakin_saat_araligi": "12:00-13:00",
  "en_yogun_saat_araligi": "16:00-17:00"
}
```

Örnekte diziler kısaltılmıştır; gerçek yanıtta her dizi 24 elemanlıdır.

## `GET /api/public/campus-map`

Bina → kat → bölge hiyerarşisini, slug, ad, skor, durum ve Türkçe `etiket` ile verir. Veri olmayan bölgelerde skor `null` olur.

## `GET /api/public/best-spot?day=weekday|weekend&hour=0-23`

Mevsimsel gecikme tahminiyle en düşük gecikmeli, yeterli verisi olan bölgeyi önerir. Yanıtta `durum` ve `etiket` de bulunur; bunlar bölge skorunun mevcut analitik sınıflandırmasından gelir. Geçersiz parametre `422`; uygun bölge yoksa `null` döner.

Örnek yanıt:

```json
{
  "slug": "ornek-bina-1-kat-calisma-alani",
  "ad": "Örnek Bina 1. kat Çalışma alanı",
  "skor": 94.2,
  "durum": "iyi",
  "etiket": "İyi",
  "tahmini_gecikme_ms": 28.5,
  "veri_turu": "simulated"
}
```

---

# Yönetici API sözleşmesi

Yönetici uçlarının tümü geçerli `nn_oturum` çerezi gerektirir (`401` oturumsuz ret); tüm yanıtlarda `Cache-Control: no-store` başlığı gönderilir. `PATCH` isteği ayrıca `X-CSRF-Token` başlığını ve varsa `Origin` / `Host` eşleşmesini zorunlu kılar (`403` CSRF/Origin hatası). Yönetici uçları `public_data` ayarını kullanmaz; sunucunun çalıştığı ortamdaki (`NETNABIZ_CONFIG`) veritabanından okur ve yanıtlarda `veri_turu` alanını döner. Analiz hesapları bellekte 60 saniye önbelleğe alınır; ancak sorun durumları (`issue_status`) önbellekten bağımsız olarak her istekte veritabanından taze birleştirilir.

Yönetici yanıtlarında da ham BSSID, SSID, `device_hash`, ham ölçüm satırı veya kayıt `id`'si yer almaz; erişim noktaları yalnızca `AP-1, AP-2...` takma adıyla gösterilir.

## Önem (`onem`) kuralı

- `"yuksek"`: Arızalı erişim noktası (`faulty_ap`) kural teşhisleri.
- `"orta"`: Yoğun saatlerde tıkanıklık (`congestion`) ve kapsama eksikliği (`poor_coverage`) kural teşhisleri.
- `"dusuk"`: İstatistiksel MAD Z-skoru anomalileri (`detect_anomalies`).

## `GET /api/admin/overview`

Kampüs skoru, açık sorun sayısı, toplam ölçüm ve elle doğrulanan sayısı KPI'larını, hafta içi 24 saatlik bölge × saat medyan gecikme tablosunu (saatte en az 3 ölçüm yoksa `null`) ve en fazla 3 öncelikli sorunu döner.

Örnek yanıt (gerçek çıktıdan kısaltılmıştır):

```json
{
  "veri_turu": "simulated",
  "kpi": {
    "kampus_skoru": 80.6,
    "acik_sorun_sayisi": 39,
    "toplam_olcum": 1212,
    "elle_dogrulanan_sayisi": 0
  },
  "bolge_saat_tablosu": [
    {
      "slug": "kutuphane-1-kat-okuma-salonu",
      "ad": "Kütüphane 1. kat Okuma salonu",
      "saatlik_medyan_gecikme_ms": [37.6, 30.3, 27.2, 31.6]
    }
  ],
  "oncelikli_sorunlar": [
    {
      "issue_id": "db079a67119e",
      "tur": "Kapsama eksikliği",
      "bolge_slug": "muhendislik-b-blok-2-kat-derslik-koridoru",
      "bolge_adi": "Mühendislik B Blok 2. kat Derslik koridoru",
      "ap_takma_adi": null,
      "zaman_penceresi": "Sürekli",
      "kanit": "Medyan sinyal -81.1 dBm (eşik <= -75.0 dBm) ve medyan indirme hızı 3.2 Mbps (eşik <= 5.0 Mbps)",
      "onem": "orta",
      "durum": "acik",
      "not": null,
      "guncelleme_zamani": null
    }
  ]
}
```

## `GET /api/admin/issues?status=acik|inceleniyor|cozuldu`

Kural teşhislerini ve anomalileri kararlı `issue_id` (tür, bölge, AP takma adı ve zaman penceresi SHA-256 özetinin ilk 12 karakteri) ve güncel durum/not bilgisiyle listeler.

## `PATCH /api/admin/issues/{issue_id}`

Gövde: `{"status": "acik" | "inceleniyor" | "cozuldu", "note": "..." }`. `X-CSRF-Token` zorunludur. Not en fazla 300 karakterdir, denetim karakterleri temizlenir ve düz metin olarak saklanır (HTML kaçışı çıktıyı gösteren istemcinin sorumluluğundadır). Bilinmeyen `issue_id` `404` döner.

## `GET /api/admin/trends?zone=<slug>&metric=latency|loss|download&days=14`

Seçilen bölge için hafta içi/hafta sonu saatlik medyanları, son `days` (1–30) günlük seriyi ve tahmin MAE karşılaştırmasını döner. Bilinmeyen bölge `404`, geçersiz parametre `422` döner.

`metric=latency` için `tahmin`, `gercek` ve `tahmin` adlı 24 elemanlı saat dizileri ile ortak dolu saatlerdeki MAE değerini içerir. Yeterli veri yoksa dizi değerleri `null`, MAE `null` olur. `loss` ve `download` için `tahmin: null` döner.

## `GET /api/admin/aps`

AP takma adı bazında medyan paket kaybı, örnek sayısı, yapılandırılmış kayıp eşiği ve bölge slug'ını döner.

Örnek yanıt (gerçek çıktıdan kısaltılmıştır):

```json
{
  "veri_turu": "simulated",
  "esik_kayip_pct": 8.0,
  "erisim_noktalari": [
    {
      "ap_takma_adi": "AP-1",
      "bolge_slug": "kutuphane-1-kat-okuma-salonu",
      "bolge_adi": "Kütüphane 1. kat Okuma salonu",
      "medyan_kayip_pct": 0.45,
      "ornek_sayisi": 96,
      "esik_kayip_pct": 8.0
    }
  ]
}
```

## `GET /api/admin/data-quality`

Kayıt sayıları (toplam, simüle, gerçek, sunucu/elle doğrulama, doğrulanmamış), ilk/son ölçüm zamanı ve bölge bazında Türkiye saati (`UTC+3`) dilimi kapsamına göre hedef eksiklerini (`30 ölçüm`, `3 gün`, `4 saat dilimi`) döner.

## `GET /api/admin/llm-report`

`data/llm_reports` içindeki en son gerçek (`mocked: false`) kayıtlı raporu ve enjeksiyon test sonucunu döner; modeli çağırmaz. Kayıt yoksa `200` ve `{"var": false}` döner. `rapor_metni` güvenilmez düz metindir; arayüzde HTML kaçışı uygulanmadan veya `textContent` olmadan basılmamalıdır.

## `POST /api/admin/login`

Yönetici kullanıcı adı (`<=64`) ve şifreyi (`<=256`, gövde `<=2048` bayt) doğrular; başarılıysa `nn_oturum` (`HttpOnly`, `SameSite=Strict`, `Path=/`, `secure_cookies=true` ise `Secure`) çerezi ve `csrf_token` döner. Hatalı girişte genel mesajla `401`, 5 başarısız denemede 15 dakika kilitle `429` (`Retry-After`) döner.

## `POST /api/admin/logout`

Geçerli oturum ve `X-CSRF-Token` ile sunucudaki oturumu siler ve `nn_oturum` çerezini temizler.

## `GET /api/admin/me`

Geçerli oturum varsa `username` ve `csrf_token` döner; yoksa `401`.

## `GET /api/admin/ping`

Geçerli oturumu doğrulayan basit yönetici sağlık ucudur.

---

# Temel sistem, ölçüm ve web yolları

- `GET /`: Öğrenci web arayüzü sayfasını (`web/index.html`) döner.
- `GET /yonetim`: Yönetici web arayüzü sayfasını (`web/yonetim/index.html`, `Cache-Control: no-store`) döner.
- `GET /yonetim/`: Yönetici web arayüzü sayfasının eğik çizgili yoludur.
- `GET /docs`: `enable_docs = true` iken yerel OpenAPI bağlantı sayfasını, aksi halde `404` döner.
- `GET /redoc`: `enable_docs = true` iken yerel şema sayfasını, aksi halde `404` döner.
- `GET /openapi.json`: `enable_docs = true` iken OpenAPI JSON şemasını, aksi halde `404` döner.
- `GET /stil`: `enable_docs = true` iken bileşen galerisini (`web/stil.html`), aksi halde `404` döner.
- `GET /health`: Sunucu sağlık kontrolü (`{"status": "ok"}`).
- `GET /zones`: Yapılandırılmış kampüs bölgelerinin normalleştirilmiş listesini döner.
- `POST /measurements`: Ölçüm kaydeder (`is_simulated=0` için `api_key`, `is_simulated=1` için `simulator_api_key` zorunlu).
- `GET /measurements`: `X-API-Key` ile filtrelenmiş ölçüm kayıtlarını listeler.
