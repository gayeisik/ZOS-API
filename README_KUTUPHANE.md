# Optik kütüphanesi (PDF + Zemax dosyaları → aranabilir fihrist)

Yüzlerce kitap, rapor ve Zemax tasarımını **bir kere** okuyup fihrist çıkarır. Sonra
Continue'da (veya OpenCode'da) sorduğunuz sorularda model, kütüphaneden ilgili sayfaları
kendisi bulur ve **hangi kitabın hangi sayfasından** aldığını söyler.

- Tamamen **yerel** çalışır: dosyalarınız hiçbir yere gönderilmez.
- Fihrist çıkarmak için yapay zekâ modeli **gerekmez**.
- Zemax dosyaları, **Zemax açılmadan** okunur: başlık, birim, açıklık, dalga boyları,
  fieldler, yüzeyler, camlar ve notlar.

## 1. Kurulum (bir kere)

VS Code'da **Terminal → New Terminal** açın, proje klasöründe şunu yazın:

```bat
pip install -r requirements.txt
```

## 2. Malzemeyi klasörlere koyun

```
C:\Egitim_Malzemesi\
   Kitaplar\              (PDF)
   Standartlar_Prosedurler\
   Tasarim_Raporlari\
   Zemax_Dosyalari\       (.zmx)
```
Alt klasörler de otomatik taranır. Desteklenen türler: `.pdf`, `.zmx`, `.txt`, `.md`.

## 3. Fihristi çıkarın

```bat
python -m kutuphane indeksle C:\Egitim_Malzemesi
```
- İlk seferde yüzlerce kitap için birkaç dakika sürebilir.
- Sonra yeni dosya ekleyince aynı komutu tekrar çalıştırın. **Sadece yeni veya değişen
  dosyalar** okunur, gerisi hızlı geçer.
- Adı **`MC_` ile başlayan dosyalar (Zemax Monte Carlo kopyaları) otomatik atlanır.**
  Başka dosyaları da atlamak için: `--haric "*_eski*"`. MC dosyalarını da okumak için:
  `--mc-dahil`.
- "UYARI: ... taranmış (resim) olabilir" çıkarsa o PDF'te yazı yok demektir; o dosya
  için yazı tanıma (OCR) gerekir.

Kontrol:
```bat
python -m kutuphane durum
python -m kutuphane ara "petzval toplamı nasıl azaltılır"
python -m kutuphane ara "N-SK16" --tur zmx
```

## 4. Continue'ya bağlayın

Continue'nun ayar dosyasını açın: Continue panelinde sağ üstteki **dişli** simgesi →
config dosyası. Dosya genelde `C:\Users\<kullanıcı>\.continue\config.yaml` konumundadır.
Dosyaya şu bölümü ekleyin (zaten bir `mcpServers:` satırı varsa yalnızca `- name:` kısmını
onun altına ekleyin). Yolları kendi bilgisayarınıza göre düzeltin:

```yaml
mcpServers:
  - name: Kutuphane
    command: C:\Users\<kullanıcı>\AppData\Local\Programs\Python\Python312\python.exe
    args:
      - C:\...\ZOS-API\kutuphane\mcp_server.py
      - --indeks
      - C:\...\ZOS-API\kutuphane_indeks
```

> `python.exe`'nin tam yolunu öğrenmek için terminalde `where python` yazın.

VS Code'u yeniden yükleyin (`Ctrl+Shift+P` → **Developer: Reload Window**).
Continue panelinde modu **Agent** yapın (MCP araçları yalnızca Agent modunda kullanılır).
Artık şöyle sorabilirsiniz:

> Kütüphaneye bakarak: Cooke triplette alan eğriliğini azaltmanın yollarını kaynaklarıyla anlat.

> Kütüphanedeki Zemax tasarımlarından N-SK16 kullananları listele.

Model şu üç aracı kullanır:

| Araç | Ne yapar |
|---|---|
| `kutuphanede_ara` | Kitap, rapor ve tasarımlarda arar; en ilgili parçaları kaynaklarıyla getirir |
| `sayfa_oku` | Bulunan bir sayfanın tamamını getirir |
| `kutuphane_durumu` | Kütüphanede kaç dosya olduğu, son güncelleme zamanı |

## 5. Continue olmadan, terminalden sorma

`config.yaml`'da şirket modeli tanımlıysa (Zemax ajanıyla aynı dosya):
```bat
python -m kutuphane sor "Cooke triplette alan eğriliği nasıl azaltılır?"
```

## Eski sürümden geçiş (fihrist.pkl → fihrist.sqlite)

Fihrist artık diskte bir veritabanı olarak tutuluyor: açılışı anlık, arama saniyenin
yüzde biri kadar sürüyor, bellek kullanmıyor. Eski sürümle fihrist çıkardıysanız aynı
`indeksle` komutunu bir kez daha çalıştırın: dosyalar **yeniden okunmaz**, önbellekten
dönüştürülür; bitince eski `fihrist.pkl` silinir. Dönüştürme sırasında, `kutuphane_indeks`
klasörünün şu anki boyutu kadar boş disk alanı gerekir.

## Sınırlar
- Arama **kelime tabanlıdır**: Sorunuzda kitaptaki terimleri kullanın. Kitaplar
  İngilizceyse İngilizce terimlerle arama daha iyi sonuç verir (ör. "field curvature").
  Model, Continue'da bunu çoğu zaman kendisi yapar.
- Taranmış PDF'ler için şimdilik OCR yok.
- Word (.docx) dosyalarını PDF olarak kaydedip ekleyin.
- Bu sistem modeli **eğitmez**; modele her soruda doğru sayfaları gösterir.
