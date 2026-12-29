# Web güvenliği

## Tehdit modeli

Web iskeleti yerel geliştirme içindir. Bu bölümde giriş, oturum açma veya yönetici yetkilendirmesi bulunmaz. Yönetici sayfası yalnızca yer tutucudur.

## Güvenlik başlıkları ve CSP

Tüm yanıtlarda `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` ve yerel kaynakları sınırlayan Content Security Policy gönderilir. Yönetici yollarında yanıt önbelleğe alınmaz. CORS açılmamıştır. HTML sayfaları CSS ve JavaScript dosyalarını yalnızca yerel `/assets/` yolundan yükler.

`enable_docs = false` iken `/docs`, `/redoc` ve `/openapi.json` kapalıdır. `enable_docs = true` bu yerel API şema yollarını geliştirici kullanımı için açar ve yalnızca bu üç yolun CSP başlığını kaldırır. Bu sayfalar CDN veya başka harici kaynak yüklemez. Bu ayar HTTPS arkasında ve üretim ortamında gelişigüzel açılmamalıdır.

## Çerez ve oturum

Yönetici girişi `POST /api/admin/login` üzerinden yapılır. Kullanıcı parolaları `tools/create_admin.py` ile `PBKDF2-HMAC-SHA256` (en az `600000` yineleme, rastgele 16 bayt tuz) kullanılarak özetlenir; düz metin parola saklanmaz ve `hmac.compare_digest` ile doğrulanır.

- **Çerez bayrakları:** Oturum kimliği `secrets.token_urlsafe(32)` ile üretilir ve `nn_oturum` çerezine `HttpOnly`, `SameSite=Strict`, `Path=/` bayraklarıyla yazılır. `Secure` bayrağı yalnızca `secure_cookies = true` iken eklenir (HTTPS arkasında mutlaka `true` yapılmalıdır). Oturum kimliği sunucu loglarına yazılmaz.
- **CSRF tasarımı:** Giriş ve `/api/admin/me` yanıtı oturuma bağlı rastgele bir `csrf_token` döner. Tarayıcı tarafındaki yönetici kodu bu belirteci yalnızca sayfa belleğinde tutar (`localStorage` kullanılmaz). Durum değiştiren yönetici isteklerinde `X-CSRF-Token` başlığı zorunludur ve varsa `Origin` başlığının `Host` ile eşleşmesi gerekir; aksi halde `403` dönülür.
- **Kaba kuvvet koruması:** Doğrudan bağlantı adresi (`request.client.host`, `X-Forwarded-For` dikkate alınmaz) ve kullanıcı adı başına 5 başarısız denemede ilgili hesap + adres ikilisi 15 dakika kilitlenir (`429` ve `Retry-After`). Başarısız girişlerde kısa sabit gecikme uygulanır ve kullanıcı var/yok ayrımı yapılmadan aynı genel hata mesajı dönülür.
- **Süre ve sınırlar:** Oturumlar tek süreç içinde, sunucu belleğinde tutulur ve `session_hours` mutlak süresine tabidir. Sunucu yeniden başlatıldığında tüm aktif oturumlar düşer. Parola sıfırlama için ayrı bir e-posta/kurtarma akışı yoktur; yönetici parolası `python tools/create_admin.py` ile açık `"evet"` onayı verilerek üzerine yazılır.

## Gizlilik

Öğrenci API'si yalnızca seçili `public_data` türündeki doğrulanmış ölçümlerden türetilmiş özetleri verir. Yanıtlarda SSID, BSSID, cihaz kimliği, erişim noktası adı veya takma adı, ham ölçüm satırı, kayıt kimliği, dakika/saniye düzeyinde zaman, doğrulama yöntemi/sayısı, yönetici teşhisi ve yapay zekâ metni bulunmaz. Bölge başına ölçüm sayısı tam sayı olarak gösterilmez; `analytics.min_samples` eşiğinin altındaki bölgelerde tüm sayısal ölçüm alanları `null` ve durum `veri-yok` olur. Saatlik gecikme değeri için ilgili saatte en az üç ölçüm gerekir.

## Yönetici veri güvenliği

Oturum zorunlu yönetici veri uçları (`/api/admin/overview`, `/issues`, `/trends`, `/aps`, `/data-quality`, `/llm-report`) da ham BSSID, SSID, cihaz kimliği, ham ölçüm satırı ve kayıt kimliği döndürmez. Erişim noktaları yalnızca dosya yazmayan saf işlev (`analytics.summary.build_ap_alias_map` / `generate_ap_aliases`) ile `AP-1, AP-2...` takma adlarına dönüştürülür.

`GET /api/admin/llm-report` içindeki `rapor_metni` yerel model çıktısı olduğundan güvenilmez veri kabul edilir; `PATCH /api/admin/issues/{issue_id}` ile kaydedilen `note` alanı da denetim karakterleri temizlenmiş düz metin olarak saklanır. Bu metinler API'den düz metin döner ve tarayıcı arayüzünde mutlaka `textContent` veya HTML kaçışı ile gösterilmelidir.

Öğrenci uçları salt okunur depolama katmanını kullanır. Yanıtlar bellekte 60 saniye önbelleğe alınır; istemci başına dakikada 60 istek sınırı uygulanır. Hız sınırı için doğrudan bağlantı adresi yalnızca işlem belleğinde tutulur; `X-Forwarded-For` kullanılmaz ve IP'nin erişim kaydına yazılmaması için sunucu `--no-access-log` ile başlatılmalıdır. Bu uçlar gizlilik amacıyla ham alan döndürmese de sunucu ve veritabanı işletim ortamının güvenliği ayrıca korunmalıdır.

## Bilinen sınırlar

Oturum deposu tek sunucu süreci belleğindedir; çoklu işçi (multi-worker) veya sunucu yeniden başlatmalarında oturumlar paylaşılmaz ve düşer. API ölçüm uçlarının (`POST /measurements`, `GET /measurements`) mevcut anahtar tabanlı doğrulaması korunmuştur. Uygulama yalnızca güvenilen yerel ağda veya TLS sonlandırmalı ters vekil arkasında çalıştırılmalıdır.
