# Python ZOS-API scriptleri

## extender_tasarim.py — Extender tasarımı, Aşama 1

15–300 mm sürekli zoom MWIR objektifin önüne konacak 2x afokal extender'ı
speclerden kurar ve optimize eder. Sistem **tersten** kurulur: objektifin giriş
pupili STOP olur, ışık extender'dan geçip dış dünyaya kolime çıkar.

**Gereksinimler:** OpticStudio 2025 R2, Python + `pythonnet`.

**Çalıştırma:**
1. OpticStudio'daki açık çalışmayı kaydet. Script sistemi silip yeniden kurar.
2. OpticStudio'da **Programming > Interactive Extension**'a bas.
3. `python extender_tasarim.py`

Bütün specler dosyanın başındaki `AYAR` sözlüğündedir. `adim_adim = True`
iken her adımda durur, Enter'a basınca devam eder.

**Çıktılar:** `Extender_Tasarim_Cikti/<tarih_saat>/` klasöründe her aday için
`.zmx` dosyası ve `extender_ozet.csv`. En iyi tasarım OpticStudio'ya yüklenir.

`zos_baglanti.py`: ortak ZOS-API bağlantısı (Interactive Extension / Standalone).
