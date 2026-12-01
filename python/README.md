# ZOS-API Python sürümleri

Bu klasördeki her `.py` dosyası, üst klasördeki aynı adlı MATLAB (`.m`) kodunun
Python karşılığıdır. MATLAB dosyaları olduğu gibi duruyor; iki sürüm aynı
girdileri okur, aynı hesapları yapar ve aynı çıktı klasörlerine aynı adlı
dosyaları (Excel, PNG, PDF rapor, .mat) yazar.

| Python | MATLAB | OpticStudio gerekir mi? |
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

`zos_common.py` ortak yardımcı modüldür (ZOS-API bağlantısı, klasör/giriş/liste
pencereleri, ilerleme çubuğu, yield hesabı, Excel yazma, A4 PDF rapor sayfaları).
MATLAB'de her dosyanın sonunda tekrar eden yardımcı fonksiyonlar burada bir kez
yazılmıştır. Scriptler bu dosyayla aynı klasörde durmalıdır.

## Kurulum

```
pip install -r requirements.txt
```

- Windows ve kurulu OpticStudio gerekir (ZOS-API, `pythonnet` ile resmi Zemax
  Python standalone örneğindeki yöntemle yüklenir). Python ile OpticStudio aynı
  bit sayısında (64 bit) olmalıdır.
- Birden fazla OpticStudio sürümü kuruluysa `zos_common.baglan()` içindeki
  `kurulum_yolu` ile istenen sürüm verilebilir.

## Çalıştırma

```
cd python
python MTF_Yield_Analysis.py
```

Ayarlar (piksel aralığı, yield seviyeleri, dosya yolları, ...) MATLAB'deki gibi
her dosyanın başındaki "User settings / KULLANICI AYARLARI" bölümündedir.

## Notlar

- `MTF_RawData.mat` gibi `.mat` çıktıları `scipy` ile yazılır ve MATLAB'de de
  açılır (metin listeleri hücre dizisi olarak saklanır).
- `EFL_Yield_Analysis.py`, Python sürümünün yazdığı `MTF_RawData.mat`'i doğrudan
  okur. MATLAB sürümünün yazdığı dosyadaki `string` dizileri scipy ile
  okunamadığından, o durumda MTF OpticStudio ile yeniden hesaplanır.
- MATLAB'deki `Inf` (ör. `nFilesMax`) Python'da `None`, boş dizi `[]` ise
  `None` / `[]` olarak verilir; dosya başındaki açıklamalarda yazar.
