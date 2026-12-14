# Zemax'ı Continue'ya bağlamak

Continue'da sohbet ederken model, **OpticStudio'da açık olan tasarımı** okuyabilir,
değiştirebilir, optimize edebilir ve MTF'e bakabilir. Değişiklikleri Zemax penceresinde
**canlı** görürsünüz.

## Kurulum (bir kere)

**1. Zemax bağlantı parçası kurulu mu?** Terminalde:
```
python -c "import clr; print('tamam')"
```
`tamam` yazıyorsa geçin. Hata verirse: `pip install pythonnet`. O da hata verirse
Python sürümünüz (3.15) için henüz desteklenmiyor olabilir; çıktıyı Claude'a gönderin.

**2. Continue ayar dosyasına ekleyin** (`%USERPROFILE%\.continue\config.yaml`).
`mcpServers:` satırı zaten var (Kutuphane için); onu tekrar yazmayın, Kutuphane
bloğunun **altına** şunu ekleyin. `- name` satırı, Kutuphane'nin `- name` satırıyla
**aynı hizada** olmalı:

```yaml
  - name: Zemax
    command: C:\Users\gayeisik\AppData\Local\Programs\Python\Python315\python.exe
    connectionTimeout: 120000
    args:
      - C:\Users\gayeisik\Documents\ZOS-API-proje\ZOS-API\zemax_agent\mcp_server.py
```

Kaydedin, `Ctrl+Shift+P` → **Reload Window**. Continue → dişli → **Tools** ekranında
**Zemax**'ın yanında yeşil nokta görünmeli.

## Her kullanımda

1. OpticStudio'yu açın, çalışacağınız tasarımı açın.
2. OpticStudio'da **Programming → Interactive Extension**'a basın
   (açılan pencere "bağlantı bekleniyor" der; açık bırakın).
3. Continue'da **Agent** modunda konuşun:
   > Açık tasarımın özetini çıkar ve MTF'ine bak.
   > Kenar alanda MTF neden düşük? Merit fonksiyonundaki en büyük katkılar neler?
   > 4. ve 6. yüzeylerin yarıçaplarını değişken yap ve optimize et, sonra MTF'i karşılaştır.
   > Bu hali "deneme_v2" adıyla kaydet.

## Güvenlik

- Tasarımı değiştiren **ilk** işlemden önce açık tasarımın **yedeği otomatik alınır**
  (`zemax_ciktilari\yedek_<tarih>.zmx`).
- Kayıtlar her zaman **kopya** olarak `zemax_ciktilari` klasörüne yapılır. Açık
  dosyanızın üstüne yazılmaz. Asıl dosyayı kaydetmek isterseniz OpticStudio'da kendiniz
  Ctrl+S yaparsınız.
- Model sayıları uydurmasın diye her değeri Zemax'tan almak zorunda.

## Onay ayarları (Continue → Tools → Zemax)

| Araç | Ne yapar | Öneri |
|---|---|---|
| zemax_ozet, zemax_yuzeyler, zemax_merit_fonksiyonu, zemax_mtf_analizi, zemax_spot | Okur, ölçer | Automatic |
| zemax_kopya_kaydet, zemax_yedek_al | Kopya/yedek kaydeder | Automatic |
| zemax_yuzey_degistir, zemax_degisken_yap, zemax_optimize, zemax_operand_ekle | Açık tasarımı değiştirir | Tercihinize bağlı (yedek otomatik alınıyor) |
| zemax_yuzey_ekle, zemax_yuzey_sil | Yüzey ekler/siler | Ask First önerilir |
| zemax_afokal_ayarla | Afocal Image Space kutusunu açar/kapatır | Ask First önerilir |
| zemax_merit_kur | Mevcut merit fonksiyonunu **siler**, yenisini kurar | **Ask First** |
| zemax_dosya_ac | Açık tasarımı kapatıp başka dosya açar | **Ask First** |

## Ayarlar (isteğe bağlı)

Piksel aralığı varsayılan 15 µm. Değiştirmek için `args` listesine iki satır ekleyin:
```yaml
      - --pixel
      - "12"
```
MTF analizi Nyquist'i buna göre hesaplar. Zemax'ı görünmez arka planda açtırmak için
(`extension` yerine) `--mode` ve `standalone` satırlarını ekleyin.

## Zemax olmadan deneme

`args` listesine `--mock` eklerseniz Zemax yerine sahte bir triplet kullanılır;
yalnızca Continue bağlantısını denemek içindir, sayılar gerçek değildir.
