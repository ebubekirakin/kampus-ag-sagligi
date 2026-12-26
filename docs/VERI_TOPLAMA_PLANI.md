# Gerçek Veri Toplama Planı

## Hedef

Her örnek bölge için en az 30 doğrulanmış ölçüm toplanması hedeflenir. Ölçümler tercihen en az 3 farklı güne ve 4 saat dilimine yayılır: sabah, öğle, öğleden sonra ve akşam. Bu hedef, analiz için başlangıç düzeyinde karşılaştırılabilir örnek sağlar; tek başına tüm kampüsü temsil ettiğini kanıtlamaz.

## Ölçüm sırasında

- Her oturumdan önce `python -m client.main --check-wifi` çalıştırın; yalnızca `HAZIR` sonucu alındığında ölçüme başlayın.

- İstemciyi kullanırken kampüs ağına bağlı olduğunuzu ve seçili bölgenin doğru olduğunu kontrol edin.
- Ölçüm boyunca aynı fiziksel noktada hareketsiz durun; aynı noktada art arda ölçüm yerine zaman aralığı bırakın.
- Başlangıç için `--interval 300` (5 dakika) kullanın; ölçüm ekibi ve ağ yöneticisinin uygun gördüğü sıklığı aşmayın.
- Bilgisayarın şarjını ve ölçüm yapmaya yetecek pilini kontrol edin.
- İndirme/yükleme testi yaklaşık 7 MB trafik kullanabilir; mobil bağlantı veya sınırlı veri kotasıyla çalıştırmayın.
- `campus_ssids` ayarlıysa SSID okunmadan istemci ölçümü durdurur. Deneme amacıyla `--allow-no-ssid` kullanılabilir; bu kayıt sunucuda doğrulanmamış kalır.

## Kapsam kontrol listesi

Her hücrede yeterli ölçüm toplandığında kutuyu işaretleyin. Bölge adlarını gerçek kampüse göre kendiniz doldurun.

| Örnek bölge | Sabah | Öğle | Öğleden sonra | Akşam | Farklı gün sayısı | Toplam ölçüm |
|---|---|---|---|---|---:|---:|
| Örnek Bina 1. kat Bölge A | [ ] | [ ] | [ ] | [ ] | 0 / 3 | 0 / 30 |
| Örnek Bina 2. kat Bölge B | [ ] | [ ] | [ ] | [ ] | 0 / 3 | 0 / 30 |
| Örnek Bina Zemin Kat Bölge C | [ ] | [ ] | [ ] | [ ] | 0 / 3 | 0 / 30 |

## Gizlilik ve rıza

Ölçüm yalnızca katılımcının bilgisi ve açık rızasıyla yapılmalıdır. Başka kişilerin cihazlarından veri toplanacaksa önceden açık rıza alınmalı, gerekli etik ve kurumsal izinler kontrol edilmeli ve kişisel veri işleme yükümlülükleri (KVKK dahil) danışmanla değerlendirilmelidir. Gerçek SSID/BSSID ve ölçüm verileri repoya eklenmemelidir.

## Tezde raporlama

Toplanan gerçek kayıt sayısını, doğrulanmış/doğrulanmamış dağılımını, kapsanan bölge ve gün sayısını ve saat dilimlerini sayısal olarak belirtin. Yalnızca yeterli örneği olan bölgeler için sonuç yorumlayın; cihaz, zaman, konum ve örneklem çeşitliliği kısıtlarını açıklayın. Simülasyon sonuçlarını gerçek saha ölçümleriyle karıştırmadan ayrı raporlayın.
