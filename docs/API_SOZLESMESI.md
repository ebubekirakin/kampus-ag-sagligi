# Öğrenci API sözleşmesi

Bu belge, giriş gerektirmeyen ve yalnızca okuma yapan öğrenci uçlarını açıklar. Tüm yanıtlar `Cache-Control: public, max-age=60` başlığını taşır. İstemci başına dakikada 60 istek sınırı vardır; sınır aşılırsa `429` ve `Retry-After` döner. İstemci adresi yalnızca işlem belleğindeki hız sınırı sayacında kullanılır; `X-Forwarded-For` dikkate alınmaz. Sunucu erişim kaydı IP yazmaması için `--no-access-log` ile başlatılmalıdır.

Yalnızca doğrulanmış ve `public_data` ayarında seçilmiş veri türü (`simulated` veya `real`) kullanılır. `analytics.min_samples` değerinden az kaydı olan bölgede skor ve ölçüm değerleri `null`, durum `veri-yok` olur. Kayıt miktarı yalnızca aralık olarak (`20'den az`, `20-49`, `50+`) verilir. Saatlik gecikme için en az üç ölçüm gerekir; az ölçüm olan saatler `null` döner. Tarih bilgisi varsa son güncelleme saat düzeyinde verilir.

API hiçbir yanıtta ağ adı, modem adresi, cihaz kimliği, erişim noktası adı/takma adı, ham ölçüm satırı, kayıt kimliği, dakika/saniye düzeyinde zaman, doğrulama yöntemi/sayısı, yönetici teşhisi veya yapay zekâ metni döndürmez. Bölge adı ve bina/kat/alan adları kampüsün yapılandırılmış genel konum etiketleridir.

## `GET /api/public/summary`

Kampüs skorunu, en iyi bölgeyi, kodla oluşturulan kısa öne çıkanları, veri türünü ve saat düzeyindeki son güncelleme bilgisini verir.

Örnek yanıt:

```json
{
  "kampus_skoru": 82.4,
  "en_iyi_bolge": "Ornek Bina 1. kat Calisma alani",
  "one_cikanlar": [
    "En iyi bölge: Ornek Bina 1. kat Calisma alani (skor 82.4).",
    "Yeterli veride zayıf skor sınıfında bölge görünmüyor.",
    "En yoğun ölçüm katılım saati: 12."
  ],
  "veri_turu": "simulated",
  "son_guncelleme": "2026-12-01 saat 12:00"
}
```

Boş veri durumunda skor ve bölge `null`, öne çıkanlar açıklayıcı metin, son güncelleme `null` olur.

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

Bina → kat → bölge hiyerarşisini, slug, ad, skor ve durumla verir. Veri olmayan bölgelerde skor `null` olur.

## `GET /api/public/best-spot?day=weekday|weekend&hour=0-23`

Mevsimsel gecikme tahminiyle en düşük gecikmeli, yeterli verisi olan bölgeyi önerir. Geçersiz parametre `422`; uygun bölge yoksa `null` döner.
