# Web güvenliği

## Tehdit modeli

Web iskeleti yerel geliştirme içindir. Bu bölümde giriş, oturum açma veya yönetici yetkilendirmesi bulunmaz. Yönetici sayfası yalnızca yer tutucudur.

## Güvenlik başlıkları ve CSP

Tüm yanıtlarda `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` ve yerel kaynakları sınırlayan Content Security Policy gönderilir. Yönetici yollarında yanıt önbelleğe alınmaz. CORS açılmamıştır. HTML sayfaları CSS ve JavaScript dosyalarını yalnızca yerel `/assets/` yolundan yükler.

`enable_docs = false` iken `/docs`, `/redoc` ve `/openapi.json` kapalıdır. `enable_docs = true` bu yerel API şema yollarını geliştirici kullanımı için açar ve yalnızca bu üç yolun CSP başlığını kaldırır. Bu sayfalar CDN veya başka harici kaynak yüklemez. Bu ayar HTTPS arkasında ve üretim ortamında gelişigüzel açılmamalıdır.

## Çerez ve oturum

`session_hours` ve `secure_cookies` ayarları sonraki F1c adımında kullanılacaktır. Bu iskelet henüz çerez veya oturum oluşturmaz. `secure_cookies`, HTTPS arkasında `true` yapılmalıdır.

## Gizlilik

Öğrenci API'si yalnızca seçili `public_data` türündeki doğrulanmış ölçümlerden türetilmiş özetleri verir. Yanıtlarda SSID, BSSID, cihaz kimliği, erişim noktası adı veya takma adı, ham ölçüm satırı, kayıt kimliği, dakika/saniye düzeyinde zaman, doğrulama yöntemi/sayısı, yönetici teşhisi ve yapay zekâ metni bulunmaz. Bölge başına ölçüm sayısı tam sayı olarak gösterilmez; `analytics.min_samples` eşiğinin altındaki bölgelerde tüm sayısal ölçüm alanları `null` ve durum `veri-yok` olur. Saatlik gecikme değeri için ilgili saatte en az üç ölçüm gerekir.

Öğrenci uçları salt okunur depolama katmanını kullanır. Yanıtlar bellekte 60 saniye önbelleğe alınır; istemci başına dakikada 60 istek sınırı uygulanır. Hız sınırı için doğrudan bağlantı adresi yalnızca işlem belleğinde tutulur; `X-Forwarded-For` kullanılmaz ve IP'nin erişim kaydına yazılmaması için sunucu `--no-access-log` ile başlatılmalıdır. Bu uçlar gizlilik amacıyla ham alan döndürmese de sunucu ve veritabanı işletim ortamının güvenliği ayrıca korunmalıdır.

## Bilinen sınırlar

Yönetici adresi bir giriş sistemi değildir. API uçlarının mevcut kimlik doğrulama davranışı bu adımda değişmemiştir. Uygulama yalnızca güvenilen yerel ağda çalıştırılmalıdır.
