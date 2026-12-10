# Zemax tasarım ajanı (dil modeli + ZOS-API + Python)

Şirket içi bir dil modeli Zemax OpticStudio'yu **araçlar üzerinden** yönetir.
Hesapları her zaman Zemax yapar; analizler Python'da (numpy/matplotlib) yapılır.
Model yalnızca karar verir ve yorumlar.

```
Hedef (metin) ──► Dil modeli ──araç çağrısı──► Python ──ZOS-API──► OpticStudio
                      ▲                            │
                      └──── özet sonuçlar ◄────────┘  (MTF, merit, spot, EFL...)
```

## Klasör yapısı

| Dosya | Görevi |
|---|---|
| `zemax_agent/zemax_backend.py` | ZOS-API bağlantısı (pythonnet), yüzey okuma/yazma, optimizasyon, FFT MTF, RMS spot |
| `zemax_agent/analysis.py` | MTF özeti (Nyquist/4, /2, Nyquist), hedef kontrolü, önce/sonra karşılaştırma, PNG + CSV |
| `zemax_agent/tools.py` | Modelin çağırabileceği araçlar ve güvenlik kuralları |
| `zemax_agent/agent.py` | Model ↔ araç döngüsü, sistem talimatı |
| `zemax_agent/mock_backend.py` | Zemax olmadan test için sahte arka uç |
| `config.example.yaml` | Ayarlar (model sunucusu, Zemax modu, piksel, MTF hedefleri) |

## Kurulum (Windows, OpticStudio kurulu bilgisayar)

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy config.example.yaml config.yaml
```

`config.yaml` içinde düzenlenecekler:
- `llm.base_url` ve `llm.model`: VS Code'da eklediğiniz modelin sunucu adresi ve adı.
- API anahtarı gerekiyorsa dosyaya yazmayın: `set LLM_API_KEY=...`
- `analysis.pixel_pitch_um` ve `analysis.mtf_targets`

> Python sürümü OpticStudio ile aynı bit genişliğinde (64-bit) olmalı.

## Çalıştırma

**1) Önce Zemax'sız deneme (`--mock`).** Zemax açılmaz; yerine basit bir sahte lens kullanılır.
Amaç yalnızca şirket modelinin bağlandığını ve araçları doğru çağırdığını görmektir. Çıkan sayılar
gerçek optik sonuç **değildir**. Bu adım çalışıyorsa sonraki adıma geçin:
```bat
python -m zemax_agent --mock --goal "EFL'i 50 mm'ye çek ve MTF'i kontrol et"
```
Model araç çağırmıyor ve düz metin cevap veriyorsa `config.yaml`'da `tool_mode: "text"` yapın.

**2) Gerçek tasarım:**
```bat
python -m zemax_agent --file "C:\Tasarimlar\lens.zmx" ^
  --goal "EFL 50 mm sabit kalsın. Toplam uzunluk 60 mm'yi geçmesin. Nyquist/2'de en kötü MTF 0.30 üstüne çıksın. Camları değiştirmek serbest."
```

**3) Canlı izleme:** `config.yaml`'da `zemax.mode: "extension"` yapın, dosyayı OpticStudio'da açın,
**Programming → Interactive Extension**'a basın ve `--file` vermeden çalıştırın. Ajanın
yaptığı değişiklikleri Zemax penceresinde canlı olarak görürsünüz.

## Çıktılar (`ajan_ciktilari/<tarih_saat>/`)
- `RAPOR.md`: modelin raporu (ne değişti, neden, önce/sonra)
- `MTF_<etiket>.png / .csv`: her analiz adımının grafiği ve ham verisi
- `<isim>.zmx`: ajanın kaydettiği ara tasarımlar (**orijinal dosyanın üstüne yazılmaz**)
- `konusma.json`: tüm model–araç konuşması (denetim ve fine-tuning verisi için)

## Güvenlik ve sınırlar
- Model yalnızca `tools.py`'deki araçları çağırabilir; dosya silme veya komut çalıştırma yetkisi yoktur.
- Kayıtlar yalnızca çıktı klasörüne yapılır.
- Merit fonksiyonunu ajan kurar (`build_merit_function`): Zemax Optimization Wizard ile RMS spot
  veya wavefront, cam ve hava kalınlık sınırları, hedefinizden gelen EFL ve maksimum uzunluk kısıtları.
  Gerekirse `add_operand` ile ek operand ekler. Kendi merit fonksiyonunuzu korumak istiyorsanız
  hedefe "merit fonksiyonuna dokunma" yazın.
- Sonuçlar bir başlangıç noktasıdır. Tolerans ve üretilebilirlik kontrolünü mühendis yapmalıdır
  (bunun için mevcut MATLAB scriptleri kullanılabilir).

## Test
```bat
pip install pytest
python -m pytest tests
```
