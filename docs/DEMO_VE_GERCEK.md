# Demo ve gerçek ortam

## Jüri için demo

PowerShell'de proje klasöründen çalıştırın.

~~~powershell
.\tools\start_demo.ps1
~~~

Tarayıcıda http://127.0.0.1:8000 adresini açın. Keşfet ekranında gösterim turu, harita ve ölçüm bağlantıları bulunur. Yönetici ekranı /yonetim adresindedir.

Demo yönetici hesabı gerçek ortamdan ayrıdır. İlk kullanımda başka bir PowerShell penceresinde proje klasöründen aşağıdaki komutu çalıştırıp demo hesabını oluşturun. Şifreyi terminaldeki gizli giriş alanına yazın.

~~~powershell
$env:NETNABIZ_CONFIG = "data/demo/config.toml"
.\venv\Scripts\python.exe -m tools.create_admin
Remove-Item Env:NETNABIZ_CONFIG -ErrorAction SilentlyContinue
~~~

Ardından demo ekranındaki Yönetici girişi bağlantısını kullanın. Gerçek ortam hesabı bu ayrı demo hesabının yerine geçmez.

Başlatıcı ilk çalıştırmada data/demo altında ayrı bir ayar ve SQLite dosyası oluşturur. 14 günlük örnek veri 16 bölgeyi kapsar. Sonraki açılışlarda aynı demo verisi kullanılır. Demo dosyaları Git tarafından izlenmez. Gerçek veritabanına veri yüklenmez.

Aynı bilgisayardaki tarayıcı ölçümü yalnızca yerel bağlantıyı gösterir. Sonuç gerçek Wi-Fi veya internet hızı olarak sunulmamalıdır ve yerel test kaydedilmez.

## Yayınlamadan canlı ölçüm gösterme

Demo sunucusunda Ölç veya Yönetici → Genel Bakış ekranındaki “Gerçek ölçümü başlat” düğmesini kullanın. Veri trafiği onayını işaretleyin. Ölçüm sunucu bilgisayarından yapılır ve sonuç aynı kartlarda görünür. Wi-Fi adı, modem adresi veya cihaz kimliği okunmaz. Yalnızca sayısal sonuçlar ve zaman yerel önizleme dosyasına yazılır.

Başlatma seçeneği demo ayarında açıktır. Genel örnek ayarda kapalıdır. Eski demo ayarı ilk başlatmada güncellenir. Değişiklikten sonra sunucuyu yeniden başlatın.

Terminalden çalıştırmak isterseniz alternatif komut da kullanılabilir.

~~~powershell
.\venv\Scripts\python.exe -m tools.canli_olcum
~~~

Uyarıyı okuyup ölçümü başlatmak için E yazın. Varsayılan örnek hedefler internet bağlantısı gerektirir ve yaklaşık 7 MB veya daha fazla trafik oluşturabilir. Dış hizmetler bağlantının IP adresini görebilir.

NetNabız içinde “Son sonucu yenile” düğmesi en son önizlemeyi tekrar okur.

Jüriye önce simüle kampüs haritasını, sonra aynı arayüzdeki gerçek ölçüm önizlemesini gösterin. Önizleme ana veritabanına kayıt yapmaz ve harita skorlarını değiştirmez. Ana panelin gerçek veri akışı için gerçek ortam yapılandırması ve mevcut ölçüm istemcisi gerekir. Mevcut istemci Wi-Fi tanımlayıcılarını kayda dahil edebilir, dolayısıyla gizlilik koşulları uygun olmadan kullanılmamalıdır.

## Gerçek ortam

Önce çalışan demo sunucusunu Ctrl+C ile durdurun. Gerçek ortamın kendi config.real.toml dosyasında public_data değerini "real" ve database_path değerini gerçek veritabanı yolu olarak ayarlayın. Bölge ve ağ ayarlarını kendi ortamınıza göre düzenleyin.

~~~powershell
$env:NETNABIZ_CONFIG = "config.real.toml"
.\venv\Scripts\python.exe -m uvicorn backend.main:app --no-access-log
~~~

Gerçek ortam yalnızca bu ayardaki veritabanını kullanır. Veriler henüz yoksa ekranların veri yetersiz göstermesi beklenir. Demo kayıtları gerçek veri sayılmaz.

Başka bir işlem için ortam değişkenini kaldırmak isterseniz sunucuyu durdurduktan sonra çalıştırın.

~~~powershell
Remove-Item Env:NETNABIZ_CONFIG -ErrorAction SilentlyContinue
~~~
