# Kampüste İlk Ölçümden Önce Yapılacaklar

Her ölçüm oturumundan önce `python -m client.main --check-wifi` çalıştırılmalı ve yalnızca `HAZIR` sonucu görülürse devam edilmelidir.

Bu dosya, gerçek saha verisi toplamaya başlamadan önce yerel bilgisayarda tamamlanması gereken son hazırlık adımlarını özetler.

- [ ] **1. Gerçek bölge adlarını `config.real.toml` dosyasına yazın:** Yer tutucu olan `ÖRNEK-BİNA ...` satırlarını kendi kampüsünüzün gerçek bina, kat ve bölge adlarıyla değiştirin. (İstemci bölge listesini sunucu açıkken `GET /zones` ile otomatik çeker.)
- [ ] **2. Kampüs Wi-Fi adlarını (`campus_ssids`) iki dosyaya da AYNI şekilde yazın:** Kampüste bağlıyken PowerShell'de `netsh wlan show networks` (veya `netsh wlan show interfaces`) ile tam ağ adını öğrenip hem `config.real.toml` hem de `client/client_config.toml` içindeki `campus_ssids` listesine ekleyin. Ağ adını sohbete, ekran görüntüsüne veya Git'e koymayın; yalnızca yerel ve yok sayılan ayar dosyalarında tutun.
- [ ] **3. Sunucuyu gerçek ayarla açıp `preflight` kontrolünü çalıştırın:**
  ```powershell
  $env:NETNABIZ_CONFIG = "config.real.toml"
  python tools/preflight.py
  ```
  Ekranda **`HAZIR`** çıktısını görmeden veri toplamaya başlamayın.
- [ ] **4. İlk ölçümü alıp sonucu doğrulayın:** Sunucu penceresinde gerçek ayarı seçip sunucuyu başlatın:
  ```powershell
  $env:NETNABIZ_CONFIG = "config.real.toml"
  python -m uvicorn backend.main:app --no-access-log
  ```
  İkinci pencerede önce `python -m client.main --check-wifi` çalıştırın. `HAZIR` sonucu varsa `python -m client.main --repeat 1` ile ilk ölçümü gönderip doğrulanma durumunu kontrol edin.
- [ ] **5. Toplama planına göre devam edin:** Ölçümleri [VERI_TOPLAMA_PLANI.md](VERI_TOPLAMA_PLANI.md) dosyasındaki hedef (bölge başına en az 30 ölçüm, farklı günler ve saat dilimleri) ve KVKK/rıza kurallarına uygun olarak toplayın.

> **Neden sonradan?** Bölge ve kampüs Wi-Fi adları kampüs ortamına gidildiğinde kesinleşeceği için şimdilik yer tutucu bırakılmıştır. `campus_ssids` listesi boşken gönderilen tüm gerçek ölçümler `is_verified = 0` (doğrulanmamış) sayılır ve varsayılan analize dahil edilmez.
