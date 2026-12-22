# ZOS-API Python scriptleri

Bu branch'te yalnızca Python kodları var. MATLAB kodları `matlab` branch'inde.
Tüm dosyalar aynı klasörde durmalı: scriptlerin hepsi ortak modül
`zos_common.py`'yi bu klasörden içe aktarır ve OpticStudio'ya onunla bağlanır.

## MATLAB kodlarının Python karşılıkları

Her dosya `matlab` branch'indeki aynı adlı `.m` kodunun Python karşılığıdır;
aynı girdileri okur, aynı hesapları yapar ve aynı çıktıları (Excel, PNG, PDF
rapor, .mat) yazar.

| Python | MATLAB (`matlab` branch'i) | OpticStudio gerekir mi? |
|---|---|---|
| `EFL_Batch_Analysis.py` | `EFL_Batch_Analysis.m` | Evet |
| `FOV_Analysis.py` | `FOV_Analysis.m` | Hayır |
| `Error_Analysis.py` | `Error_Analysis.m` | Hayır |
| `EFL_Yield_Analysis.py` | `EFL_Yield_Analysis.m` | Kayıtlı sonuç yoksa |
| `MTF_Yield_Analysis.py` | `MTF_Yield_Analysis.m` | Evet |
| `MTF_Yield_Analysis_FieldLimit.py` | `MTF_Yield_Analysis_FieldLimit.m` | Evet |
| `Compensator_Error_MTF.py` | `Compensator_Error_MTF.m` | Evet |
| `Compensator_OnOff_MTF.py` | `Compensator_OnOff_MTF.m` | Evet |
| `Afokal_Pencere_Analizi.py` | `Afokal_Pencere_Analizi.m` | Evet |
| `Afokal_Tolerans_Analizi.py` | `Afokal_Tolerans_Analizi.m` | Evet |
| `Afokal_Tolerans_Analizi_v2.py` | `Afokal_Tolerans_Analizi_v2.m` | Evet |
| `Hizalama_Tolerans_Analizi.py` | `Hizalama_Tolerans_Analizi.m` | Evet |

`zos_common.py` bütün scriptlerin ortak yardımcı modülüdür (ZOS-API bağlantısı,
klasör/giriş/liste pencereleri, ilerleme çubuğu, yield hesabı, Excel yazma, A4
PDF rapor sayfaları).

## Yalnızca Python'da olan scriptler

| Dosya | Ne yapar | Bağlantı |
|---|---|---|
| `Atermal_Analiz.py` | Atermalizasyonu otomatikleştirir: config seçimi, gövde TCE, kompanzatör + pickup, termal configler, merit function, DLS, clear aperture dosyası, PDF rapor. Arayüzlüdür (tkinter). | Standalone |
| `Atermal_CA_Analizi.py` | Yalnızca analiz: `Atermal_Analiz.py`'nin ürettiği CA dosyasını (üretilecek mercek) sıcaklık aralığında inceler. Çaplar her sıcaklıkta CA değerlerinde fixed kalır; kompanzatör optimize edilir, MTF ve hareket raporlanır. Tasarımı değiştirmez, CA dosyasına dokunmaz. Bağımsız dosyadır (`Atermal_Analiz.py`'yi kullanmaz). | Standalone |
| `MCE_Thermal_Pickup.py` | Seçilen MCE operandlarına, kaynak config'ten hedef configlere thermal pickup solve'u yazar. | Standalone veya Interactive Extension |
| `Boresight_Focus_Analysis_2Config.py` | İki konfigürasyonlu MC dosyalarında sonsuz → yakın odak boresight kaymasını (piksel) hesaplar. MATLAB'deki `Boresight_Focus_Analysis.m`'in iki configli karşılığı. | Standalone |
| `extender_tasarim.py` | 15–300 mm MWIR zoom objektifin önüne 2x afokal extender'ı speclerden kurar ve optimize eder (Aşama 1). Ayarlar dosyanın başındaki `AYAR` sözlüğünde. | Interactive Extension |
| `Uretilebilirlik_Raporu.py` | Üretilebilirlik için A4 PDF rapor: her lensin ISO tarzı çizimi (çaplar, CT, ET, sag) ve yüzey verileri; asferik / Binary 2 yüzeylerin Zemax Sag Table çıktısı ve tangential / sagittal Curvature Cross Section grafikleri. DOE zone tablosu dahil değildir. MATLAB karşılığı `Uretilebilirlik_Raporu.m`. | Standalone |
| `Ekran_Goruntusu_Deneme.py` | Deneme: açık OpticStudio'da bir yüzey için Curvature Cross Section, Sag Table ve ISO Element Drawing pencerelerini açar, ekran görüntülerini PNG olarak ve gözlemleri `deneme_log.txt`'ye kaydeder (`Uretilebilirlik_Raporu.py`'ye ekran görüntüsü modu eklemeden önce). Yalnızca Windows. | Interactive Extension |
| `Zemax_Disa_Aktarma_Deneme.py` | Deneme 2: ISO Element Drawing'i singlet olarak `ExportISODrawingImage` / `ExportISOXML` ile, Curvature'ı `ToFile` ile dosyaya kaydetmeyi dener; Sag Table'ın yüzey ve adım ayarı için ModifySettings anahtar kelimelerini arar ve doğrular. | Interactive Extension |
| `Kompanzator_Adim_Strok.py` | Mekanik kompanzatör isterleri: **A** – ön dummy'yi tarayıp (Remove All Variables, arka dummy −1 pickup) tüm alanlarda MTFT/MTFS'in %5 düştüğü kaymayı (δ) bulur, adım = δ/2; **B** – tek COMP ile Monte Carlo (Skip Sensitivity, RMS Wavefront, Optimize All DLS) koşup kaydedilen MC dosyalarından kompanzatör hareketini okur, strok = (tolerans + termal) × (1 + pay); **C** – mekanikçiye not. Orijinal dosyaya dokunmaz, kopyada çalışır. Excel, PNG, PDF rapor. | Standalone veya Interactive Extension |
| `Resim_Kontrol.py` | `Zemax_Disa_Aktarma_Deneme.py`'nin kaydettiği ISO resim dosyalarının gerçek biçimini (dosya imzası) bulur, Pillow ile açmayı dener ve açabildiklerini PNG olarak yeniden kaydeder. | Gerekmez |
| `Narcissus_Birebir.py` | Zemax örnek macrosu `Narcissus.zpl`'in birebir çevirisi (aynı formüller, sabitler, bant seçimi, grafikler, `NarcAnalysis Results.txt`). Soğutulmuş IR lenste Narcissus kaynaklı sıcaklık farkını (NITD) yüzey ve alan bazında hesaplar. Multi-config lenste her config için ayrı analiz yapar, tüm configleri tek A4 PDF raporda toplar. | Standalone veya Interactive Extension |
| `Narcissus_Gelismis.py` | Aynı model, düzeltilmiş hali: soğuk dönüş oranı ışın izlenerek, geçirgenlik her alan ve ışın için polarizasyonlu izlemeyle, Planck integrali, alt-bant spektral hesap (dedektör tepkisi ve atmosfer geçirgenliği isteğe bağlı), YNIP. Multi-config ve PDF rapor aynı. | Standalone veya Interactive Extension |
| `Narcissus_Arayuz.py` | Elle yapılan makro zincirini her config için çalıştırır (tkinter): narcissus_prepare_v2.ZPL karşılığı (`hazirla_makro`), Ghost Focus Generator karşılığı (single bounce, apertür eklenmez), Narcissus.zpl (Birebir). Girdiler yalnızca makroların sorduklarıdır: sıcaklıklar, dedektör penceresinin son yüzeyi, ghost reflector coating, vig_set.cfg. Ayarlar `~/.zos_narcissus_makro_ayarlar.json`. | Standalone |
| `Ghost_Toz_Analizi.py` | Çift yansıma ghost'ları (paraksiyel, GFG raporu gibi: ghost odağının dedektöre uzaklığı, leke çapı, nokta kaynak ve yaygın sahne oranı, yarı çaplarla kesilme) ve toz analizi (gerçek ışın izlemeyle yüzey başına ayak izi, toz kontrastı, gölgenin piksel boyu, izin verilen toz boyu). Düz ve ters tasarım, multi-config, PDF rapor ve CSV. | Standalone veya Interactive Extension |
| `Ghost_Toz_Arayuz.py` | Ghost ve toz analizinin arayüzü (tkinter). | Standalone |
| `test_ghost_toz.py` | Ghost ve toz analizinin OpticStudio gerektirmeyen testleri: `python -m pytest -q test_ghost_toz.py` | Gerekmez |
| `narcissus_ortak.py` | İki Narcissus scriptinin ortak modülü: batch ray trace, config başına tek config'lik kopya, tasarım hazırlığı, ghost dosyalarının üretimi, PDF rapor. | - |
| `test_narcissus.py` | Narcissus scriptlerinin OpticStudio gerektirmeyen testleri (sahte OpticStudio ile multi-config akışı dahil): `python -m pytest -q test_narcissus.py` | Gerekmez |

## Narcissus analizi: hazırlık, ghost dosyaları ve multi-config akışı

En kolayı arayüz: `python Narcissus_Arayuz.py`. Scriptler tek başına da
çalışır (`ayar` sözlüğü). Tasarım dedektörden ortama (ters) olmalı ve soğuk
durak LDE'de stop olarak işaretli olmalı. Orijinal dosyaya dokunulmaz; her
config için `NARCISSUS/Config_c/` altında şunlar yapılır:

1. **Tek config'lik kopya** (`<lens>_Cc.zmx`): MakeSingleConfiguration.
2. **Tasarım hazırlığı** (`<lens>_Cc_NARC.zmx`, makaledeki koşullar):
   - ignore edilmiş yüzeyler silinir (makrodaki `SPRO(m,16)`);
   - yarı çaplar (stop hariç) ışın demetinden yeniden hesaplanır (Maximum solve → açık açıklık, CA)
     ve **tüm configlerdeki en büyük** değerle sabitlenir (makrodaki "Set maximum diameter";
     mercek tek). Tasarımdaki yuvarlanmış / üretilebilirlik paylı çaplar kullanılmaz;
     `yariCapYeniden=False` ile tasarımdaki fixed değerler korunur;
   - solve/pickup'lar ve yarı çaplar fixed yapılır;
   - stop'tan önceki yüzeyler (dedektör penceresi, filtre, …) silinir, kalınlıkları
     obje mesafesine eklenir: soğuk durak = yüzey 1. Arayüzde seçilen "dedektör tarafının son
     yüzeyi"ne kadar stop'tan sonraki yüzeyler de silinir, kalınlıkları stop'a eklenir;
   - eklenen kalınlık varsayılan olarak **eşdeğer hava kalınlığıdır** (Σ t/n, birincil dalga
     boyunda): camın yerine aynı kalınlıkta hava koymak sistemi defokus eder, WFNO değişir;
     t/n ise düz plaka için paraksiyel olarak tam karşılıktır (odak ve WFNO korunur, fiziksel boy
     kısalır). `esdegerHava=False` geometrik toplamı kullanır. Silinen kısımda eğrilikli (güçlü)
     bir yüzey varsa uyarı verilir;
   - etkisiz coordinate break'ler ve dummy yüzeyler (iki tarafı hava) silinir,
     kalınlıkları önceki yüzeye eklenir;
   - tilt/decenter varsa config durur (dönel simetri yok);
   - kaplamasız yüzeyler uyarılır ya da istenen kaplama atanır.
   Yapılanlar PDF'te config tablosunun altında listelenir.
3. **Ghost dosyaları** (`GH002000.zmx`, …): ZOS-API'de Ghost Focus Generator
   olmadığından her yüzey için tek yansımalı sistem kodla kurulur: yüzeyde ayna +
   ghost reflector kaplaması (`I.99`, makaledeki ayar), dönüş yolunda önceki yüzeyler
   ters sırayla (malzeme ve kalınlıklar dönüş yönüne göre), görüntü dedektör düzleminde.
   GFG'nin single bounce dosyasıyla aynı yapıdadır. (OpticStudio'nun *Make Double Pass*
   aracı kullanılmaz: ürettiği yüzey dizisi bu kullanıma uymuyor.)
   İsteğe bağlı olarak (varsayılan kapalı; makro zinciri yapmaz) nominal yarı çaplar dairesel apertüre çevrilir (dönüş
   yolunda soğuk durak ve lens çapları soğuk dönüşü sınırlar).
4. **Analiz** (birebir, gelişmiş ya da ikisi) ve `NARCISSUS/Narcissus_Rapor_Birebir.pdf`
   / `_Gelismis.pdf`: özet tablosu, config karşılaştırması (toplam NITD ve yüzey
   başına maksimum katkı), her config için yüzey katkıları, toplam NITD, FPA
   haritası, YNI, i/ī ve hazırlık tablosu.

`ghostKaynagi='mevcut'` seçilirse hazırlık yapılmaz ve Ghost Focus Generator ile
elle üretilmiş dosyalar kullanılır (tek config'te lens klasöründe, multi-config'te
`Config_c` klasörlerinde). Otomatik üretilen ghostları bir kez GFG dosyalarıyla
karşılaştırmak için kullanışlıdır.

Sıcaklıklar (`govde`, `dedektor`, `ortam`) üç şekilde verilebilir: tek sayı (K),
config başına liste ya da `'MCE'` (o config'in sistem sıcaklığı; termal
configler için).

## Ortak ZOS-API bağlantısı (`zos_common.py`)

| Ne | Kullanım |
|---|---|
| `zc.baglan(mod)` | `'standalone'`: OpticStudio'yu arka planda açar. `'extension'`: açık OpticStudio'ya bağlanır (`deneme_sayisi` ile yeniden dener). .NET kütüphaneleri bir kez yüklenir. |
| `zc.kapat(app)` | Standalone OpticStudio'yu kapatır; extension modunda sizin açık OpticStudio'nuza dokunmaz. |
| `zc.ZOSBaglanti(mod)` | Bağlantıyı tek nesnede tutar (`.ZOSAPI`, `.uygulama`, `.sistem`, `.kapat()`). |
| `zc.hizli_mod(TheSystem, app)` | `with` bloğu içinde OpticStudio'nun her değişiklikten sonra sistemi ve pencereleri yeniden hesaplamasını kapatır, blok bitince açar ve sistemi bir kez günceller. Editörlere (LDE/MCE/MFE) çok sayıda değer yazarken kullanılır; blok içinde analiz sonucu okunmamalı. |

Hız için: mümkünse `standalone` mod kullanın (arayüzle haberleşme yok).
Extension modunda `hizli_mod` arayüz güncellemelerini de kapatır.

## Kurulum

```
pip install -r requirements.txt
```

- Windows ve kurulu OpticStudio gerekir (ZOS-API, `pythonnet` ile yüklenir).
  Python ile OpticStudio aynı bit sayısında (64 bit) olmalıdır.
- Birden fazla OpticStudio sürümü kuruluysa `zos_common.baglan()` içindeki
  `kurulum_yolu` ile istenen sürüm verilebilir.

## Çalıştırma

```
python MTF_Yield_Analysis.py
```

Ayarlar (piksel aralığı, yield seviyeleri, dosya yolları, ...) her dosyanın
başındaki "User settings / KULLANICI AYARLARI" bölümündedir. Interactive
Extension ile çalışan scriptlerde önce OpticStudio'da **Programming >
Interactive Extension**'a basılır.

## Notlar

- `MTF_RawData.mat` gibi `.mat` çıktıları `scipy` ile yazılır ve MATLAB'de de
  açılır (metin listeleri hücre dizisi olarak saklanır).
- `EFL_Yield_Analysis.py`, Python sürümünün yazdığı `MTF_RawData.mat`'i doğrudan
  okur. MATLAB sürümünün yazdığı dosyadaki `string` dizileri scipy ile
  okunamadığından, o durumda MTF OpticStudio ile yeniden hesaplanır.
- MATLAB'deki `Inf` (ör. `nFilesMax`) Python'da `None`, boş dizi `[]` ise
  `None` / `[]` olarak verilir; dosya başındaki açıklamalarda yazar.
