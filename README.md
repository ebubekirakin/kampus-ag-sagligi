# NetNabız

NetNabız, üniversite kampüsündeki Wi-Fi bağlantısının sağlığını ölçmek ve anlaşılır biçimde göstermeyi amaçlayan bir bitirme projesidir. Ölçümler önce yerel bir API üzerinden alınacak ve SQLite veritabanında saklanacaktır. Proje ilerledikçe analizler bağlantı sorunlarını bulmaya yardımcı olacak ve Streamlit panelinde gösterilecektir. Yerel Ollama modeli, yalnızca anonim özetleri Türkçe açıklayacaktır. Proje ücretsiz araçlarla ve Windows 11 üzerinde yerel olarak geliştirilmektedir.

## Kurulum

Sistemde **Python 3.11 veya üzeri** kurulu olmalıdır. PowerShell'i proje klasöründe aç ve sanal ortamı oluşturup etkinleştir:

```powershell
py -3 -m venv venv
.\venv\Scripts\Activate.ps1
```

Gerekli paketleri kur:

```powershell
python -m pip install -r requirements.txt
```

Sunucu ayarlarının yerel kopyasını oluştur ve gizli değerleri düzenle:

```powershell
Copy-Item config.example.toml config.toml
notepad config.toml
```

`hash_salt` değerini kendine özel, tahmin edilemeyen bir değerle değiştir. `api_key` değerini de yerel istemci ayarındaki `api_key` ile aynı tut. Simüle veri yüklemek için `simulator_api_key` değerini de kendine özel bir değerle ayarla (`is_simulated = 1` istekleri yalnızca bu anahtarla kabul edilir). `config.toml` Git'e eklenmez.

## Sunucuyu çalıştırma

```powershell
uvicorn backend.main:app --reload --no-access-log --no-proxy-headers
```

`--no-access-log` HTTP erişim satırlarının IP yazmasını önler. `--no-proxy-headers` ise Uvicorn'un `X-Forwarded-For` gibi başlıklardan istemci IP'sini değiştirmesini kapatır; kampüs güven skoru doğrudan bağlantı adresinden hesaplanır.

Tarayıcıda API belgelerini `http://127.0.0.1:8000/docs` adresinden, sağlık kontrolünü `http://127.0.0.1:8000/health` adresinden aç. Sağlık kontrolü `{"status":"ok"}` yanıtını verir.

## Simüle ölçümler

Sunucu çalışırken, proje klasöründeki ikinci PowerShell penceresinde önce küçük bir deneme yap:

```powershell
python data/generate_simulated.py --days 1 --mode api
```

Ardından 14 günlük örnek veriyi üretmek için:

```powershell
python data/generate_simulated.py --days 14 --seed 42 --mode api
```

`--mode csv` seçeneği ölçümleri `data/simulated.csv` dosyasına yazar. Her çalıştırmada senaryo cevap anahtarı `data/ground_truth.json` dosyasına kaydedilir. Ölçüm listesi korumalıdır; `/docs` sayfasında `GET /measurements` isteğine `X-API-Key` başlığını ekleyerek görüntüleyebilirsin.

## Windows ölçüm istemcisi

Örnek istemci ayarını yerel dosyaya kopyala ve aç:

```powershell
Copy-Item client/client_config.example.toml client/client_config.toml
notepad client/client_config.toml
```

Sunucudaki `config.toml` ile istemci ayarındaki `api_key` aynı olmalı. Gerçek ölçümlerde (`is_simulated=0`) sunucu, istemcinin gönderdiği güven skorunu yok sayar ve doğrudan bağlantı IP'sini `campus_ip_ranges` ayarıyla karşılaştırır; `dev_mode=true` iken yerel `127.0.0.1` ve `::1` adresleri kampüs kabul edilir. Örnek IP listesi boş olduğu için yerel olmayan adresler liste yapılandırılana kadar doğrulanmaz. Güvenli başlatma komutundaki `--no-proxy-headers`, Uvicorn'un forwarded başlıklarla bağlantı IP'sini değiştirmesini önler. Simüle ölçümlerde (`is_simulated=1`) senaryoları temsil edebilmek için istemcinin gönderdiği `campus_confidence` ve `is_verified` değerleri korunur. İstek IP'si veritabanına yazılmaz; erişim logu kapalı başlatma komutu IP'nin terminal loglarına düşmesini önler. Bir PowerShell penceresinde sunucuyu, ikinci pencerede istemciyi başlat:

Sunucuya ulaşılamazsa istemci, `client_config.example.toml` içindeki `zones` listesini kullanır; kendi yerel ayarındaki `zones` listesi bu örnek listeyi değiştirebilir.

```powershell
# Birinci pencere
uvicorn backend.main:app --reload --no-access-log --no-proxy-headers

# İkinci pencere
python -m client.main --repeat 1
```

İstemci tekrarlarını `--repeat 5 --interval 60` ile ayarlayabilirsin. Gerçek ölçümleri `/docs` içindeki `GET /measurements` isteğinde `is_simulated=0` filtresi ve `X-API-Key` başlığıyla görüntüle. `GET /zones` bölge isimleri içerdiğinden anahtarsız kalır.

## Gerçek veri toplama

Gerçek ortam için ayrı ayar dosyası kopyala ve kendi gizli değerlerini, bölge adlarını ve kampüs SSID'lerini düzenle:

```powershell
Copy-Item config.real.example.toml config.real.toml
notepad config.real.toml
$env:NETNABIZ_CONFIG = "config.real.toml"
uvicorn backend.main:app --reload --no-access-log --no-proxy-headers
```

Yeni bir PowerShell penceresinde istemcinin `client/client_config.toml` içindeki sunucu adresini ve `api_key` değerini gerçek sunucu ayarlarıyla aynı yap; istemci açık sunucudan `GET /zones` ile bölge listesini çeker, sunucu kapalıysa yerel yedek listeye düşer. Bu nedenle sunucudaki ve yerel yedek listedeki bölgelerin aynı olması gerekir. Ölçüme başlamadan önce `python -m client.main --check-wifi` ile `HAZIR` çıktısını doğrula; ardından istemciyi örneğin `python -m client.main --repeat 5 --interval 300` ile çalıştır (her ölçüm yaklaşık 7 MB trafik kullanabilir). Analiz ve panel için ilgili PowerShell pencerelerinde aynı gerçek config yolunu seç:

```powershell
$env:NETNABIZ_CONFIG = "config.real.toml"
python -m analytics.run --data real
streamlit run dashboard/app.py
```

## Yönetici hesabı oluşturma

Web yönetici paneli (`/yonetim`) için parola özetini `tools/create_admin.py` ile oluşturabilirsin; parola `getpass` ile gizli alınır ve `admin_users_file` dosyasına düz metin olmadan yazılır:

```powershell
python tools/create_admin.py
```

`verification_mode = "ssid"` istemcinin SSID beyanına dayanır ve aynı isimli erişim noktasıyla taklit edilebilir; yalnızca güvenilen toplayıcılarla prototipte kullan. Gerçek dağıtımda `verification_mode = "ip"` ve kuruma ait `campus_ip_ranges` tercih edilmelidir.

Kampüste ilk ölçüme başlamadan önce `docs/BEKLEYEN_GOREVLER.md` kontrol listesini tamamla ve hazırlık durumunu `python tools/preflight.py` komutuyla doğrula (`HAZIR` çıktısı alınmadan veri toplamaya başlama).

## Analizi çalıştırma

Doğrulanmış simüle veriyi analiz etmek için:

```powershell
python -m analytics.run --data simulated
python -m analytics.evaluate
```

`--data real` gerçek ölçümleri, `--data all` ise iki veri türünü açıkça birlikte seçer. Varsayılan analiz yalnızca `is_verified=1` kayıtlarını alır; `--include-unverified` bu filtreyi kaldırır. Simüle zamanlar UTC, gerçek ve `all` analizindeki zamanlar `config.toml` içindeki `analytics.utc_offset_hours` kadar kaydırılır. Katılım grafiği ve tahmini ağ trafiğini değil, kullanıcıların ölçüm gönderme sayısını gösterir; raporlar `data/analysis_summary.json` ve `data/evaluation_result.md` dosyalarına yazılır.

## Rapor için sonuç paketi

Tezde kullanılabilecek tablo, grafik ve kısa rakam özetini üretmek için:

```powershell
python tools/make_results.py --data simulated
```

`--data` seçimi `simulated`, `real` veya `all` olabilir. `--out data/report_pack` ile çıktı klasörünü değiştirebilirsin. İsteğe bağlı `--with-tests`, `--with-qa` ve `--with-load` seçenekleri testleri, yerel HTTP kalite denetimini ve WAL açık/kapalı yerel yük ölçümünü ekler. `--with-llm`, Ollama'yı çağırmadan kayıtlı gerçek raporların yalnızca metadata alanlarını okur; taklit (`mocked`) kayıtları dışarıda bırakır.

Paket `manifest.md`, `tez_rakamlari.md`, CSV/Markdown tabloları ve SVG grafiklerinden oluşur. Gerçek veri seçildiğinde analiz doğrulanmış kayıtlarla yapılır; uygun kayıt yoksa kısa bir bilgi raporu üretilir. Üretilen dosyalar `data/report_pack/` altında tutulur ve Git'e eklenmez. Tez için elle alınacak panel görüntülerinin kontrol listesi `docs/EKRAN_GORUNTULERI.md` dosyasındadır.

## Web arayüzü

Web arayüzü asıl öğrenci ve yönetici arayüzüdür; CSS ve JavaScript yalnızca yerel `/assets/` yolundan yüklenir.

| Sayfa | Adres | İçerik |
|---|---|---|
| Öğrenci | `http://127.0.0.1:8000/` | Keşfet, Harita, Bölge detayı ve Gizlilik (`#/kesfet`, `#/harita`, `#/bolge/<slug>`, `#/gizlilik`) |
| Yönetici | `http://127.0.0.1:8000/yonetim` | Giriş ve Genel bakış, Sorunlar, Trendler, Veri kalitesi, Yapay zekâ raporu (`#/genel`, `#/sorunlar`, `#/trendler`, `#/kalite`, `#/yzrapor`) |

Yönetici hesabı oluşturmak için `python tools/create_admin.py` komutunu çalıştır. Parolayı araçta gizli olarak gir; onu sohbete veya repoya yazma. `/docs`, `/redoc` ve `/openapi.json` varsayılan olarak kapalıdır. Yalnızca yerel geliştirmede `config.toml` içindeki `enable_docs = true` ile açılır.

Gerçek ortamda PowerShell'de önce kendi yerel `config.real.toml` dosyanı hazırla, sonra:

```powershell
$env:NETNABIZ_CONFIG = "config.real.toml"
uvicorn backend.main:app --reload --no-access-log --no-proxy-headers
```

Eski Streamlit ekranı `streamlit run dashboard/app.py` ile açılan **yedek analiz panelidir**; güncel öğrenci ve yönetici arayüzü yukarıdaki web sayfalarıdır. Güvenlik ayrıntıları [GUVENLIK_WEB.md](docs/GUVENLIK_WEB.md) içindedir.

## Paneli (Dashboard) çalıştırma

Streamlit panelini başlatmak için:

```powershell
streamlit run dashboard/app.py
```

Tarayıcınızda otomatik olarak `http://127.0.0.1:8501` adresi açılacaktır.

### Beklenen Ekran ve Özellikler:
- **Üst Bölüm (Hero & Öne Çıkanlar):** "NetNabız · Kampüs Wi-Fi'ının nabzı" başlığı, genel "Kampüs Nabzı" halka skoru (`score_ring`), simüle/karma veri rozeti ve analiz sonuçlarından kodla üretilen öne çıkanlar şeridi (`insight_ribbon`).
- **Kenar Çubuğu (Sidebar):** Veri türü seçimi (`simulated`, `real`, `all`), Görünüm seçimi (`Öğrenci`, `Yönetici`) ve Öğrenci görünümü için gün türü/saat seçimi.
- **Öğrenci Görünümü:**
  - *Şu an önerilen nokta (`best_spot_card`):* Seçilen gün ve saate göre mevsimsel gecikme tahminiyle en iyi çalışma noktasını önerir.
  - *Kampüs Planı (`campus_map`):* Bina ve kat bazında gruplanmış şematik kampüs haritası ve renk lejantı.
  - *Bölge Kartları (`zone_card`):* Skor, gecikme/hız çubukları ve renk körlüğü uyumlu (`İyi / Orta / Zayıf / Veri yok`) durum rozetli kartlar.
  - *Saatlik Çizgi Grafiği:* Seçilen bölge için hafta içi ve hafta sonu saatlik ortalama gecikme trendleri.
- **Yönetici Görünümü:**
  - *Genel Bakış:* KPI kartları (`kpi_card`) ile toplam ölçüm, doğrulama oranı, simüle/gerçek dağılımı ve detaylı bölge sağlık skor tablosu.
  - *Sorunlar:* İkonlu ve ciddiyet rozetli (`issue_card`) kural tabanlı teşhisler ve MAD robust Z-skor anomalileri (AP adresleri `AP-1, AP-2` olarak maskeli).
  - *Trendler:* Bölge bazlı günlük/saatlik metrik çizgileri ve Saat × Gün ortalama gecikme matrisi.
  - *Tahmin:* Mevsimsel MAE ile tekil medyan taban MAE karşılaştırması ve mevsimselliğin yetersiz kaldığı bölgeler için uyarı kutuları (`note_box`).
  - *Yapay Zeka Raporu:* Yerel Ollama modeli (`qwen3:4b-instruct-2507-q4_K_M`) tarafından üretilip `data/llm_reports/` altına kaydedilen raporu, dört otomatik doğrulama rozetini (Gizlilik, Varlık, Sayı, Kapsam) ve enjeksiyon testi sonucunu gösterir. Panel Ollama'yı doğrudan çağırmaz; model çıktısı `html.escape` ile kaçışlanır.
  - *Veri ve Gizlilik:* Toplanan/toplanmayan verilerin dökümü ve analiz veri aralığı. Not: Yapay zeka enjeksiyon testinde model veri bloğundaki talimata uyabildiği için güvenlik; araçsız model, yalnızca metin çıktısı, HTML kaçışlama ve serbest metnin modele ham verilmemesi kurallarıyla sağlanır ("model talimatlara asla uymaz" garantisi verilmez).
