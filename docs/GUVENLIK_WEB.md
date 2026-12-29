# Web güvenliği

## Tehdit modeli

Web iskeleti yerel geliştirme içindir. Bu bölümde giriş, oturum açma veya yönetici yetkilendirmesi bulunmaz. Yönetici sayfası yalnızca yer tutucudur.

## Güvenlik başlıkları ve CSP

Tüm yanıtlarda `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` ve yerel kaynakları sınırlayan Content Security Policy gönderilir. Yönetici yollarında yanıt önbelleğe alınmaz. CORS açılmamıştır. HTML sayfaları CSS ve JavaScript dosyalarını yalnızca yerel `/assets/` yolundan yükler.

`enable_docs = false` iken `/docs`, `/redoc` ve `/openapi.json` kapalıdır. `enable_docs = true` bu yerel API şema yollarını geliştirici kullanımı için açar ve yalnızca bu üç yolun CSP başlığını kaldırır. Bu sayfalar CDN veya başka harici kaynak yüklemez. Bu ayar HTTPS arkasında ve üretim ortamında gelişigüzel açılmamalıdır.

## Çerez ve oturum

`session_hours` ve `secure_cookies` ayarları sonraki F1c adımında kullanılacaktır. Bu iskelet henüz çerez veya oturum oluşturmaz. `secure_cookies`, HTTPS arkasında `true` yapılmalıdır.

## Gizlilik

F1b adımında doldurulacaktır. Bu iskelet ölçüm verisi göstermez veya toplamaz.

## Bilinen sınırlar

Yönetici adresi bir giriş sistemi değildir. API uçlarının mevcut kimlik doğrulama davranışı bu adımda değişmemiştir. Uygulama yalnızca güvenilen yerel ağda çalıştırılmalıdır.
