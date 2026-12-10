# ZOS-API MATLAB scriptleri

Bu branch'te yalnızca MATLAB kodları var. Python kodları (bu scriptlerin
Python karşılıkları dahil) `python` branch'inde.

ZOS-API ile çalışan scriptler resmi Zemax MATLAB standalone bağlantısını
kullanır (`InitConnection` / `CleanupConnection`). Her dosyanın başında ne
yaptığı, nasıl çalıştığı, hesapları ve "User settings" bölümü yazar.

| Dosya | Ne yapar | OpticStudio gerekir mi? |
|---|---|---|
| `EFL_Batch_Analysis.m` | EFL toplu analizi | Evet |
| `EFL_Yield_Analysis.m` | Yield'e göre EFL analizi | Evet |
| `FOV_Analysis.m` | Görüş açısı (FOV) analizi | Hayır |
| `Error_Analysis.m` | EFL ve FOV hata analizi | Hayır |
| `MTF_Yield_Analysis.m` | MTF yield analizi | Evet |
| `MTF_Yield_Analysis_FieldLimit.m` | MTF yield analizi, field sınırlı | Evet |
| `Compensator_Error_MTF.m` | Kompanzatör hatası – MTF analizi | Evet |
| `Compensator_OnOff_MTF.m` | Kompanzatörlü / kompanzatörsüz MTF | Evet |
| `Afokal_Pencere_Analizi.m` | Afokal pencere analizi | Evet |
| `Afokal_Tolerans_Analizi.m` | Afokal tolerans analizi | Evet |
| `Afokal_Tolerans_Analizi_v2.m` | Afokal tolerans analizi, v2 | Evet |
| `Hizalama_Tolerans_Analizi.m` | Hizalama tolerans analizi | Evet |
| `Boresight_Focus_Analysis.m` | Boresight analizi, sonsuz → yakın odak | Evet |
| `Boresight_Focus_Analysis_Paraxial.m` | Boresight analizi, paraxial / afokal olmayan | Evet |
| `Cassegrain_Model_Olustur.m` | Cassegrain model oluşturucu | Evet |
| `Distorsiyonlu_Buyutme_Analizi.m` | Distorsiyonlu büyütme analizi (anlatım: `Distorsiyonlu_Buyutme_Anlatim.pdf`) | Evet |
| `Iki_Sistem_Buyutme_Analizi.m` | İki sistem büyütme tolerans analizi | Evet |
| `Eslestirmeli_Montaj_Analizi.m` | Eşleştirmeli montaj analizi | Evet |
| `MC_IRR_Dagilim.m` | Monte Carlo IRR dağılımı (TEZI / TIRR), ölçümle karşılaştırma | Evet |
| `IRR_Olcum_Oku.m` | `MC_IRR_Dagilim.m`'in kullandığı ölçüm okuma fonksiyonu | – |
| `Uretilebilirlik_Raporu.m` | Üretilebilirlik raporu: her lensin ISO tarzı çizimi, asferik / Binary 2 yüzeylerin sag tablosu ve curvature grafikleri (A4 PDF) | Evet |
