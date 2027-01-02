# NetNabız Web Tasarım Rehberi (F2a)

> **Kural:** Yeni web ekranı veya bileşen eklerken kendi CSS'ini yazma; `web/assets/app.css` değişkenlerini, `NN` (`ortak.js`) yardımcılarını ve `NN.grafik` (`grafik.js`) SVG bileşenlerini kullan.

## Renk Paleti ve CSS Değişkenleri

- **Genel:** `--nn-font: system-ui, "Segoe UI", Roboto, sans-serif`, `--nn-text: #0f172a`, `--nn-text-muted: #475569`, `--nn-surface: #ffffff`, `--nn-border: #94a3b8`
- **Öğrenci teması (varsayılan):** `--nn-bg: #f4f7fb`, `--nn-primary: #0f766e`, `--nn-primary-dark: #115e59`, `--nn-accent: #7c3aed`, `--nn-radius: 16px`
- **Yönetici teması (`body.tema-yonetim`):** `--nn-bg: #f1f5f9`, `--nn-sidebar-bg: #0f172a`, `--nn-sidebar-active: #312e81`, `--nn-primary: #4338ca`, `--nn-radius: 10px`
- **Durumlar (renk + metin birlikte):**
  - İyi: `#dcfce7` zemin / `#166534` yazı (`İyi`)
  - Orta: `#fef3c7` zemin / `#92400e` yazı (`Orta`)
  - Zayıf: `#fee2e2` zemin / `#991b1b` yazı (`Zayıf`)
  - Veri yok: `#e2e8f0` zemin / `#334155` yazı (`Veri yok`)
  - Kritik/Tehlike: `#b91c1c`

## Bileşenler (`app.css` ve `ortak.js`)

- `.kart`, `.rozet` (`.iyi`, `.orta`, `.zayif`, `.veri-yok`), `.dugme`, `.dugme-ikincil`, `.dugme-tehlike`, `.chip`, `.ilerleme`, `.tablo`, `.isi`, `.bos-durum`, `.yukleniyor`, `.hata-kutusu`, `.skip-link`, `.yan-menu`.
- `NN.el`, `NN.api.get/post/patch`, `NN.bicim.*`, `NN.durum`, `NN.bos`, `NN.yukleniyor`, `NN.hata`.

## Grafikler (`grafik.js` / `NN.grafik`)

- `NN.grafik.halka(skor, durum)`
- `NN.grafik.cizgi(seriler, secenekler)`
- `NN.grafik.cubuk(ogeler, secenekler)`
- `NN.grafik.isiTablosu(satirlar, sutunlar, degerler)`
- `NN.grafik.kampusPlani(binalar, onSec)`

## Erişilebilirlik ve Güvenlik Kuralları

- Dokunma hedefleri en az `44px`, `:focus-visible` halkası görünür, `prefers-reduced-motion` destekli, temel yazı `14px` (ikincil notlar `12px`).
- Hiçbir JS dosyasında `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval`, `new Function` veya dizge tabanlı `setTimeout`/`setInterval` kullanılmaz.
- Satır içi `<script>`, `<style>` ve `onclick` öznitelikleri yasaktır; dış kaynak adresi yoktur.

## İkonlar ve durum görünümleri

- `NN.ikon(ad, boyut)` çizgi ikonları üretir. Adlar `wifi`, `konum`, `uyari`, `saat`, `bina`, `kalkan`, `cikis`, `liste`, `grafik` olur.
- İkonlar metinle birlikte kullanılır ve yardımcı teknolojilerden gizlenir.
- `NN.iskelet(tür, mesaj)` için kart, liste veya grafik türü seçilir.
- İskelet hareketi yalnızca hareket azaltma tercihi yoksa çalışır.
- `NN.bos(mesaj)` açıklayıcı metni küçük bir ikonla gösterir.
- Dekoratif silüetler metnin okunabilirliğini korur.
