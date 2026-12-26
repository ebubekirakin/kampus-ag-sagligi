# NetNabız Sınırlılıkları

## Simülasyon sınırı

Simüle veride gecikme, sinyal, paket kaybı ve hız değerleri belirli kurallarla üretilir; analiz de bu örüntüleri arar. Bu nedenle simülasyonda bulunan dört senaryonun tümü gerçek kampüs ağında aynı başarıyla bulunacak anlamına gelmez. Gerçek ağda farklı cihazlar, erişim noktaları, kullanıcı davranışları ve çevresel koşullar vardır.

## Kesinti senaryosu ve asgari örnek

Kesinti 14 günlük veri içinde belirli bir saat aralığına yerleştirilmiştir. Rastgele üretim, bu arıza bölgesi ve saatinde tek başına yeterli örnek oluşturmayabileceğinden üretici bu saate ayrıca üç ölçüm ekler. Analiz, `config.example.toml` içindeki `min_hour_samples = 2` şartını sağlamayan saatleri atlar; üç ek kayıt bu asgari sayıya ulaşmayı güvenceye alır. Yenilenen veride kesinti, saatlik gecikme medyanı 650.0 ms ve sağlam Z-skoru 427.22 ile bulundu.

## Tahmin

Son üç gün test dönemi olarak ayrıldığında, mevsimsel yöntemin gecikme MAE değeri Mühendislik B Blok 2. kat Derslik koridorunda 8.31 ms; tek medyan taban yönteminde 7.68 ms oldu. Öğrenci İşleri Giriş Kat için mevsimsel MAE 12.26 ms, tek medyan MAE 11.33 ms oldu. Bu iki bölgede basit tek medyan yöntemi daha düşük hata verdi; tüm bölgelerin toplamında ise mevsimsel yöntem 9.99 ms ile tek medyan yönteminin 19.50 ms değerinden daha iyi sonuç verdi.

## Ölçüm yöntemi

Gecikme, yapılandırılmış hedefe on TCP bağlantısı denenerek başarılı bağlantı sürelerinin medyanından hesaplanır. Başarısız bağlantı oranı paket kaybı için yaklaşık gösterge olarak kullanılır; ICMP ping ölçümü değildir. Windows sinyal yüzdesi `yüzde / 2 - 100` formülüyle dBm'e çevrilir ve yalnızca yaklaşık bir değerdir. İndirme/yükleme testi yapılandırılmış HTTP adresine yapılır; örnek ayarlar Cloudflare hız testi uç noktalarını kullanır, bu nedenle ölçüm kampüs içi sunucuyu değil internete giden yolu da kapsar.

## Saat dilimi

Simüle ölçüm zamanları UTC olarak üretilir ve `simulated` analizinde UTC kullanılır. Gerçek ölçüm analizinde `analytics.utc_offset_hours` uygulanır; örnek değer Türkiye için `3` saattir. `all` seçeneğinde seçilen tüm satırlar aynı yerel saat tabanına kaydırılır.

## Katılım yoğunluğu

Saatlik ölçüm sayısı, kullanıcıların ölçüm gönderme/katılım yoğunluğunu gösterir. Bu sayı ağın bant genişliği kullanımını veya gerçek kullanıcı sayısını ölçmez.

## SSID ve BSSID saklama

Veritabanı şemasında SSID ve BSSID alanları ham metin olarak tutulabilir. Analiz özeti BSSID yerine AP takma adı yazar ve terminal analiz çıktısı da takma ad kullanır; ancak bu, veritabanındaki ham alanları anonimleştirmez.

## SQLite ve Dağıtık Kullanım Sınırı

SQLite dosya tabanlı bir veritabanıdır ve tek bir sunucu/makine üzerinde çalışmak üzere tasarlanmıştır. Eşzamanlı yazma işlemlerinde WAL modu performansı artırsa da birden fazla sunucunun ortak veritabanı dosyasına yazması dosya kilidi sorunlarına yol açar. Çok sunuculu dağıtık mimariler için PostgreSQL gibi istemci-sunucu mimarili bir veritabanına geçilmelidir.

## Streamlit Paneli ve Eşzamanlı Kullanıcı Sınırı

Streamlit web arayüzü, yönetici analitiği ve hafif etkileşimli görselleştirme için uygundur; binlerce öğrencinin aynı anda bağlandığı yüksek trafikli web uygulamaları için tasarlanmamıştır. Çok kullanıcılı yoğun erişimlerde panel performansı düşebilir.

## Görünüm Yetkilendirme Değildir

Paneldeki "Öğrenci" ve "Yönetici" görünümleri yalnızca arayüz perspektifini değiştiren bir filtrelemedir; arkasında parola veya rol tabanlı gerçek bir yetkilendirme (RBAC) bulunmaz. Panel kampüs geneline veya internete açılacaksa önüne kurumsal bir kimlik doğrulama / giriş sistemi (SSO, OAuth2 vb.) eklenmelidir.

## Ölçümlerin Ağ Üzerindeki Kendi Yükü

İstemcinin yaptığı gecikme, paket kaybı ve özellikle bant genişliği (indirme/yükleme) hız testleri ağ üzerinde anlık bir veri trafiği oluşturur. Yüzlerce cihazın aynı anda hız testi yapması ağ sağlığını ölçerken ağın kendisini tıkayabilir. Bu nedenle istemci ölçüm sıklığı makul aralıklarda tutulmalıdır.

## LLM Girdisi, Serbest Metin Kuralı ve Enjeksiyon Sınırı

Yerel yapay zeka raporlayıcısına (`llm/report.py`) verilen özet verideki tüm alanlar, yapılandırılmış analiz modüllerinden (`analytics/`) ve sabit bölge/AP takma adlarından gelir; kullanıcıların serbest metin girdisi bulunmaz. İleride kullanıcıdan serbest metin (ör. sorun açıklaması veya not) alınırsa, prompt enjeksiyonu riskine karşı bu metin asla ham olarak modele verilmeyecek; önceden tanımlı sabit kategorilere dönüştürülecektir.

Gerçek modelle (`qwen3:4b-instruct-2507-q4_K_M`) yapılan enjeksiyon testinde model veri bloğu içindeki talimata uymuştur (`KANARYA-731`, sonuç: `UYDU`). Dolayısıyla "model talimatlara asla uymaz" gibi bir garanti verilmemektedir. Sistemdeki asıl güvenlik önlemleri şunlardır: modelin hiçbir araca veya veritabanına erişiminin olmaması (yalnızca metin çıktısı üretmesi), çıktının panelde `html.escape` ile kaçışlanması, dört aşamalı otomatik doğrulama yapılması ve modele serbest metin verilmemesidir.

## Paylaşılan API Anahtarı Sınırı

`api_key` değerini bilen bir istemci `is_simulated = 0` bayrağıyla sahte gerçek ölçüm gönderebilir; bu durum yalnızca sunucu tarafında doğrudan bağlantı IP'sinden hesaplanan `campus_confidence` skoruyla sınırlıdır. Uvicorn'un forwarded başlıklarla bu adresi değiştirmemesi için sunucu README'deki `--no-proxy-headers` seçeneğiyle başlatılmalıdır. Bu, paylaşılan anahtar (shared secret) tasarımının doğal bir sınırlılığıdır. Simüle veri yazımı ise ayrı `simulator_api_key` anahtarına bağlanarak normal istemci anahtarından ayrılmıştır.

## SSID Doğrulama Modu Sınırı

`verification_mode = "ssid"` istemcinin bildirdiği SSID adına dayanır. Bir kişi telefon erişim noktasına kampüs ağıyla aynı adı vererek bu beyanı taklit edebilir. Bu mod yalnızca güvenilen toplayıcılarla prototip aşamasında kullanılmalıdır; gerçek dağıtımda kampüs IP aralıklarını kullanan `verification_mode = "ip"` tercih edilmelidir.



# Elle doğrulama oturumu

25 Aralık 2026 oturumunda ağ adı okunamadı; olası neden Windows konum iznidir. Bu oturumun kayıtları toplayıcının kampüste olduğunu beyan etmesine dayanarak elle doğrulandı ve veritabanında `verification_method = manual` olarak işaretlendi. Bu, sunucu doğrulaması değildir ve toplayıcıya güvenmeye dayanır; gerçek dağıtımda kullanılmamalıdır.

İleride elle doğrulama yalnızca `python tools/manual_verify.py` aracıyla yapılmalıdır. Bu araç gerekçe ve açık onay ister, önce yedek alır ve işlemi kayda geçirir; başka bir kod yolunda `is_verified` elle değiştirilmemelidir.
