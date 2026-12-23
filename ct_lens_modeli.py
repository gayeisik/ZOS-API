"""
TOMOGRAFİDEN 3D MODEL, ÖLÇÜM VE LENS TAHMİNİ (Python)

NE YAPAR
  1. Tomografi (X-ışını CT) kesitlerinden objektifin TAMAMINI 3D yapar: cam ve
     mekanik parçalar yoğunluklarına göre ayrılır, birbirine değmeyen her parça
     ayrı renkte gösterilir ve STL olarak kaydedilebilir.
  2. Boyunu bildiğiniz bir elemanda iki nokta seçersiniz (referans); ölçek
     buradan bulunur ve diğer bütün ölçüler mm'ye çevrilir.
  3. İstenen her yerde iki nokta arası ölçü alınır (kesitte veya 3D'de).
  4. Merceklere birer kez tıklanınca R1, R2, merkez kalınlığı, çap ve hava
     aralıkları hesaplanır; temiz (idealleştirilmiş) 3D mercek modeli üretilir.

KURULUM
  pip install numpy scipy matplotlib pyvista tifffile imageio pydicom av

ÇALIŞTIRMA
  python ct_lens_modeli.py                 dosya/klasör seçme penceresi açılır
  python ct_lens_modeli.py demo            ölçüleri bilinen sentetik objektif
  python ct_lens_modeli.py KLASOR          tif/png/jpg/bmp/dcm kesit klasörü
  python ct_lens_modeli.py goruntu.png     tek kesit (3D yalnızca mercek modeli olur)
  python ct_lens_modeli.py top.wmv right.wmv front.wmv
                                           kesit kaydırma videoları (ya da videoların klasörü)
  python ct_lens_modeli.py v.raw --raw-boyut 1000 1000 800 --raw-tip uint16
  Seçenekler: --voksel, --oran, --kucult, --esikler, --cikti  (açıklama için --help)

VİDEO (.wmv .avi .mp4 ...)
  Videonun her karesi bir kesit sayılır; hacim EN ÇOK KARELİ videodan (ya da --ana
  ile seçilenden) kurulur. Kareler arası mesafe, diğer görünüşlerdeki gerçek
  oranlardan otomatik bulunur; tek video varsa --oran 1 1 K girilmelidir.
  Video, kesitlerin içinden sabit hızla geçmelidir. Dönen 3D model videosu kullanılamaz.
  Yazı/ölçek çubuğu karışırsa --kirp X Y GENISLIK YUKSEKLIK ile ana videoyu kırpın.
  Video 8 bit ve sıkıştırılmıştır; orijinal kesitler (TIFF/DICOM/RAW) varsa onlar daha iyidir.

KULLANIM (kesit penceresi)
  Referans  : "Bilinen boy" kutusuna mm değerini yazıp Enter'a basın, "Referans"a
              basın, elemanın iki ucuna tıklayın. Noktalar en yakın kenara oturtulur.
  Ölç       : iki uca tıklayın; sonuç mm olarak yazılır.
  Mercekler : her merceğin ORTASINA (optik eksen yakınına) birer kez tıklayın,
              "Hesapla"ya basın. Kesit optik eksenden geçmelidir. Yapıştırılmış
              merceklerde her eleman için ayrı tıklayın.
  Mercek ref: ölçek, hesaplanmış bir mercekten de alınabilir: "1:D=20", "1:CT=5",
              "2:R1=22" yazıp Enter (en hassas yöntem).
  3D        : tüm parçaları açar.
  STEP / STL: katı modelleri kaydeder (önce referans ölçü; tercihen mercekler de).
      OBJEKTIF.step  : mercekler (küresel yüzeyli) ve optik eksen etrafında dönen mekanik
                       (silindir, düzlem, koni). Temiz, ölçü alınabilir CAD modeli.
      TUM_CIHAZ.step : mercekler + bütün mekanik. Dönel olmayan parçalar küçük düz
                       üçgen yüzlerden oluşan katıdır; şekli gösterir, temiz CAD değildir.
      Optik eksen z'dir, z = 0 birinci merceğin ön tepe noktasıdır.
KULLANIM (3D pencere)
  Sol tuş döndürür, tekerlek yakınlaştırır. Yüzeye SAĞ TIK nokta seçer; her iki
  noktada bir ölçü çıkar. 'k': son ölçüyü referans yapar (Bilinen boy ile).
  'x': kesmeyi açar/kapatır, 'y': kesme yönünü değiştirir, alttaki çubuk
  kesiti kaydırır. Kesim yüzünde de nokta seçilebilir. 'q': kapatır.

SINIRLAR
  - Dönel modele vida deliği, yarık, diş gibi ayrıntılar girmez. STEP'te unsur
    ağacı/eskiz yoktur; ölçüler Profil_olculeri_mm.csv dosyasındadır.
  - Aynı yoğunlukta ve birbirine değen parçalar tek parça görünür (ör. alüminyum
    yuva + ara halka, bazen alüminyum + cam). Ölçü almak yine mümkündür.
  - Tek ölçek kullanılır; kesit aralığı piksel boyundan farklıysa oranı --voksel
    ile (yalnızca oran biliniyorsa --oran 1 1 2) girilmelidir, yoksa eksen yönündeki ölçüler yanlış olur.
  - Cam türü/kırılma indisi CT'den belirlenemez. Asferik katsayı hesaplanmaz.
"""
import argparse
import csv
import re
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi

KESIT_SAYISI = 8         # mercek ölçümünde eksenden geçen kesit sayısı
YUMUSATMA = 1.0          # piksel
KENAR_ARAMA = 40         # bulanık kenarın en büyük genişliği (piksel)
GRI_TOLERANS = 0.18      # mercek içinde izin verilen bağıl gri sapması
FIT_ORANI = 0.93         # yüzeyin fit edilen kısmı (pah dışarıda kalır)
AG_BOYUTU = 400          # 3D ağ için hacmin en büyük kenarı (voksel); --ayrinti
EN_COK_PARCA = 80        # en büyük kaç parça alınsın
EN_COK_UCGEN = 12000     # ağdan üretilen katı modeldeki toplam yüz sayısı
EN_KUCUK_PARCA = 300     # bundan küçük parçalar (voksel, küçültülmüş hacimde) atılır
RENKLER = ["#3378d9", "#ed8c24", "#33a673", "#bf59a6", "#8c73cc", "#ccA626"]


# ==================== VERİ OKUMA ====================
def _gri(g):
    g = np.asarray(g)
    if g.ndim == 3 and g.shape[2] in (3, 4):
        g = g[..., :3].mean(axis=2).astype(np.float32)
    elif g.ndim == 3 and g.shape[2] == 2:
        g = g[..., 0]
    if g.ndim != 2:
        raise ValueError(f"Beklenmeyen görüntü boyutu: {g.shape}")
    return g


def _dicom_oku(dosyalar):
    import pydicom
    ds = [pydicom.dcmread(f) for f in dosyalar]
    ilk = ds[0]
    vox = None
    if len(ds) == 1 and int(getattr(ilk, "NumberOfFrames", 1) or 1) > 1:
        V = ilk.pixel_array                                   # tek dosyada tüm kesitler
        dz = getattr(ilk, "SpacingBetweenSlices", None) or getattr(ilk, "SliceThickness", None)
    else:
        if len(ds) > 1 and all(hasattr(d, "ImagePositionPatient") and
                               hasattr(d, "ImageOrientationPatient") for d in ds):
            yon = np.array(ilk.ImageOrientationPatient, float)
            n = np.cross(yon[:3], yon[3:])
            konum = np.array([np.dot(n, np.array(d.ImagePositionPatient, float)) for d in ds])
            s = np.argsort(konum)
            ds = [ds[i] for i in s]
            dz = float(np.median(np.diff(konum[s])))
        else:
            ds.sort(key=lambda d: int(getattr(d, "InstanceNumber", 0) or 0))
            dz = getattr(ilk, "SpacingBetweenSlices", None) or getattr(ilk, "SliceThickness", None)
        V = np.stack([d.pixel_array * float(getattr(d, "RescaleSlope", 1) or 1)
                      + float(getattr(d, "RescaleIntercept", 0) or 0) for d in ds]).astype(np.float32)
    ps = getattr(ilk, "PixelSpacing", None) or getattr(ilk, "ImagerPixelSpacing", None)
    if ps is not None:
        dz = float(dz) if dz else float(ps[0])
        vox = [float(ps[1]), float(ps[0]), dz]
    return V, vox


def veri_oku(yol, raw_boyut=None, raw_tip="uint16", kucult=1):
    """Hacmi [kesit, satır, sütun] olarak ve biliniyorsa voksel boyunu (x, y, z mm) döndürür."""
    import imageio.v3 as iio
    yol, vox, a = Path(yol), None, kucult
    if yol.is_dir():
        uygun = {".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp", ".dcm", ".ima"}
        dosyalar = [f for f in yol.iterdir() if f.suffix.lower() in uygun]
        if not dosyalar:
            raise SystemExit(f"Klasörde uygun görüntü bulunamadı: {yol}")
        if len({f.suffix.lower() for f in dosyalar}) > 1:
            raise SystemExit("Klasörde farklı türde görüntüler var; yalnızca kesitleri bırakın.")
        dosyalar.sort(key=lambda f: [int(t) if t.isdigit() else t
                                     for t in re.split(r"(\d+)", f.name.lower())])
        if dosyalar[0].suffix.lower() in (".dcm", ".ima"):
            V, vox = _dicom_oku(dosyalar)
        else:
            V = None
            for i, f in enumerate(dosyalar):
                g = _gri(iio.imread(f))
                if V is None:
                    V = np.empty((len(dosyalar),) + g.shape, g.dtype)
                if g.shape != V.shape[1:]:
                    raise SystemExit(f"Kesit boyutları farklı: {f.name}")
                V[i] = g
    elif yol.is_file():
        uz = yol.suffix.lower()
        if uz in (".raw", ".vol"):
            if not raw_boyut:
                raise SystemExit(".raw/.vol için --raw-boyut NX NY NZ girin.")
            nx, ny, nz = raw_boyut
            V = np.fromfile(yol, dtype=np.dtype(raw_tip).newbyteorder("<"))
            if V.size != nx * ny * nz:
                raise SystemExit("Dosya boyu --raw-boyut / --raw-tip ile uyuşmuyor.")
            V = V.reshape(nz, ny, nx)
        elif uz in (".dcm", ".ima"):
            V, vox = _dicom_oku([yol])
        elif uz in (".tif", ".tiff"):
            import tifffile
            V = tifffile.imread(yol)
            if V.ndim == 3 and V.shape[2] in (3, 4):
                V = _gri(V)
        else:
            V = _gri(iio.imread(yol))
    else:
        raise SystemExit(f"Bulunamadı: {yol}")
    if V.ndim == 2:
        V = V[None]
    if a > 1:
        V = _blok_ortalama(V, (1 if V.shape[0] == 1 else a, a, a)).astype(np.float32)
        vox = [v * a for v in vox] if vox else None
    return V, vox


# ==================== VİDEO ====================
VIDEO = {".wmv", ".avi", ".mp4", ".mov", ".mkv", ".mpg", ".mpeg", ".m4v", ".asf"}


def _kareler(yol):
    import av
    with av.open(str(yol)) as c:
        if not c.streams.video:
            raise SystemExit(f"Videoda görüntü akışı yok: {yol}")
        c.streams.video[0].codec_context.thread_type = "AUTO"
        for f in c.decode(video=0):
            yield f


def video_tara(yol, kirp=None):
    """Kare sayısını ve parçanın bulunduğu bölgeyi bulur: n, (y0, y1, x0, x1)."""
    yol = Path(yol)
    n = top = kare = enb = onceki = None
    renkli, durgun = 0.0, 0
    print(f"{yol.name} taranıyor...", flush=True)
    for i, f in enumerate(_kareler(yol)):
        g = f.to_ndarray(format="gray")
        x = g.astype(np.float32)
        if i == 0:
            top, kare, enb = np.zeros_like(x, np.float64), np.zeros_like(x, np.float64), g.copy()
        elif np.abs(x - onceki).mean() < 0.02:
            durgun += 1
        if i % 50 == 0:
            c = f.to_ndarray(format="rgb24").astype(np.int16)
            renkli = max(renkli, float((np.ptp(c, axis=2) > 80).mean()))
        top += x
        kare += x**2
        np.maximum(enb, g, out=enb)
        onceki, n = x, i + 1
    if not n or n < 10:
        raise SystemExit(f"{yol.name}: yalnızca {n or 0} kare var, kesit yığını olarak kullanılamaz.")
    H, W = enb.shape
    if kirp:
        x0, y0, w, h = kirp
        y1, x1 = min(H, y0 + h), min(W, x0 + w)
        if not (0 <= x0 < x1 and 0 <= y0 < y1):
            raise SystemExit("--kirp görüntünün dışında kalıyor.")
    else:                                                        # kareden kareye değişen bölge = parça
        std = np.sqrt(np.maximum(kare / n - (top / n)**2, 0))
        zemin = np.median(np.r_[enb[0], enb[-1], enb[:, 0], enb[:, -1]])
        degisen = ndi.binary_opening(std > 6, iterations=2)
        etiket, m = ndi.label(ndi.binary_closing(np.pad(degisen | (enb > zemin + 40), 4), iterations=3)[4:-4, 4:-4])
        if m == 0 or not degisen.any():
            raise SystemExit(f"{yol.name}: kareler arasında değişen bölge bulunamadı.")
        sayi = np.bincount(etiket[degisen], minlength=m + 1)
        sayi[0] = 0
        dy, dx = ndi.find_objects(etiket)[int(np.argmax(sayi)) - 1]
        pay = 8
        y0, y1, x0, x1 = max(0, dy.start - pay), min(H, dy.stop + pay), max(0, dx.start - pay), min(W, dx.stop + pay)
    print(f"{yol.name}: {n} kare, {W}x{H}; kullanılan bölge (--kirp): {x0} {y0} {x1 - x0} {y1 - y0}")
    if durgun > 0.05 * n:
        print(f"  UYARI: {durgun} kare bir öncekiyle aynı. Video ortasında duraklama varsa eksen ölçüleri bozulur.")
    if renkli > 0.002:
        print("  UYARI: görüntüde renkli çizgi/yazı var; parçanın üstünden geçiyorsa ölçümü etkileyebilir.")
    return n, (y0, y1, x0, x1)


def video_oku(yol, n, bolge, hacim=True):
    """Hacim [kare, satır, sütun] (8 bit; hacim=False ise None) ve üç eksendeki gri profiller.
    Profil: eksen boyunca toplam gri; aynı parça her görünüşte aynı profili verir."""
    y0, y1, x0, x1 = bolge
    V = np.empty((n, y1 - y0, x1 - x0), np.uint8) if hacim else None
    P = [np.zeros(n), np.zeros(y1 - y0), np.zeros(x1 - x0)]
    for i, f in enumerate(_kareler(yol)):
        g = f.to_ndarray(format="gray")[y0:y1, x0:x1]
        if hacim:
            V[i] = g
        P[1] += g.mean(axis=1)
        P[2] += g.mean(axis=0)
        P[0][i] = g.mean()
    return V, [p - np.percentile(p, 2) for p in P]


def _profil_esle(p, q):
    """q(a*i + b) ~ p(i) olacak a'yı bulur. Döndürür: (uyum 0-1, a)."""
    from scipy.optimize import minimize_scalar
    dq = np.gradient(ndi.gaussian_filter1d(np.pad(q, 10), 1.5))

    def uyum(a, x):
        y = np.interp(np.arange(-10, len(x) * a + 10) / a, np.arange(len(x)), x, 0, 0)
        d = np.gradient(ndi.gaussian_filter1d(y, 1.5))
        nd = len(d) + len(dq)
        c = np.fft.irfft(np.fft.rfft(dq, nd) * np.conj(np.fft.rfft(d, nd)), nd)
        return c.max() / (np.linalg.norm(d) * np.linalg.norm(dq) + 1e-12)
    en = (-1.0, 1.0)
    for x in (p, p[::-1]):                                       # görünüş ters yönde olabilir
        A = np.geomspace(0.1, 10, 460) * len(q) / len(p)
        u = [uyum(a, x) for a in A]
        a = A[int(np.argmax(u))]
        r = minimize_scalar(lambda t: -uyum(t, x), bounds=(a / 1.015, a * 1.015), method="bounded",
                            options=dict(xatol=a * 1e-5))
        en = max(en, (float(-r.fun), float(r.x)))
    return en


def kare_araligi(P, digerleri):
    """Ana videonun kare aralığı / piksel boyu oranını diğer görünüşlerin profillerinden bulur."""
    sonuc = []
    for ad, D in digerleri:
        Q, en = D[1:], (-1, 1, 1)
        for i in (0, 1):                                         # kaydırma ekseni satır mı sütun mu?
            us, a = _profil_esle(P[0], Q[i])
            ux, c = max(_profil_esle(P[1], Q[1 - i]), _profil_esle(P[2], Q[1 - i]))
            en = max(en, (min(us, ux), a / c, i))
        print(f"  {ad}: kare aralığı = {en[1]:.4f} piksel (uyum %{100 * en[0]:.0f})")
        sonuc.append(en[:2])
    iyi = [q for q in sonuc if q[0] >= 0.85]
    if not iyi and len(sonuc) > 1:                               # bağımsız iki görünüş aynı değeri buldu mu?
        k = [q[1] for q in sonuc]
        if max(k) / min(k) < 1.005 and min(q[0] for q in sonuc) > 0.3:
            iyi = sonuc
            print("  Uyum düşük ama görünüşler aynı değeri veriyor: kabul edildi.")
    if not iyi:
        return None
    u, k = np.array(iyi).T
    if len(k) > 1 and np.ptp(k) > 0.02 * k.mean():
        print("  UYARI: iki görünüş farklı kare aralığı veriyor; bilinen iki yönde ölçü alıp kontrol edin.")
    k = float(np.average(k, weights=u))
    print(f"  Kullanılan kare aralığı: {k:.4f} piksel")
    return k


def videolari_oku(yollar, kirp=None, ana=None, oran_gerekli=True):
    """Döndürür: hacim ve oran (x, y, z); oran bulunamazsa None."""
    if ana is not None and not 1 <= ana <= len(yollar):
        raise SystemExit(f"--ana 1 ile {len(yollar)} arasında olmalı.")
    if ana and not oran_gerekli:                                 # yalnız seçilen video gerekli
        yollar, ana = [yollar[ana - 1]], 1
    T = [video_tara(y, kirp if (len(yollar) == 1 or i + 1 == ana) else None) for i, y in enumerate(yollar)]
    i = ana - 1 if ana else int(np.argmax([t[0] for t in T]))
    print(f"Hacim '{Path(yollar[i]).name}' videosundan kuruluyor (değiştirmek için --ana 1/2/3).", flush=True)
    V, P = video_oku(yollar[i], *T[i])
    k = None
    if oran_gerekli and len(yollar) > 1:                         # diğer videolar bellekte tutulmaz
        print("Kare aralığı diğer görünüşlerden hesaplanıyor...", flush=True)
        k = kare_araligi(P, [(Path(y).name, video_oku(y, *t, hacim=False)[1])
                             for j, (y, t) in enumerate(zip(yollar, T)) if j != i])
    if k:
        print(f"  Sonraki sefer hızlı açmak için komutun sonuna ekleyin:  --ana {i + 1} --oran 1 1 {k:.4f}")
    return V, [1.0, 1.0, k] if k else None


def _blok_ortalama(V, adim):
    if max(adim) == 1:
        return V.astype(np.float32)
    n = [s // d for s, d in zip(V.shape, adim)]
    dz, dy, dx = adim
    out = np.empty(n, np.float32)
    for k in range(n[0]):
        p = V[k * dz:(k + 1) * dz, :n[1] * dy, :n[2] * dx].astype(np.float32).mean(axis=0)
        out[k] = p.reshape(n[1], dy, n[2], dx).mean(axis=(1, 3))
    return out


# ==================== PARÇALARA AYIRMA VE 3D AĞ ====================
def esik_bul(W):
    """Hava | cam/hafif malzeme | metal ayrımı için iki eşik (3 sınıflı Otsu)."""
    x = W.ravel()[::max(1, W.size // 2_000_000)]
    alt, ust = np.percentile(x, [0.1, 99.9])
    h, kenar = np.histogram(np.clip(x, alt, ust), 256)
    orta = (kenar[1:] + kenar[:-1]) / 2
    w, m = np.r_[0, np.cumsum(h / h.sum())], np.r_[0, np.cumsum(h / h.sum() * orta)]
    # S[i, j]: i..j-1 kutularından oluşan sınıfın (toplam)^2 / ağırlık katkısı
    dw = w[None, :] - w[:, None]
    S = np.where(dw > 1e-12, (m[None, :] - m[:, None])**2 / np.where(dw > 1e-12, dw, 1), 0)
    i, j = np.triu_indices(257, 1)
    ic = (i > 0) & (j < 256)
    i, j = i[ic], j[ic]
    en = int(np.argmax(S[0, i] + S[i, j] + S[j, 256]))
    return [float(orta[i[en] - 1]), float(orta[j[en] - 1])]


def parcalara_ayir(V, oran, esikler=None, en_buyuk=None):
    """Bağlı her parçanın üçgen ağını çıkarır. Koordinatlar piksel (x, y, z)."""
    import pyvista as pv
    boy = np.array(V.shape) * oran[::-1]
    a = max(1.0, boy.max() / (en_buyuk or AG_BOYUTU))
    adim = tuple(int(max(1, round(a / o))) for o in oran[::-1])
    W = _blok_ortalama(V, adim)
    aralik = np.array(adim) * oran[::-1]                        # z, y, x
    kayma = (np.array(adim) - 1) / 2 * oran[::-1]
    W = ndi.gaussian_filter(W, 0.6)
    if not esikler:
        esikler = esik_bul(W)
    t = sorted(esikler)
    hava = float(np.median(W[W < t[0]]))
    W = np.pad(W, 2, constant_values=hava)
    kayma = kayma - 2 * aralik

    parcalar = []
    if len(t) > 1:
        metal = W >= t[1]
        # Metal kenarındaki kısmi vokseller "cam kabuk" gibi görünmesin
        yakin = ndi.binary_dilation(metal, iterations=2)
        cam = ndi.binary_opening((W >= t[0]) & ~yakin)
        siniflar = [("hafif", cam, metal), ("metal", metal, None)]
    else:
        siniflar = [("kati", W >= t[0], None)]
    for tur, maske, haric in siniflar:
        etiket, n = ndi.label(maske)
        if n == 0:
            continue
        sayi = np.bincount(etiket.ravel())
        kutu = ndi.find_objects(etiket)
        for i in np.argsort(sayi[1:])[::-1][:EN_COK_PARCA] + 1:
            if sayi[i] < EN_KUCUK_PARCA:
                break
            dilim = tuple(slice(max(0, s.start - 3), s.stop + 3) for s in kutu[i - 1])
            bolge = ndi.binary_dilation(etiket[dilim] == i, iterations=2)
            if haric is not None:
                bolge &= ~haric[dilim]
            w = np.where(bolge, W[dilim], hava)
            ic = np.median(W[dilim][etiket[dilim] == i])
            # yüzey: hava ile parçanın tam ortası
            g = pv.ImageData(dimensions=w.shape[::-1], spacing=aralik[::-1],
                             origin=(np.array([q.start for q in dilim]) * aralik + kayma)[::-1])
            g["gri"] = w.ravel()
            ag = g.contour([(hava + ic) / 2], scalars="gri", method="flying_edges")
            if ag.n_points == 0:
                continue
            ag.clear_data()
            v = np.asarray(ag.points)
            parcalar.append(dict(tur=tur, ag=ag, gri=float(ic), boy=np.ptp(v, axis=0),
                                 hacim=abs(ag.volume),
                                 maske=etiket[dilim] == i, bas=[q.start for q in dilim],
                                 bolge=bolge, hava=hava))
    parcalar.sort(key=lambda p: -p["hacim"])
    for i, p in enumerate(parcalar, 1):
        p["no"] = i
    izgara = pv.ImageData(dimensions=W.shape[::-1], spacing=aralik[::-1], origin=kayma[::-1])
    izgara["gri"] = W.ravel()
    return parcalar, izgara, t


# ==================== ÖLÇÜ ALMA ====================
def ornekle(V, oran, P):
    """P: (..., 3) x, y, z piksel koordinatları. Hacim dışı = en düşük gri."""
    k = [P[..., 2] / oran[2], P[..., 1] / oran[1], P[..., 0] / oran[0]]
    if V.shape[0] == 1:
        k[0] = np.zeros_like(k[1])
    s = ndi.map_coordinates(V, k, output=np.float32, order=1, cval=np.nan)
    bos = np.isnan(s)
    if bos.any():
        s[bos] = 0 if bos.all() else np.nanmin(s)
    return s


def kenara_oturt(V, oran, p1, p2, arama=8):
    """İki ucu, aralarındaki doğru boyunca en yakın belirgin kenara taşır (piksel altı)."""
    p1, p2 = np.asarray(p1, float), np.asarray(p2, float)
    L = np.linalg.norm(p2 - p1)
    if L < 3:
        return p1, p2, (False, False)
    d, ad = (p2 - p1) / L, 0.25
    ara = min(arama, 0.45 * L)
    t = np.arange(-arama - 4, L + arama + 4, ad)
    p = ndi.gaussian_filter1d(ornekle(V, oran, p1 + t[:, None] * d).astype(float), 1.0 / ad)
    g = np.abs(np.gradient(p))
    sonuc, oldu = [], []
    for t0, ic in ((0.0, 1), (L, -1)):
        m = (t >= t0 - (arama if ic > 0 else ara)) & (t <= t0 + (ara if ic > 0 else arama))
        i = np.where(m)[0][1:-1]
        tepe = [j for j in i if g[j] >= g[j - 1] and g[j] > g[j + 1] and g[j] >= 0.5 * g[i].max()]
        if not tepe or g[i].max() < 0.1 * g.max():
            sonuc.append(t0); oldu.append(False); continue
        j = min(tepe, key=lambda q: abs(t[q] - t0))
        b = g[j - 1] - 2 * g[j] + g[j + 1]
        sonuc.append(t[j] + (0.5 * (g[j - 1] - g[j + 1]) / b if b else 0) * ad)
        oldu.append(True)
    return p1 + sonuc[0] * d, p1 + sonuc[1] * d, tuple(oldu)


# ==================== MERCEK ÖLÇÜMÜ ====================
class OlcumHatasi(Exception):
    pass


def _dikler(d, tek):
    if tek:
        return np.array([-d[1], d[0], 0.0]), np.zeros(3)
    yard = np.eye(3)[np.argmin(np.abs(d))]
    u = np.cross(yard, d)
    u /= np.linalg.norm(u)
    return u, np.cross(d, u)


def kesit_al(V, oran, p, d, aci):
    """Ekseni içeren kesit: satırlar r, sütunlar z (1 piksel adım)."""
    u, v = _dikler(d, V.shape[0] == 1)
    n = np.cos(aci) * u + np.sin(aci) * v
    ust = (np.array(V.shape[::-1]) - 1) * oran
    kose = np.array([[x, y, z] for x in (0, ust[0]) for y in (0, ust[1]) for z in (0, ust[2])]) - p
    z = np.arange(np.floor((kose @ d).min()), np.ceil((kose @ d).max()) + 1)
    rm = int(np.ceil(np.abs(kose @ n).max()))
    r = np.arange(-rm, rm + 1.0)
    return ornekle(V, oran, p + z[None, :, None] * d + r[:, None, None] * n), r, z


def _aralik(satir, g, tol, onceki):
    """Önceki satırın aralığıyla en çok örtüşen, gri değeri uygun kesintisiz aralık."""
    m = np.abs(satir - g) <= tol
    f = np.diff(np.r_[0, m.astype(np.int8), 0])
    a, b = np.where(f == 1)[0], np.where(f == -1)[0] - 1
    A, B = [], []
    for x, y in zip(a, b):                                       # 1-2 piksellik gürültü delikleri
        if A and x - B[-1] <= 3 and np.all(np.abs(satir[B[-1] + 1:x] - g) <= 2 * tol):
            B[-1] = y
        else:
            A.append(x); B.append(y)
    if not A:
        return None
    ort = np.minimum(B, onceki[1]) - np.maximum(A, onceki[0])
    i = int(np.argmax(ort))
    return None if ort[i] < 0 else [A[i], B[i]]


def _kenar(p, i, yon, g, zemin, eks):
    """i'den dışa doğru, mercek ile karşılaşılan İLK malzemenin gri ortasını geçen nokta."""
    idx = i + yon * np.arange(KENAR_ARAMA)
    idx = idx[(idx >= 0) & (idx < len(p))]
    d = p[idx] - g
    ilk = np.where(np.abs(d) > 0.15 * abs(g))[0]
    ilk = ilk[0] if len(ilk) else int(np.argmax(np.abs(d)))
    fark = d * np.sign(d[ilk])
    e, dar = ilk, False
    for n in range(ilk + 1, len(fark)):
        if fark[n] > fark[e]:
            e = n
        elif fark[n] < fark[e] - 0.05 * abs(g):
            dar = True
            break
        if n - ilk >= 4 and fark[n] - fark[n - 4] < 0.04 * fark[e]:
            break                                                # dış malzemenin düzlüğüne ulaşıldı
    yarim = fark[e] / 2
    # Dar hava aralığı bulanıklıktan tam karanlık görünmez; hava grisi esas alınır
    tamam = fark[e] > 0.1 * abs(g)
    if dar and d[ilk] < 0:
        if fark[e] > 0.55 * (g - zemin):
            yarim = (g - zemin) / 2
        else:                                                    # aralık çözünürlüğün altında
            tamam = False
    j = np.where(fark[:e + 1] >= yarim)[0]
    if not len(j) or j[0] == 0:
        return eks[idx[0]], tamam
    j = j[0]
    w = (yarim - fark[j - 1]) / (fark[j] - fark[j - 1])
    return eks[idx[j - 1]] + w * (eks[idx[j]] - eks[idx[j - 1]]), tamam


def kure_z(p, r):
    """z(r) = z0 + t r + c r^2 / (1 + sqrt(1 - c^2 r^2))"""
    return p[0] + p[1] * r + p[2] * r**2 / (1 + np.sqrt(np.maximum(1 - p[2]**2 * r**2, 1e-6)))


def kure_fit(r, z, yari):
    def J(p):
        k = np.sqrt(np.maximum(1 - p[2]**2 * r**2, 1e-6))
        return np.c_[np.ones_like(r), r, r**2 / (k * (1 + k))]
    q = np.polyfit(r, z, 2)
    p = np.array([q[2], q[1], 2 * q[0]])
    ok, cmax = np.ones(len(r), bool), 0.98 / np.abs(r).max()
    for _ in range(25):
        dp = np.linalg.lstsq(J(p)[ok], (z - kure_z(p, r))[ok], rcond=None)[0]
        p = p + dp
        p[2] = np.clip(p[2], -cmax, cmax)
        e = z - kure_z(p, r)
        s = 1.4826 * np.median(np.abs(e - np.median(e[ok])))
        yeni = np.abs(e) <= max(3.5 * s, 0.15)
        if yeni.sum() < 8:
            yeni = ok
        bitti = np.array_equal(yeni, ok) and np.abs(dp).max() < 1e-9
        ok = yeni
        if bitti:
            break
    j, e = J(p)[ok], (z - kure_z(p, r))[ok]
    s2 = (e**2).sum() / max(1, ok.sum() - 3)
    C = np.linalg.inv(j.T @ j) * s2
    # Asferiklik: küreyle açıklanamayan r^4 bileşeni (piksel)
    q4 = (r[ok] / yari)**4
    q4 = q4 - j @ np.linalg.lstsq(j, q4, rcond=None)[0]
    kk = q4 @ q4
    # x2: komşu satırların hataları bağımsız değil
    return dict(p=p, zs=2 * np.sqrt(C[0, 0]), cs=2 * np.sqrt(C[2, 2]),
                asf=(q4 @ e) / kk * np.ptp(q4), asf_s=2 * np.sqrt(s2 / kk) * np.ptp(q4))


def _tek_mercek(S, r, z, j0, g0, tol, zemin, no):
    i0, (nr, nz) = int(np.argmin(np.abs(r))), S.shape
    zs, uc, uc_ok = np.full((nr, 2), np.nan), [0.0, 0.0], [False, False]
    bas = _aralik(S[i0], g0, tol, [j0, j0])
    if bas is None:
        raise OlcumHatasi(f"Mercek {no}: tıklanan yerde homojen cam bölgesi bulunamadı.")
    for y, yon in enumerate((-1, 1)):
        g, ab, donuk, sizma = g0, list(bas), [False, False], 0
        i = i0 + y
        son = i0
        while 0 <= i < nr:
            yeni = _aralik(S[i], g, tol, ab)
            if yeni is None:
                break
            for t in (0, 1):            # komşu parçaya (yuva, ara halka) sızan taraf dondurulur
                if abs(yeni[t] - ab[t]) > 6 or yeni[t] in (0, nz - 1):
                    donuk[t] = True
            if all(donuk):                                       # iki yüzey birden bitti: mercek kenarı
                break
            sizma += any(donuk)
            yeni = [ab[t] if donuk[t] else yeni[t] for t in (0, 1)]
            if yeni[1] - yeni[0] < 2:
                break
            ab, son = yeni, i
            for t in (0, 1):
                if not donuk[t]:
                    zs[i, t] = _kenar(S[i], ab[t], 2 * t - 1, g, zemin, z)[0]
            # merkez-kenar gri değişimini (beam hardening) takip et
            g = 0.95 * g + 0.05 * np.clip(np.median(S[i, ab[0]:ab[1] + 1]), g0 - tol, g0 + tol)
            i += yon
        jm = int(round(sum(ab) / 2))
        uc[y], uc_ok[y] = _kenar(S[:, max(0, jm - 1):jm + 2].mean(axis=1), son, yon, g, zemin, r)
        uc_ok[y] = uc_ok[y] and sizma <= 5         # son satırlardaki bulanıklık sızma sayılmaz
    yari = FIT_ORANI * min(abs(uc[0]), abs(uc[1]))
    yuzey = []
    for t in (0, 1):
        ok = (np.abs(r) <= yari) & np.isfinite(zs[:, t])
        if ok.sum() < 8:
            raise OlcumHatasi(f"Mercek {no}: yüzey {t + 1} için yeterli nokta yok.")
        yuzey.append(kure_fit(r[ok], zs[ok, t], yari))
    return dict(gri=g0, uc=uc, D=uc[1] - uc[0], cap_ok=all(uc_ok), y=yuzey)


def _kesit_olc(S, r, z, ztik):
    S = ndi.gaussian_filter(S.astype(float), YUMUSATMA)
    i0 = int(np.argmin(np.abs(r)))
    j0 = [int(np.argmin(np.abs(z - t))) for t in ztik]
    gri = [float(np.median(S[max(0, i0 - 4):i0 + 5, max(0, j - 2):j + 3])) for j in j0]
    zemin = float(np.percentile(S, 2))
    out = []
    for k in range(len(j0)):
        tol = GRI_TOLERANS * abs(gri[k] - zemin)
        for j in (k - 1, k + 1):                                 # yapıştırılmış komşudan ayır
            if 0 <= j < len(j0):
                a, b = sorted((j0[k], j0[j]))
                ara = S[max(0, i0 - 2):i0 + 3, a:b + 1].mean(axis=0).min()
                if ara < zemin + 0.7 * (min(gri[k], gri[j]) - zemin):
                    continue                                     # arada hava var
                fark = abs(gri[k] - gri[j])
                if fark > 0.04 * abs(gri[k] - zemin):
                    tol = min(tol, 0.45 * fark)
        out.append(_tek_mercek(S, r, z, j0[k], gri[k], tol, zemin, k + 1))
    return out


def mercekleri_olc(V, oran, tiklar, eksen="z"):
    """tiklar: her mercek için eksene yakın bir (x, y, z) noktası (piksel).
    Optik eksen tıklamalardan başlatılır, mercek kenarlarından yinelemeyle düzeltilir."""
    T, tek = np.asarray(tiklar, float).reshape(-1, 3), V.shape[0] == 1
    p = T.mean(axis=0)
    if len(T) > 1 and np.ptp(T, axis=0).max() > 5:
        d = np.linalg.svd(T - p)[2][0]
    else:
        d = np.eye(3)["xyz".index(eksen)]
    if d[np.argmax(np.abs(d))] < 0:
        d = -d
    T = T[np.argsort((T - p) @ d)]
    acilar = [0.0] if tek else np.arange(KESIT_SAYISI) * np.pi / KESIT_SAYISI
    ztik = (T - p) @ d
    for tur in range(8):
        kesitler = [kesit_al(V, oran, p, d, a) for a in acilar]
        olcum = [_kesit_olc(*k, ztik) for k in kesitler]
        A, b = [], []
        for a, o in zip(acilar, olcum):
            for m in o:
                if m["cap_ok"]:
                    zk = (m["y"][0]["p"][0] + m["y"][1]["p"][0]) / 2
                    A.append(np.r_[np.cos(a) * np.array([1, zk]), np.sin(a) * np.array([1, zk])])
                    b.append(sum(m["uc"]) / 2)
        sut = [0, 1] if tek else [0, 1, 2, 3]
        zk = np.array([q[1] if tek else np.hypot(q[1], q[3]) * np.sign(q[1] + q[3]) for q in A])
        if len(T) < 2 or not len(zk) or np.ptp(zk) < 5:
            sut = sut[::2]                                       # eğim güvenilmez, yalnız kaydır
        x = np.zeros(4)
        if len(A) >= len(sut) and np.linalg.matrix_rank(np.array(A)[:, sut]) == len(sut):
            x[sut] = np.linalg.lstsq(np.array(A)[:, sut], np.array(b), rcond=None)[0]
        uzunluk = max(1.0, np.ptp(ztik) + 50)
        if tur == 7 or np.hypot(x[0], x[2]) < 0.05 and np.hypot(x[1], x[3]) * uzunluk < 0.1:
            break
        u, v = _dikler(d, tek)
        p = p + x[0] * u + x[2] * v
        d = d + x[1] * u + x[3] * v
        d /= np.linalg.norm(d)
        ztik = np.array([np.mean([(o[k]["y"][0]["p"][0] + o[k]["y"][1]["p"][0]) / 2 for o in olcum])
                         for k in range(len(T))])
    M = []
    for k in range(len(T)):
        o = [q[k] for q in olcum]
        P = np.array([[y["p"] for y in m["y"]] for m in o])       # kesit, yüzey, (z0 t c)
        asf = np.array([[y["asf"] for y in m["y"]] for m in o])
        D = np.array([m["D"] for m in o if m["cap_ok"]] or [m["D"] for m in o])
        cap_ok = np.mean([m["cap_ok"] for m in o]) >= 0.5
        if len(o) > 1:
            cs, cts = P[:, :, 2].std(axis=0, ddof=1), (P[:, 1, 0] - P[:, 0, 0]).std(ddof=1)
            Ds = max(D.std(ddof=1) if len(D) > 1 else 0, 0.2)
            asf_s = asf.std(axis=0, ddof=1)
        else:
            y = o[0]["y"]
            cs, cts, Ds = np.array([q["cs"] for q in y]), np.hypot(y[0]["zs"], y[1]["zs"]), 0.5
            asf_s = np.array([q["asf_s"] for q in y])
        M.append(dict(c=P[:, :, 2].mean(axis=0), z=P[:, :, 0].mean(axis=0), cs=cs, cts=cts,
                      D=float(np.median(D)), Ds=float(Ds), cap_ok=bool(cap_ok),
                      gri=float(np.median([m["gri"] for m in o])),
                      asf=np.abs(asf.mean(axis=0)) > np.maximum(0.3, 4 * asf_s)))
    return M, dict(p=p, d=d, kesit=kesitler[0], olcum=olcum[0])


def _yaricap(c, cs, olcek):
    if abs(c) < 2 * cs:
        return np.inf, np.nan                                     # düzlemden ayırt edilemiyor
    return olcek / c, olcek * cs / c**2


def mercek_tablosu(M, olcek):
    """Mercek listesi ve Lens Data Editor sırasıyla yüzey listesi (R > 0: merkez sağda)."""
    L, Y, atla = [], [], False
    for k, m in enumerate(M):
        R1, h1 = _yaricap(m["c"][0], m["cs"][0], olcek)
        R2, h2 = _yaricap(m["c"][1], m["cs"][1], olcek)
        notu = [f"S{i + 1} asferik olabilir" for i in (0, 1) if m["asf"][i]]
        if not m["cap_ok"]:
            notu.append("Çap belirsiz (komşu parçadan ayrılamadı)")
        L.append(dict(No=k + 1, R1=R1, R1_hata=h1, R2=R2, R2_hata=h2,
                      CT=(m["z"][1] - m["z"][0]) * olcek, CT_hata=m["cts"] * olcek,
                      D=m["D"] * olcek, D_hata=m["Ds"] * olcek,
                      z_on=(m["z"][0] - M[0]["z"][0]) * olcek, Gri=m["gri"], Not="; ".join(notu)))
        l = L[-1]
        if not atla:
            Y.append(dict(R=R1, Kalinlik=l["CT"], YariCap=l["D"] / 2, Ortam=f"CAM {k + 1}"))
        atla, bosluk = False, 0.0
        if k + 1 < len(M):
            s = M[k + 1]
            g = s["z"][0] - m["z"][1]
            h = min(m["D"], s["D"]) / 2
            bosluk = g * olcek
            atla = abs(g) < 1.5 and abs(g + (s["c"][0] - m["c"][1]) * h**2 / 2) < 2
        if atla:                                                  # yapıştırılmış ortak yüzey
            R = _yaricap((m["c"][1] + s["c"][0]) / 2, max(m["cs"][1], s["cs"][0]), olcek)[0]
            Y.append(dict(R=R, Kalinlik=(s["z"][1] - s["z"][0]) * olcek,
                          YariCap=max(m["D"], s["D"]) / 2 * olcek, Ortam=f"CAM {k + 2}"))
        else:
            Y.append(dict(R=R2, Kalinlik=bosluk, YariCap=l["D"] / 2, Ortam="HAVA"))
    return L, Y


def mercek_agi(m, eksen, dilim=120, n=40):
    """Fit edilen mercekten kapalı üçgen ağ (piksel, hacimle aynı koordinatlarda)."""
    import pyvista as pv
    r = np.linspace(0, m["D"] / 2, n)
    pr = np.r_[r, r[::-1]]
    pz = np.r_[kure_z([m["z"][0], 0, m["c"][0]], r), kure_z([m["z"][1], 0, m["c"][1]], r[::-1])]
    fi = np.arange(dilim) * 2 * np.pi / dilim
    u, v = _dikler(eksen["d"], False)
    nokta = [eksen["p"] + pz[0] * eksen["d"]]
    for i in range(1, 2 * n - 1):
        nokta.extend(eksen["p"] + pz[i] * eksen["d"]
                     + pr[i] * (np.cos(fi)[:, None] * u + np.sin(fi)[:, None] * v))
    nokta.append(eksen["p"] + pz[-1] * eksen["d"])
    a = np.arange(dilim)
    b = (a + 1) % dilim
    yuz = [np.c_[np.zeros(dilim, int), 1 + b, 1 + a]]
    for i in range(2 * n - 3):
        s, t = 1 + i * dilim, 1 + (i + 1) * dilim
        yuz += [np.c_[s + a, s + b, t + b], np.c_[s + a, t + b, t + a]]
    s = 1 + (2 * n - 3) * dilim
    yuz.append(np.c_[s + a, s + b, np.full(dilim, s + dilim)])
    yuz = np.vstack(yuz)
    return pv.PolyData(np.array(nokta), np.c_[np.full(len(yuz), 3), yuz].ravel())


# ==================== KATI MODEL (STEP) ====================
def _eylemsizlik_ekseni(p, izgara):
    """Dönel bir parçanın kendi ekseni (ağırlık merkezi ve farklı olan ana eksen)."""
    k = (np.argwhere(p["maske"]) + p["bas"])[:, ::-1] * izgara.spacing + izgara.origin
    m = k.mean(axis=0)
    w, v = np.linalg.eigh(np.cov((k - m).T))
    d = v[:, 0] if w[1] - w[0] > w[2] - w[1] else v[:, 2]
    return m, d * np.sign(d[np.argmax(np.abs(d))])


def _silindirik(V, p, izgara, oran, o, d, aci=72):
    """Parçanın gri değerleri [açı, z, r] ve r, z eksenleri, adım."""
    n = np.asarray(p["ag"].points) - o
    zz = n @ d
    rm = np.linalg.norm(n - zz[:, None] * d, axis=1).max() + 5
    ad = max(1.0, rm / 700, np.ptp(zz) / 900)
    r, z = np.arange(0, rm + ad, ad), np.arange(zz.min() - 4 * ad, zz.max() + 5 * ad, ad)
    u, v = _dikler(d, False)
    A = np.empty((aci, len(z), len(r)), np.float32)
    for i, f in enumerate(np.arange(aci) * 2 * np.pi / aci):
        P = o + z[:, None, None] * d + r[None, :, None] * (np.cos(f) * u + np.sin(f) * v)
        i3 = np.round((P - izgara.origin) / izgara.spacing).astype(int)[..., ::-1] - p["bas"]
        ic = np.all((i3 >= 0) & (i3 < p["bolge"].shape), axis=-1)
        ic[ic] = p["bolge"][tuple(i3[ic].T)]
        A[i] = np.where(ic, ornekle(V, oran, P), p["hava"])
    return A, r, z, ad


def _alan(q):
    return 0.5 * np.sum(q[:-1, 0] * q[1:, 1] - q[1:, 0] * q[:-1, 1])


def _konturlar(O, r, z, ad, esik, hava):
    """Kapalı dış konturlar (saat yönünün tersi) ve iç boşlukların konturları."""
    from contourpy import contour_generator
    O = np.pad(ndi.gaussian_filter(O, 0.5, mode="nearest"), ((1, 1), (1, 1)), constant_values=hava)
    X, Y = np.r_[-ad, r, r[-1] + ad], np.r_[z[0] - ad, z, z[-1] + ad]
    dis, ic = [], []
    for q in contour_generator(X, Y, O).lines(esik):
        if len(q) < 4 or not np.allclose(q[0], q[-1]):
            continue
        # malzeme konturun içinde mi? en içteki hücreye değil kenarın iç tarafına bakılır
        yon = np.sign(_alan(q))
        k = int(np.argmax(np.hypot(*np.diff(q, axis=0).T)))
        t = (q[k + 1] - q[k]) / max(1e-9, np.hypot(*(q[k + 1] - q[k])))
        i = (q[k] + q[k + 1]) / 2 + 0.5 * ad * yon * np.array([-t[1], t[0]])
        g = ndi.map_coordinates(O, [[(i[1] - Y[0]) / ad], [(i[0] - X[0]) / ad]], order=1)[0]
        q = (q[:-1] if yon > 0 else q[-2::-1]).copy()
        q[q[:, 0] < 0.6 * ad, 0] = 0
        (dis if g > esik else ic).append(q)
    return dis, ic


def _profil_sec(q, ad):
    hacim = _donel_hacim(q)
    for aday in (_sadelestir(q, ad), _dp_kapali(q, 0.5 * ad)):   # sadeleştirme bozduysa ham çokgen
        if aday is not None and len(aday) > 2 and _alan(np.vstack([aday, aday[:1]])) > 0 \
                and not _kesisiyor(aday) and abs(_donel_hacim(aday) / hacim - 1) < 0.05:
            return aday
    return None


def _donel_profil(V, oran, p, izgara, o, d):
    """Tek dönel parçanın (r, z) profili ve dönel simetriden sapan hacim oranı."""
    A, r, z, ad = _silindirik(V, p, izgara, oran, o, d)
    esik = (p["hava"] + p["gri"]) / 2
    O = np.median(A, axis=0)                                     # delik/yarık gibi yerel ayrıntılar elenir
    dolu = O > esik
    if not dolu.any():
        return None, 1.0
    sapma = float((((A > esik) != dolu).mean(axis=0) * r).sum() / (dolu * r).sum())
    dis, _ = _konturlar(O, r, z, ad, esik, p["hava"])
    if not dis:
        return None, 1.0
    q = max(dis, key=_donel_hacim)
    # Profil parçanın tamamını temsil etmiyorsa (birkaç ayrı kesit, iç boşluk) dönel sayma
    if abs(_donel_hacim(q) / (2 * np.pi * (dolu * r).sum() * ad * ad) - 1) > 0.05:
        return None, sapma
    return _profil_sec(q, ad), sapma


def _donel_govdeler(V, oran, p, izgara, o, d, M, z0):
    """Dönel olmayan (motor, kart vb. ile bitişik) parçanın optik eksen etrafında
    en az %70 oranında çepeçevre dönen kısımları: mercek yuvaları, tüpler, halkalar."""
    A, r, z, ad = _silindirik(V, p, izgara, oran, o, d)
    esik = (p["hava"] + p["gri"]) / 2
    O = np.percentile(A, 30, axis=0)
    del A
    for m in M:                                                  # bitişik cam mekanik sayılmasın
        ic = r <= m["h"] + ad
        rr = np.minimum(r, m["h"])
        a, b = (m["z"][t] - z0 + kure_z([0, 0, m["c"][t]], rr) for t in (0, 1))
        O[(z[:, None] > a - 1.5 * ad) & (z[:, None] < b + 1.5 * ad) & ic] = p["hava"]
    dis, ic = _konturlar(O, r, z, ad, esik, p["hava"])
    sonuc = []
    for q in sorted(dis, key=_donel_hacim, reverse=True)[:40]:
        if abs(_alan(np.vstack([q, q[:1]]))) < 25 * ad**2 or np.ptp(q, axis=0).min() < 2 * ad:
            continue
        s = _profil_sec(q, ad)
        if s is not None:
            from matplotlib.path import Path as Yol
            bos = sum(_donel_hacim(h) for h in ic if Yol(q).contains_point(h[0]))
            sonuc.append((s, bos / _donel_hacim(q)))
    return sonuc


def _donel_hacim(q):
    a, b = q, np.roll(q, -1, axis=0)
    return abs(np.pi / 3 * np.sum((b[:, 1] - a[:, 1]) * (a[:, 0]**2 + a[:, 0] * b[:, 0] + b[:, 0]**2)))


def _kesisiyor(q):
    a, b = q, np.roll(q, -1, axis=0)
    c = lambda p1, p2, p3: (p2[0] - p1[0]) * (p3[1] - p1[1]) - (p2[1] - p1[1]) * (p3[0] - p1[0])
    n = len(q)
    return any(c(a[i], b[i], a[j]) * c(a[i], b[i], b[j]) < 0 and c(a[j], b[j], a[i]) * c(a[j], b[j], b[i]) < 0
               for i in range(n) for j in range(i + 2, n) if (j + 1) % n != i)


def _dp(q, tol):
    tut, yigin = {0, len(q) - 1}, [(0, len(q) - 1)]
    while yigin:
        i, j = yigin.pop()
        if j - i < 2:
            continue
        t = q[j] - q[i]
        L = np.hypot(*t)
        f = q[i + 1:j] - q[i]
        h = np.abs(f[:, 0] * t[1] - f[:, 1] * t[0]) / L if L > 1e-9 else np.hypot(*f.T)
        k = int(np.argmax(h))
        if h[k] > tol:
            tut.add(i + 1 + k)
            yigin += [(i, i + 1 + k), (i + 1 + k, j)]
    return sorted(tut)


def _dp_kapali(q, tol, indis=False):
    # Başlangıç bir köşe olsun: ağırlık merkezine en uzak nokta
    q = np.roll(q, -int(np.argmax(np.hypot(*(q - q.mean(axis=0)).T))), axis=0)
    q = np.vstack([q, q[:1]])
    k = _dp(q, tol)
    return (q, k) if indis else q[k[:-1]]


def _sadelestir(q, ad):
    """Profili silindir (dikey), düzlem (yatay) ve koni doğrularına oturtur, köşeleri keskinleştirir."""
    q, k = _dp_kapali(q, 0.7 * ad, True)
    D = []                                                       # nokta, yön, uçlar
    for i, j in zip(k[:-1], k[1:]):
        a, b = q[i], q[j]
        L = np.hypot(*(b - a))
        if L < 3 * ad:
            continue                                             # bulanıklığın yuvarladığı köşe
        n = q[i:j + 1]
        t = (n - a) @ (b - a) / L
        n = n[(t > 1.5 * ad) & (t < L - 1.5 * ad)]
        if len(n) < 2:
            n = q[[i, j]]
        m, y = n.mean(axis=0), (b - a) / L
        if len(n) > 2:
            y = np.linalg.svd(n - m)[2][0]
            y = y * np.sign(y @ (b - a))
        for e in (0, 1):                                         # tam silindir / tam düzlem
            if abs(y[1 - e]) * L / 2 < 0.6 * ad:
                y = np.eye(2)[e] * np.sign(y[e])
                m = np.array([m[0], np.median(n[:, 1])]) if e == 0 else np.array([np.median(n[:, 0]), m[1]])
                if e == 1 and m[0] < ad:
                    m[0] = 0.0
        if D and abs(D[-1][1] @ y) > 0.9998 and y @ D[-1][1] > 0 and \
                abs((m - D[-1][0]) @ np.array([-y[1], y[0]])) < 0.7 * ad:
            D[-1][3] = b                                         # aynı doğrunun devamı
            continue
        D.append([m, y, a, b])
    if len(D) < 3:
        return None
    N = []
    for (m1, y1, _, b), (m2, y2, a, _) in zip(D, D[1:] + D[:1]):
        c = y1[0] * y2[1] - y1[1] * y2[0]
        if abs(c) > 0.05:
            t = ((m2 - m1)[0] * y2[1] - (m2 - m1)[1] * y2[0]) / c
            x = m1 + t * y1
            if min(np.hypot(*(x - a)), np.hypot(*(x - b))) < 6 * ad:
                N.append(x)
                continue
        N += [m1 + ((b - m1) @ y1) * y1, m2 + ((a - m2) @ y2) * y2]
    N = np.array(N)
    N[N[:, 0] < 0.05 * ad, 0] = 0
    return N[np.hypot(*(N - np.roll(N, 1, axis=0)).T) > 1e-6]


class Step:
    """Dönel katıları gerçek düzlem/silindir/koni/küre yüzeyleriyle STEP (AP214) olarak yazar."""

    def __init__(self):
        self.s, self.kati = [], []

    def e(self, metin):
        self.s.append(metin)
        return f"#{len(self.s)}"

    @staticmethod
    def _v(v):
        return "(" + ",".join(f"{0.0 if abs(x) < 1e-12 else x:.9E}" for x in v) + ")"

    def nokta(self, p):
        return self.e(f"CARTESIAN_POINT('',{self._v(p)})")

    def yon(self, d):
        return self.e(f"DIRECTION('',{self._v(np.asarray(d) / np.linalg.norm(d))})")

    def konum(self, p, z, x):
        return self.e(f"AXIS2_PLACEMENT_3D('',{self.nokta(p)},{self.yon(z)},{self.yon(x)})")

    def donel(self, ad, profil, yay=None, o=(0, 0, 0), d=(0, 0, 1), renk=(0.6, 0.6, 0.65)):
        """profil: (r, z) köşeleri (saat yönünün tersi). yay: {kenar no: küre merkezinin z'si}."""
        yay, o, d = yay or {}, np.asarray(o, float), np.asarray(d, float)
        x = np.cross([0, 1, 0], d) if abs(d[1]) < 0.9 else np.cross(d, [1, 0, 0])
        x = x / np.linalg.norm(x)
        q, n = [(float(a), float(b)) for a, b in profil], len(profil)
        P = lambda i, t: o + q[i % n][1] * d + t * q[i % n][0] * x
        kose, cem, mer = {}, {}, {}

        def V(i, t):
            i %= n
            a = (i, 0 if q[i][0] == 0 else t)
            if a not in kose:
                kose[a] = self.e(f"VERTEX_POINT('',{self.nokta(P(i, t))})")
            return kose[a]

        def cember(i):                                           # iki yarım çember: 0-180, 180-360
            i %= n
            if i not in cem:
                c = self.e(f"CIRCLE('',{self.konum(o + q[i][1] * d, d, x)},{q[i][0]:.9E})")
                cem[i] = [self.e(f"EDGE_CURVE('',{V(i, a)},{V(i, -a)},{c},.T.)") for a in (1, -1)]
            return cem[i]

        def meridyen(i, t):
            if (i, t) not in mer:
                a, b = P(i, t), P(i + 1, t)
                if i in yay:
                    m = o + yay[i] * d
                    c = self.e(f"CIRCLE('',{self.konum(m, np.cross(a - m, b - m), a - m)},"
                               f"{np.linalg.norm(a - m):.9E})")
                else:
                    L = self.e(f"VECTOR('',{self.yon(b - a)},1.)")
                    c = self.e(f"LINE('',{self.nokta(a)},{L})")
                mer[i, t] = self.e(f"EDGE_CURVE('',{V(i, t)},{V(i + 1, t)},{c},.T.)")
            return mer[i, t]

        def dongu(kenarlar):
            k = [self.e(f"ORIENTED_EDGE('',*,*,{a},.{'T' if y else 'F'}.)") for a, y in kenarlar]
            return self.e(f"EDGE_LOOP('',({','.join(k)}))")

        yuz = []
        for i in range(n):
            (r1, z1), (r2, z2) = q[i], q[(i + 1) % n]
            if r1 == 0 and r2 == 0:
                continue                                         # eksenin kendisi
            if i not in yay and abs(z2 - z1) < 1e-9:             # düzlem halka / disk
                ust = r2 < r1
                sinir = []
                for j, r in ((i, r1), (i + 1, r2)):
                    if r > 0:
                        a, b = cember(j)
                        ileri = ust == (r == max(r1, r2))
                        L = dongu([(a, True), (b, True)] if ileri else [(b, False), (a, False)])
                        sinir.append(self.e(f"FACE_{'OUTER_' if r == max(r1, r2) else ''}BOUND('',{L},.T.)"))
                s = self.e(f"PLANE('',{self.konum(o + z1 * d, d if ust else -d, x)})")
                yuz.append(self.e(f"ADVANCED_FACE('',({','.join(sinir)}),{s},.T.)"))
                continue
            if i in yay:
                R = np.hypot(max(r1, r2), (z1 if r1 > r2 else z2) - yay[i])
                s = self.e(f"SPHERICAL_SURFACE('',{self.konum(o + yay[i] * d, d, x)},{R:.9E})")
                rm, zm = (r1 + r2) / 2, (z1 + z2) / 2            # dış normal merkezden dışarı mı?
                ayni = (z2 - z1) * rm - (r2 - r1) * (zm - yay[i]) > 0
            elif abs(r2 - r1) < 1e-9:
                s = self.e(f"CYLINDRICAL_SURFACE('',{self.konum(o + z1 * d, d, x)},{r1:.9E})")
                ayni = z2 > z1
            else:
                yn = np.sign((r2 - r1) * (z2 - z1))
                s = self.e(f"CONICAL_SURFACE('',{self.konum(o + z1 * d, yn * d, x)},{r1:.9E},"
                           f"{np.arctan(abs((r2 - r1) / (z2 - z1))):.12E})")
                ayni = z2 > z1
            for h, (t1, t2) in enumerate(((1, -1), (-1, 1))):
                k = [(cember(i)[h], True)] if r1 > 0 else []
                k.append((meridyen(i, t2), True))
                if r2 > 0:
                    k.append((cember(i + 1)[h], False))
                k.append((meridyen(i, t1), False))
                b = self.e(f"FACE_OUTER_BOUND('',{dongu(k)},.T.)")
                yuz.append(self.e(f"ADVANCED_FACE('',({b}),{s},.{'T' if ayni else 'F'}.)"))
        kb = self.e(f"CLOSED_SHELL('',({','.join(yuz)}))")
        k = self.e(f"MANIFOLD_SOLID_BREP('{ad}',{kb})")
        self._renk(k, renk)

    def agdan(self, ad, kabuklar, renk):
        """Üçgen ağdan düz yüzlü katı. kabuklar: [(nokta, üçgen)], ilki dış yüzey, diğerleri iç boşluk."""
        ks = []
        for P, F in kabuklar:
            pt = [self.nokta(p) for p in P]
            vt = [self.e(f"VERTEX_POINT('',{p})") for p in pt]
            kenar, yuz = {}, []

            def ke(a, b):
                i, j = min(a, b), max(a, b)
                if (i, j) not in kenar:
                    L = self.e(f"VECTOR('',{self.yon(P[j] - P[i])},1.)")
                    c = self.e(f"LINE('',{pt[i]},{L})")
                    kenar[i, j] = self.e(f"EDGE_CURVE('',{vt[i]},{vt[j]},{c},.T.)")
                return self.e(f"ORIENTED_EDGE('',*,*,{kenar[i, j]},.{'T' if a == i else 'F'}.)")
            for a, b, c in F:
                n = np.cross(P[b] - P[a], P[c] - P[a])
                L = self.e(f"EDGE_LOOP('',({ke(a, b)},{ke(b, c)},{ke(c, a)}))")
                L = self.e(f"FACE_OUTER_BOUND('',{L},.T.)")
                pl = self.e(f"PLANE('',{self.e(f"AXIS2_PLACEMENT_3D('',{pt[a]},{self.yon(n)},{self.yon(P[b] - P[a])})")})")
                yuz.append(self.e(f"ADVANCED_FACE('',({L}),{pl},.T.)"))
            ks.append(self.e(f"CLOSED_SHELL('',({','.join(yuz)}))"))
        if len(ks) == 1:
            k = self.e(f"MANIFOLD_SOLID_BREP('{ad}',{ks[0]})")
        else:
            ic = ",".join(self.e(f"ORIENTED_CLOSED_SHELL('',*,{q},.T.)") for q in ks[1:])
            k = self.e(f"BREP_WITH_VOIDS('{ad}',{ks[0]},({ic}))")
        self._renk(k, renk)

    def _renk(self, k, renk):
        c = self.e(f"COLOUR_RGB('',{renk[0]:.4f},{renk[1]:.4f},{renk[2]:.4f})")
        f = self.e(f"FILL_AREA_STYLE('',({self.e(f"FILL_AREA_STYLE_COLOUR('',{c})")}))")
        f = self.e(f"SURFACE_STYLE_FILL_AREA({f})")
        f = self.e(f"SURFACE_STYLE_USAGE(.BOTH.,{self.e(f"SURFACE_SIDE_STYLE('',({f}))")})")
        self.kati.append((k, self.e(f"STYLED_ITEM('',({self.e(f'PRESENTATION_STYLE_ASSIGNMENT(({f}))')}),{k})")))

    def yaz(self, dosya, ad="OBJEKTIF"):
        from datetime import datetime
        e = self.e
        mm = e("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))")
        rad = e("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))")
        sr = e("(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())")
        b = e(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-5),{mm},'distance_accuracy_value','')")
        bag = e(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT(({b}))"
                f"GLOBAL_UNIT_ASSIGNED_CONTEXT(({mm},{rad},{sr}))REPRESENTATION_CONTEXT('',''))")
        ac = e("APPLICATION_CONTEXT('automotive design')")
        e(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,{ac})")
        pc = e(f"PRODUCT_CONTEXT('',{ac},'mechanical')")
        pr = e(f"PRODUCT('{ad}','{ad}','',({pc}))")
        e(f"PRODUCT_RELATED_PRODUCT_CATEGORY('part',$,({pr}))")
        pf = e(f"PRODUCT_DEFINITION_FORMATION('','',{pr})")
        pd = e(f"PRODUCT_DEFINITION('design','',{pf},{e(f"PRODUCT_DEFINITION_CONTEXT('part definition',{ac},'design')")})")
        ps = e(f"PRODUCT_DEFINITION_SHAPE('','',{pd})")
        k0 = self.konum((0, 0, 0), (0, 0, 1), (1, 0, 0))
        rep = e(f"ADVANCED_BREP_SHAPE_REPRESENTATION('{ad}',({','.join([k0] + [k for k, _ in self.kati])}),{bag})")
        e(f"SHAPE_DEFINITION_REPRESENTATION({ps},{rep})")
        e("MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',"
          f"({','.join(c for _, c in self.kati)}),{bag})")
        with open(dosya, "w", encoding="ascii") as f:
            f.write("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('CT lens modeli'),'2;1');\n"
                    f"FILE_NAME('{ad}.step','{datetime.now():%Y-%m-%dT%H:%M:%S}',(''),(''),'','ct_lens_modeli','');\n"
                    "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\nENDSEC;\nDATA;\n")
            f.writelines(f"#{i}={m};\n" for i, m in enumerate(self.s, 1))
            f.write("ENDSEC;\nEND-ISO-10303-21;\n")


def _rgb(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))


def _ag_katilari(p, don, o, s, hedef):
    """Ağı sadeleştirip kapalı kabuklara ayırır. Sadeleştirme ağı bozarsa sıradaki yöntem denenir."""
    ham, en = p["ag"], []
    for kat, yontem in ((1, "quad"), (1, "pro"), (2, "quad"), (2, "pro"), (4, "quad")):
        oran = 1 - kat * hedef / ham.n_cells
        if oran <= 0:
            ag = ham
        elif yontem == "quad":
            ag = ham.decimate(oran)
        else:
            ag = ham.decimate_pro(oran, preserve_topology=True, feature_angle=20)
        K, hacim = _kabuklar(ag, don, o, s)
        if K and abs(hacim / (p["hacim"] * s**3) - 1) < 0.05:
            return K
        if K and not en:
            en = K
    return en


def _kabuklar(ag, don, o, s):
    """[(dış kabuk, iç boşluklar...), ...] (model koordinatı, mm) ve toplam hacim."""
    ag = ag.triangulate()
    b = ag.connectivity(extraction_mode="all")
    P, F, no = np.asarray(b.points, float), b.faces.reshape(-1, 4)[:, 1:], np.asarray(b.cell_data["RegionId"])
    P = (P - o) @ don.T * s
    dis, ic = [], []
    for i in range(no.max() + 1):
        f = F[no == i]
        kn = np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
        if len(f) < 4 or np.any(np.unique(kn, axis=0, return_counts=True)[1] != 2):
            continue                                             # kapalı değil
        u, t = np.unique(f, return_inverse=True)
        q, t = P[u], t.reshape(-1, 3)
        alan = np.linalg.norm(np.cross(q[t[:, 1]] - q[t[:, 0]], q[t[:, 2]] - q[t[:, 0]]), axis=1)
        v = np.einsum("ij,ij->", q[t[:, 0]], np.cross(q[t[:, 1]], q[t[:, 2]])) / 6
        if alan.min() <= 0:
            continue
        (dis if v > 0 else ic).append((abs(v), q, t))
    if not dis:
        return [], 0.0
    dis.sort(key=lambda q: -q[0])
    en = dis[0][0]
    K = [[(q, t)] for v, q, t in dis if v > 1e-3 * en]
    # Bir etiketli parçada tek büyük dış kabuk olur; boşluklar ona aittir
    K[0] += [(q, t) for v, q, t in ic if v > 1e-3 * en]
    return K, sum(q[0] for q in dis) - sum(q[0] for q in ic)


def kati_modeller(pr, en_cok_sapma=0.10):
    """Mercekleri ve dönel mekanik parçaları katı tanımına çevirir (mm; z = optik eksen).
    Döndürür: dönel katılar, ağdan üretilecek parçalar, dönüşüm ve parça raporu."""
    s = pr.olcek
    parcalar, izgara, _ = pr.parcalar()
    if pr.M:
        o, d = pr.eksen["p"] + pr.M[0]["z"][0] * pr.eksen["d"], pr.eksen["d"]
    elif parcalar:
        o, d = _eylemsizlik_ekseni(parcalar[0], izgara)
    else:
        return [], [], None, []
    u, v = _dikler(d, pr.V.shape[0] == 1)
    if pr.V.shape[0] == 1:
        v = np.array([0.0, 0.0, 1.0])
    don = np.array([u, v, d])                                    # hacim -> model koordinatı
    K, rapor, agdan = [], [], []
    M = [dict(c=np.array(m["c"], float), z=np.array(m["z"], float), h=m["D"] / 2) for m in pr.M or []]
    for i, m in enumerate(pr.M or []):
        M[i]["c"][np.abs(m["c"]) < 2 * m["cs"]] = 0              # düzlemden ayırt edilemiyor
        if i and abs(M[i]["z"][0] - M[i - 1]["z"][1]) < 1.5 and abs(
                (M[i]["c"][0] - M[i - 1]["c"][1]) * min(M[i]["h"], M[i - 1]["h"])**2 / 2) < 2:
            for a in "cz":                                       # yapıştırılmış: ortak yüzey tek olsun
                M[i][a][0] = M[i - 1][a][1] = (M[i][a][0] + M[i - 1][a][1]) / 2
    z0 = pr.M[0]["z"][0] if pr.M else 0
    for i, m in enumerate(M):
        ad, h = f"MERCEK_{i + 1}", m["h"]
        ze = [m["z"][t] - z0 + kure_z([0, 0, m["c"][t]], np.array([h]))[0] for t in (0, 1)]
        if ze[1] - ze[0] < 0.05:
            rapor.append(dict(Parca=ad, Durum="STEP yok: kenar kalınlığı sıfır/negatif, çapı kontrol edin"))
            continue
        profil = np.array([[0, m["z"][0] - z0], [h, ze[0]], [h, ze[1]], [0, m["z"][1] - z0]])
        yay = {k: (m["z"][t] - z0 + 1 / m["c"][t]) * s for k, t in ((0, 0), (2, 1)) if m["c"][t]}
        for k, t in ((0, 0), (2, 1)):
            if not m["c"][t]:
                profil[k:k + 2, 1] = m["z"][t] - z0
        K.append(dict(ad=ad, profil=profil * s, yay=yay, o=np.zeros(3), d=np.array([0, 0, 1.0]),
                      renk=_rgb(RENKLER[i % len(RENKLER)])))
        rapor.append(dict(Parca=ad, Durum="STEP"))
    for p in parcalar:
        if _mercek_mi(p, pr, izgara):
            continue
        ad = f"PARCA_{p['no']:02d}_{p['tur']}"
        q, sapma = _donel_profil(pr.V, pr.oran, p, izgara, o, d)
        po, pd = o, d
        if q is None or sapma > 0.03:                            # kendi ekseni daha mı uygun (vida, pim)?
            o2, d2 = _eylemsizlik_ekseni(p, izgara)
            q2, s2 = _donel_profil(pr.V, pr.oran, p, izgara, o2, d2)
            if q2 is not None and (q is None or s2 < 0.7 * sapma):
                q, sapma, po, pd = q2, s2, o2, d2
        if q is None or sapma > en_cok_sapma:
            agdan.append(p)
            G = _donel_govdeler(pr.V, pr.oran, p, izgara, o, d, M, z0) if pr.M else []
            for i, (g, bos) in enumerate(G, 1):
                K.append(dict(ad=f"GOVDE_{p['no']:02d}_{i}", profil=g * s, yay={}, o=np.zeros(3),
                              d=np.array([0, 0, 1.0]), renk=(0.62, 0.64, 0.68)))
                if bos > 0.02:
                    rapor.append(dict(Parca=f"GOVDE_{p['no']:02d}_{i}",
                                      Durum=f"dönel; UYARI: %{100 * bos:.0f} oranında iç boşluk dolu gösterildi"))
            rapor.append(dict(Parca=ad, Durum="dönel değil: ağdan katı" + (
                f" + optik eksen etrafında {len(G)} dönel gövde (GOVDE_{p['no']:02d}_*)" if G else "")))
            continue
        K.append(dict(ad=ad, profil=q * s, yay={}, o=don @ (po - o) * s, d=don @ pd,
                      renk=(0.62, 0.64, 0.68) if p["tur"] == "metal" else (0.8, 0.75, 0.6)))
        rapor.append(dict(Parca=ad, Durum=f"STEP (dönel; modele girmeyen ayrıntı %{100 * sapma:.1f})"))
    return K, agdan, (don, o), rapor


# ==================== PROJE: ölçek, ölçüler, kayıt ====================
class Proje:
    def __init__(self, V, vox=None, cikti=".", esikler=None):
        self.V, self.cikti, self.esikler = V, Path(cikti), esikler
        v = np.array(vox if vox is not None else [1, 1, 1], float)
        self.oran = v / v[0]                    # tüm iç hesaplar x-piksel biriminde
        self.olcek = float(v[0]) if vox is not None else None
        self.olcek_kaynak = "voksel boyu" if vox is not None else None
        self.bilinen_mm = None
        self.olcumler, self.M, self.eksen, self._parca = [], None, None, None

    @property
    def birim(self):
        return "mm" if self.olcek else "piksel"

    def yaz(self, px):
        return f"{px * self.olcek:.3f} mm" if self.olcek else f"{px:.1f} piksel"

    def olcek_ayarla(self, mm, px, kaynak):
        yeni = abs(mm) / px
        s = f"Ölçek: {yeni:.6f} mm/piksel ({kaynak})"
        if self.olcek:
            s += f"; önceki ölçeğe ({self.olcek_kaynak}) göre fark %{100 * (yeni / self.olcek - 1):+.2f}"
        self.olcek, self.olcek_kaynak = yeni, kaynak
        print(s)
        return s

    def olc(self, p1, p2, oturt=True):
        ok = (True, True)
        if oturt:
            p1, p2, ok = kenara_oturt(self.V, self.oran, p1, p2)
        o = dict(p1=np.asarray(p1, float), p2=np.asarray(p2, float), ok=ok)
        o["px"] = float(np.linalg.norm(o["p2"] - o["p1"]))
        self.olcumler.append(o)
        print(f"Ölçü {len(self.olcumler)}: {self.yaz(o['px'])}"
              + ("" if all(ok) else "  (uyarı: kenar bulunamadı, tıklanan nokta kullanıldı)"))
        return o

    def referans(self, o):
        if not self.bilinen_mm:
            raise OlcumHatasi("Önce 'Bilinen boy' kutusuna mm değerini yazın.")
        if o["px"] < 3:
            raise OlcumHatasi("Referans noktaları birbirine çok yakın.")
        return self.olcek_ayarla(self.bilinen_mm, o["px"], f"iki nokta = {self.bilinen_mm:g} mm")

    def mercek_referansi(self, metin):
        e = re.fullmatch(r"\s*(\d+)\s*:\s*(D|CT|R1|R2)\s*=\s*([-+\d.,]+)\s*", metin, re.I)
        if not e:
            raise OlcumHatasi("Biçim: 1:D=20  veya  1:CT=5  veya  2:R1=22")
        k, ad, mm = int(e[1]) - 1, e[2].upper(), float(e[3].replace(",", "."))
        if self.M is None or not 0 <= k < len(self.M):
            raise OlcumHatasi("Önce mercekleri hesaplayın / mercek numarasını kontrol edin.")
        m = self.M[k]
        if ad == "D" and not m["cap_ok"]:
            print("UYARI: bu merceğin çapı komşu parçadan net ayrılamadı; CT veya R daha güvenli.")
        px = {"D": m["D"], "CT": m["z"][1] - m["z"][0],
              "R1": 1 / abs(m["c"][0]), "R2": 1 / abs(m["c"][1])}[ad]
        return self.olcek_ayarla(mm, px, f"mercek {k + 1} {ad} = {mm:g} mm")

    def mercekler(self, tiklar, eksen="z"):
        self.M, self.eksen = mercekleri_olc(self.V, self.oran, tiklar, eksen)
        return self.M

    def parcalar(self):
        if self._parca is None:
            if self.V.shape[0] < 3:
                self._parca = ([], None, None)
            else:
                print("3D parçalar çıkarılıyor...")
                self._parca = parcalara_ayir(self.V, self.oran, self.esikler)
                print("Kullanılan gri eşikleri: " + ", ".join(f"{t:.0f}" for t in self._parca[2]))
        return self._parca

    def rapor(self):
        if self.M is None:
            return
        L, Y = mercek_tablosu(self.M, self.olcek or 1.0)
        yz = lambda v, h: "düz" if np.isinf(v) else f"{v:.3f}±{h:.3f}"
        print(f"\nMERCEKLER ({self.birim})  [± ölçek hatasını içermez]")
        print(f"{'No':>2} {'R1':>17} {'R2':>17} {'Kalınlık':>15} {'Çap':>15}")
        for l in L:
            print(f"{l['No']:>2} {yz(l['R1'], l['R1_hata']):>17} {yz(l['R2'], l['R2_hata']):>17} "
                  f"{yz(l['CT'], l['CT_hata']):>15} {yz(l['D'], l['D_hata']):>15}  {l['Not']}")
        print(f"\nYÜZEY LİSTESİ (LDE sırası, {self.birim})")
        for i, y in enumerate(Y, 1):
            print(f"{i:>2} R={y['R']:>10.3f}  t={y['Kalinlik']:>8.3f}  sd={y['YariCap']:>8.3f}  {y['Ortam']}")

    def kaydet(self):
        """CSV ve STL dosyaları. Ölçek yoksa birim piksel olur ve dosya adında belirtilir."""
        k = self.cikti / "CT 3D ANALİZİ"
        k.mkdir(parents=True, exist_ok=True)
        s, b = self.olcek or 1.0, self.birim

        def yaz(ad, satirlar):
            if satirlar:
                with open(k / f"{ad}_{b}.csv", "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.DictWriter(f, satirlar[0].keys())
                    w.writeheader()
                    w.writerows({a: (round(float(v), 4) if isinstance(v, (float, np.floating)) else v)
                                 for a, v in r.items()} for r in satirlar)
        yaz("Olcumler", [dict(No=i, Uzunluk=o["px"] * s, Kenara_oturdu=all(o["ok"]))
                         for i, o in enumerate(self.olcumler, 1)])
        for i, m in enumerate(self.M or [], 1):
            ag = mercek_agi(m, self.eksen)
            ag.points = ag.points * s
            ag.save(str(k / f"Mercek_{i:02d}_{b}.stl"))
        if self.M:
            L, Y = mercek_tablosu(self.M, s)
            yaz("Mercekler", L)
            yaz("Yuzeyler", Y)
        parcalar = self.parcalar()[0]
        for p in parcalar:
            ag = p["ag"].copy()
            ag.points = ag.points * s
            ag.save(str(k / f"Parca_{p['no']:02d}_{p['tur']}_{b}.stl"))
        yaz("Parcalar", [dict(No=p["no"], Tur=p["tur"], Boy_x=p["boy"][0] * s, Boy_y=p["boy"][1] * s,
                              Boy_z=p["boy"][2] * s, Hacim=p["hacim"] * s**3, Gri=p["gri"])
                         for p in parcalar])
        self.step_kaydet(k)
        print(f"Kaydedildi: {k}")
        return k

    def step_kaydet(self, k):
        """Hepsi bir arada ve parça parça STEP dosyaları (CAD programları için katı model)."""
        if not self.olcek:
            print("STEP yazılmadı: önce referans ölçüyle ölçeği belirleyin.")
            return None
        K, agdan, donusum, rapor = kati_modeller(self)
        s = self.olcek
        hepsi, tum = Step(), Step()
        for q in K:
            tek = Step()
            for f in (hepsi, tek):
                f.donel(**q)
            if not q["ad"].startswith("GOVDE"):                  # gövdeler zaten ağdan katının içinde
                tum.donel(**q)
            tek.yaz(k / f"{q['ad']}.step", q["ad"])
        toplam = sum(p["ag"].n_cells for p in agdan) or 1
        for p in agdan:
            ad = f"PARCA_{p['no']:02d}_{p['tur']}"
            B = _ag_katilari(p, *donusum, s, max(200, int(EN_COK_UCGEN * p["ag"].n_cells / toplam)))
            for i, kabuk in enumerate(B, 1):
                tum.agdan(ad + (f"_{i}" if len(B) > 1 else ""), kabuk, (0.55, 0.58, 0.62))
            if not B:
                rapor.append(dict(Parca=ad, Durum="UYARI: ağ kapalı değil, STEP'e konamadı (STL dosyası var)"))
        print("\nKATI MODEL (STEP)")
        for r in rapor:
            print(f"  {r['Parca']:<18} {r['Durum']}")
        if not tum.kati:
            return None
        if hepsi.kati:
            hepsi.yaz(k / "OBJEKTIF.step")
        tum.yaz(k / "TUM_CIHAZ.step", "TUM_CIHAZ")
        with open(k / "Profil_olculeri_mm.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["Parca", "Kose", "Cap_mm", "z_mm"])
            for q in K:
                w.writerows([q["ad"], i, round(2 * a, 4), round(b, 4)] for i, (a, b) in enumerate(q["profil"], 1))
        return k / "TUM_CIHAZ.step"


# ==================== 3D PENCERE ====================
def _mercek_mi(p, pr, izgara):
    """Parça yalnızca hesaplanmış mercek(ler)den mi oluşuyor? (yuva ile bitişikse hayır)"""
    hacim = 0.0
    for m in pr.M or []:
        n = (pr.eksen["p"] + m["z"].mean() * pr.eksen["d"] - izgara.origin) / izgara.spacing
        i = np.round(n[::-1]).astype(int) - p["bas"]
        if np.all(i >= 0) and np.all(i < p["maske"].shape) and p["maske"][tuple(i)]:
            hacim += abs(mercek_agi(m, pr.eksen).volume)
    return p["hacim"] < 1.3 * hacim


def pencere_3d(pr, goster=True, kes=True, **ek):
    import pyvista as pv
    import vtk
    parcalar, izgara, esik = pr.parcalar()
    if not parcalar and not pr.M:
        raise OlcumHatasi("Tek görüntüden mekanik 3D yapılamaz; önce mercekleri hesaplayın.")
    pl = pv.Plotter(title="3D model", **ek)
    pl.set_background("white")
    aktorler, sinir = [], []
    for p in parcalar:
        # Hesaplanmış mercekler varsa ham cam yerine ideal mercek modeli gösterilir
        if _mercek_mi(p, pr, izgara):
            continue
        metal = p["tur"] == "metal"
        aktorler.append(pl.add_mesh(p["ag"], smooth_shading=True, specular=0.3, name=f"parca{p['no']}",
                                    color=["#9aa3ad", "#c2b280", "#7f8fa6", "#b0a0a0"][p["no"] % 4] if metal
                                    else RENKLER[p["no"] % len(RENKLER)]))
        sinir.append(p["ag"].bounds)
    for i, m in enumerate(pr.M or []):
        ag = mercek_agi(m, pr.eksen)
        aktorler.append(pl.add_mesh(ag, color=RENKLER[i % len(RENKLER)], specular=0.5, name=f"mercek{i}"))
        sinir.append(ag.bounds)
    b = np.array(sinir)
    b = np.array([[b[:, 2 * i].min(), b[:, 2 * i + 1].max()] for i in range(3)])
    duzlem, durum = vtk.vtkPlane(), dict(kes=False, nokta=[], yon=0)
    merkez = pr.eksen["p"] if pr.eksen else b.mean(axis=1)
    if pr.eksen:
        merkez = merkez + ((b.mean(axis=1) - merkez) @ pr.eksen["d"]) * pr.eksen["d"]
    yonler = [(1, -1), (0, -1), (2, -1)]                         # y, x, z ekseni; kameraya bakan taraf atılır
    yer = [float(merkez[e]) for e, _ in yonler]

    def kesme(deger=None):
        e, isaret = yonler[durum["yon"]]
        if deger is not None:
            yer[durum["yon"]] = float(deger)
        o, n = np.array(merkez, float), np.zeros(3)
        o[e], n[e] = yer[durum["yon"]], isaret
        duzlem.SetOrigin(o)
        duzlem.SetNormal(-n)
        pl.remove_actor("kesim", render=False)
        if izgara is not None:                                   # kesim yüzünde gerçek CT grisi
            y = izgara.slice(normal=n, origin=o).threshold(esik[0], scalars="gri")
            if y.n_points:
                pl.add_mesh(y, scalars="gri", cmap="gray", clim=[0, float(izgara["gri"].max())],
                            lighting=False, show_scalar_bar=False, name="kesim", pickable=True,
                            reset_camera=False, render=False)
        pl.render()

    def cubuk():
        e = yonler[durum["yon"]][0]
        pl.clear_slider_widgets()
        pl.add_slider_widget(kesme, [b[e, 0], b[e, 1]], value=yer[durum["yon"]], title=f"Kesim {'xyz'[e]} (piksel)",
                             pointa=(0.3, 0.07), pointb=(0.7, 0.07), color="black", style="modern")

    def kes_degistir():
        durum["kes"] = not durum["kes"]
        for a in aktorler:
            a.mapper.RemoveAllClippingPlanes()
            if durum["kes"]:
                a.mapper.AddClippingPlane(duzlem)
        if durum["kes"]:
            cubuk()
            kesme()
        else:
            pl.clear_slider_widgets()
            pl.remove_actor("kesim")
        pl.render()

    def yon_degistir():
        if durum["kes"]:
            durum["yon"] = (durum["yon"] + 1) % 3
            cubuk()
            kesme()

    def yazi(s):
        pl.add_text(s, position="upper_left", font_size=10, color="black", name="durum")

    def etiketle():
        for i, o in enumerate(pr.olcumler, 1):
            pl.add_mesh(pv.Line(o["p1"], o["p2"]), color="red", line_width=4, name=f"cizgi{i}",
                        pickable=False, reset_camera=False)
            pl.add_point_labels([(o["p1"] + o["p2"]) / 2], [f"{i}: {pr.yaz(o['px'])}"], name=f"olcu{i}",
                                font_size=16, text_color="red", shape_color="white", show_points=False,
                                always_visible=True, reset_camera=False)

    def sec(nokta, *_):
        if nokta is None:
            return
        durum["nokta"].append(np.array(nokta, float))
        if len(durum["nokta"]) == 2:
            # Kesim yüzünden seçilen noktalar gerçek kenara oturtulur; dış yüzey zaten kenardadır
            kesimde = durum["kes"] and all(
                abs(np.dot(q - np.array(duzlem.GetOrigin()), duzlem.GetNormal())) < 0.5 for q in durum["nokta"])
            pr.olc(*durum["nokta"], oturt=kesimde)
            durum["nokta"] = []
            etiketle()
            yazi(f"Ölçü {len(pr.olcumler)}: {pr.yaz(pr.olcumler[-1]['px'])}   (k: referans yap)")
        else:
            yazi("İkinci noktaya sağ tıklayın")

    def referans_yap():
        try:
            if not pr.olcumler:
                raise OlcumHatasi("Önce iki nokta seçin.")
            s = pr.referans(pr.olcumler[-1])
            etiketle()
        except OlcumHatasi as h:
            s = str(h)
        yazi(s)

    pl.enable_surface_point_picking(callback=sec, left_clicking=False, show_message=False,
                                    show_point=True, color="red", point_size=12)
    pl.add_key_event("k", referans_yap)
    pl.add_key_event("x", kes_degistir)
    pl.add_key_event("y", yon_degistir)
    pl.add_axes()
    etiketle()
    yazi("Sağ tık: nokta seç (2 nokta = ölçü) | k: son ölçü referans | x: kesme aç/kapat | y: kesme yönü | q: kapat")
    if kes:
        kes_degistir()
    odak = b.mean(axis=1)
    pl.camera_position = [odak + np.ptp(b) * np.array([-1.0, -1.6, -1.0]), odak, (0, -1, 0)]
    pl.reset_camera()
    pl._ct = dict(sec=sec, referans=referans_yap, kes=kes_degistir)
    if goster:
        pl.show()
    return pl


# ==================== KESİT PENCERESİ ====================
class Pencere:
    DUZLEM = {"x-z": (0, 2, 1), "y-z": (1, 2, 0), "x-y": (0, 1, 2)}   # dikey, yatay, kaydırılan

    def __init__(self, pr):
        import matplotlib.pyplot as plt
        from matplotlib.widgets import Button, RadioButtons, Slider, TextBox
        self.pr, self.plt = pr, plt
        self.tek = pr.V.shape[0] == 1
        self.duzlem = "x-y" if self.tek else "x-z"
        self.boy = np.array(pr.V.shape[::-1]) * pr.oran
        self.konum = self.boy // 2
        self.kip, self.bekleyen, self.tiklar = None, [], []
        ornek = pr.V.ravel()[::max(1, pr.V.size // 500_000)]
        self.clim = np.percentile(ornek, [0.5, 99.8])
        self.fig = plt.figure("CT kesit ve ölçüm", figsize=(12, 8))
        self.ax = self.fig.add_axes([0.24, 0.14, 0.74, 0.79])
        A = lambda y, h=0.045: self.fig.add_axes([0.02, y, 0.17, h])
        self.w = []
        if not self.tek:
            self.radyo = RadioButtons(A(0.80, 0.13), list(self.DUZLEM), active=0)
            self.radyo.on_clicked(self.duzlem_sec)
            self.kaydir = Slider(self.fig.add_axes([0.30, 0.05, 0.6, 0.03]), "Kesit", 0, 1, valinit=0.5)
            self.kaydir.on_changed(self.kesit_sec)
        self.fig.text(0.02, 0.765, "Bilinen boy (mm), Enter")
        self.kutu = TextBox(A(0.71), "")
        self.kutu.on_submit(self.boy_gir)
        for y, ad, is_ in ((0.65, "Referans", lambda e: self.kip_sec("ref")),
                           (0.59, "Ölç", lambda e: self.kip_sec("olc")),
                           (0.50, "Mercekler", lambda e: self.kip_sec("mercek")),
                           (0.44, "Hesapla", self.hesapla),
                           (0.27, "3D", self.uc_boyut),
                           (0.21, "STEP / STL kaydet", self.kaydet),
                           (0.12, "Son tıklamayı sil", self.geri)):
            dugme = Button(A(y), ad)
            dugme.on_clicked(is_)
            self.w.append(dugme)
        self.fig.text(0.02, 0.405, "Mercek ref (ör. 1:D=20), Enter")
        self.kutu2 = TextBox(A(0.35), "")
        self.kutu2.on_submit(self.mercek_ref)
        self.fig.canvas.mpl_connect("button_press_event", self.tikla)
        self.mesaj = "Bilinen boyu yazın, 'Referans'a basın ve elemanın iki ucuna tıklayın."
        self.ciz()

    def kesit(self):
        d, y, k = self.DUZLEM[self.duzlem]
        i = int(np.clip(round(self.konum[k] / self.pr.oran[k]), 0, self.pr.V.shape[2 - k] - 1))
        S = np.take(self.pr.V, i, axis=2 - k)                     # kalan eksenler: büyük, küçük indis
        return S if (d, y) == (1, 0) or (d, y) == (2, 1) else S.T

    def ciz(self):
        d, y, k = self.DUZLEM[self.duzlem]
        S = self.kesit()
        if self.duzlem == "x-y":                                  # alışılmış görünüm: x yatay
            S, d, y = S.T, 1, 0
        self.d, self.y, self.k = d, y, k
        ax, o = self.ax, self.pr.oran
        ax.clear()
        ax.imshow(S, cmap="gray", vmin=self.clim[0], vmax=self.clim[1], aspect="equal",
                  extent=[-0.5 * o[y], (S.shape[1] - 0.5) * o[y], (S.shape[0] - 0.5) * o[d], -0.5 * o[d]])
        for i, m in enumerate(self.pr.olcumler, 1):
            if self.tek or max(abs(m["p1"][k] - self.konum[k]), abs(m["p2"][k] - self.konum[k])) < 3:
                ax.plot([m["p1"][y], m["p2"][y]], [m["p1"][d], m["p2"][d]], "r-+", ms=12)
                ax.annotate(f"{i}: {self.pr.yaz(m['px'])}", ((m["p1"][y] + m["p2"][y]) / 2,
                            (m["p1"][d] + m["p2"][d]) / 2), color="yellow", fontsize=11)
        for p in self.bekleyen:
            ax.plot(p[y], p[d], "y+", ms=14)
        for i, t in enumerate(self.tiklar, 1):
            ax.plot(t[y], t[d], "co", ms=5)
            ax.annotate(str(i), (t[y], t[d]), color="cyan", fontsize=13, xytext=(4, 4),
                        textcoords="offset points")
        ax.set_xlabel(f"{'xyz'[y]} (piksel)")
        ax.set_ylabel(f"{'xyz'[d]} (piksel)")
        ax.set_title(self.mesaj, fontsize=10)
        self.fig.canvas.draw_idle()

    def soyle(self, s):
        self.mesaj = str(s)
        print(self.mesaj)
        self.ciz()

    def duzlem_sec(self, ad):
        self.duzlem, self.bekleyen = ad, []
        k = self.DUZLEM[ad][2]
        self.kaydir.set_val(self.konum[k] / max(1, self.boy[k] - 1))
        self.ciz()

    def kesit_sec(self, v):
        k = self.DUZLEM[self.duzlem][2]
        self.konum[k] = v * (self.boy[k] - 1)
        self.bekleyen = []
        self.ciz()

    def boy_gir(self, s):
        try:
            v = float(s.replace(",", "."))
            if not v > 0:
                raise ValueError
            self.pr.bilinen_mm = v
        except ValueError:
            if s.strip():
                self.soyle("Bilinen boy pozitif bir sayı olmalı (mm).")

    def kip_sec(self, kip):
        self.kip, self.bekleyen = kip, []
        if kip == "ref" and not self.pr.bilinen_mm:
            self.kip = None
            return self.soyle("Önce bilinen boyu mm olarak yazıp Enter'a basın.")
        self.soyle({"ref": f"Boyu {self.pr.bilinen_mm or 0:g} mm olan elemanın iki ucuna tıklayın.",
                    "olc": "Ölçülecek iki uca tıklayın.",
                    "mercek": "Her merceğin ortasına bir kez tıklayın, sonra 'Hesapla'."}[kip])

    def tikla(self, e):
        tb = getattr(self.fig.canvas, "toolbar", None)
        if e.inaxes is not self.ax or e.button != 1 or not self.kip or (tb and tb.mode):
            return                                                # yakınlaştırma açıkken tıklama sayılmaz
        p = self.konum.astype(float).copy()
        p[self.y], p[self.d] = e.xdata, e.ydata
        if self.tek:
            p[2] = 0
        if self.kip == "mercek":
            self.tiklar.append(p)
            return self.ciz()
        self.bekleyen.append(p)
        if len(self.bekleyen) == 2:
            o = self.pr.olc(*self.bekleyen)
            self.bekleyen = []
            s = f"Ölçü {len(self.pr.olcumler)}: {self.pr.yaz(o['px'])}"
            if self.kip == "ref":
                try:
                    s = self.pr.referans(o)
                except OlcumHatasi as h:
                    s = str(h)
                self.kip = "olc"                                  # sonraki tıklamalar ölçüdür
            if not all(o["ok"]):
                s += "  (uyarı: kenar bulunamadı)"
            self.soyle(s)
        else:
            self.ciz()

    def geri(self, _=None):
        liste = (self.tiklar if self.kip == "mercek" else self.bekleyen or self.pr.olcumler)
        if liste:
            liste.pop()
        self.ciz()

    def hesapla(self, _=None):
        if not self.tiklar:
            return self.soyle("Önce 'Mercekler'e basıp merceklere tıklayın.")
        try:
            self.pr.mercekler(self.tiklar, "x" if self.tek else "z")
        except (OlcumHatasi, np.linalg.LinAlgError) as h:
            return self.soyle(h)
        self.pr.rapor()
        kontrol_ciz(self.pr)
        self.soyle(f"{len(self.pr.M)} mercek hesaplandı (sonuç konsolda). Yeşil çizgiler camla çakışmalı.")
        self.plt.show(block=False)

    def mercek_ref(self, s):
        if s.strip():
            try:
                m = self.pr.mercek_referansi(s)
                self.pr.rapor()
                self.soyle(m)
            except OlcumHatasi as h:
                self.soyle(h)

    def uc_boyut(self, _=None):
        try:
            pencere_3d(self.pr)
            self.ciz()
        except OlcumHatasi as h:
            self.soyle(h)

    def kaydet(self, _=None):
        self.soyle("Kaydedildi: " + str(self.pr.kaydet())
                   + ("" if self.pr.olcek else "  (ölçek yok: birim PİKSEL)"))


def kontrol_ciz(pr):
    import matplotlib.pyplot as plt
    S, r, z = pr.eksen["kesit"]
    s = pr.olcek or 1.0
    fig, ax = plt.subplots(figsize=(10, 7), num="Mercek kontrol", clear=True)
    ax.imshow(S, cmap="gray", extent=[z[0] * s, z[-1] * s, r[-1] * s, r[0] * s])
    for k, o in enumerate(pr.eksen["olcum"], 1):
        rr = np.linspace(*o["uc"], 200)
        for y in o["y"]:
            ax.plot(kure_z(y["p"], rr) * s, rr * s, "-", color="lime", lw=1.3)
        ax.text((o["y"][0]["p"][0] + o["y"][1]["p"][0]) / 2 * s, 0, str(k), color="yellow", fontsize=14,
                ha="center", va="center")
    ax.set_xlabel(f"z ({pr.birim})")
    ax.set_ylabel(f"r ({pr.birim})")
    ax.set_title("Bulunan yüzeyler: çizgiler cam sınırıyla çakışmalı")
    return fig


# ==================== DEMO ====================
def demo_objektif():
    """Eğik duran sentetik objektif: 4 mercek (2-3 yapıştırılmış), metal yuva, flanş, ara halka."""
    px = 0.15
    G = [dict(R1=30, R2=-45, CT=5, D=20, gri=1000, z=4), dict(R1=22, R2=-18, CT=6, D=16, gri=1050, z=11),
         dict(R1=-18, R2=60, CT=2, D=16, gri=1450, z=17), dict(R1=-14, R2=-20, CT=2.5, D=14, gri=1150, z=24)]
    p, d = np.array([99.4, 97.2, 0]), np.array([0.03, -0.02, 1])
    d = d / np.linalg.norm(d)
    Z, Y, X = np.mgrid[0:210, 0:196, 0:200].astype(np.float32)
    X, Y = X - p[0], Y - p[1]
    s = X * d[0] + Y * d[1] + Z * d[2]
    rho = np.sqrt(np.maximum(X**2 + Y**2 + Z**2 - s**2, 0)) * px
    s = s * px
    dolu = lambda q: np.clip(q / px + 0.5, 0, 1)

    def yuzey(z0, R):
        q = np.sign(R) * (abs(R) - np.sqrt((s - z0 - R)**2 + rho**2))
        return np.where(np.abs(s - z0) > abs(R), s - z0, q)
    V = np.zeros(s.shape, np.float32)
    for g in G:
        V += g["gri"] * dolu(yuzey(g["z"], g["R1"])) * dolu(-yuzey(g["z"] + g["CT"], g["R2"])) \
            * dolu(g["D"] / 2 - rho)
    boru = lambda r1, r2, z1, z2: dolu(rho - r1) * dolu(r2 - rho) * dolu(s - z1) * dolu(z2 - s)
    V += 3000 * np.maximum(boru(10.6, 12, 2, 29), boru(11.5, 14, 13, 16))      # yuva + flanş (Ø28)
    V += 3000 * boru(7.5, 9.6, 20.5, 22.5)                                     # ayrı ara halka
    V = ndi.gaussian_filter(V, 0.7)
    V += 100 + np.random.default_rng(1).normal(0, 40, V.shape)
    return np.clip(V, 0, 65535).astype(np.uint16), G, p, d, px


def yol_sor():
    import tkinter as tk
    from tkinter import filedialog, messagebox
    kok = tk.Tk()
    kok.withdraw()
    if messagebox.askyesno("CT verisi", "Veri bir KLASÖR mü (kesitler)?\n"
                           "(Hayır: dosya seçilir; top/right/front videolarını birlikte seçin)"):
        yol = [filedialog.askdirectory(title="Kesit klasörü")]
    else:
        yol = list(filedialog.askopenfilenames(title="CT dosyası veya videolar"))
    kok.destroy()
    return [y for y in yol if y]


def pencereyi_calistir(pr):
    """Kesit penceresini açar ve kullanıcı kapatana kadar bekler; açılamazsa nedenini yazar."""
    import time
    import matplotlib
    import matplotlib.pyplot as plt
    etkilesimsiz = {"agg", "pdf", "ps", "svg", "cairo", "template"}
    if plt.get_backend().lower() in etkilesimsiz:
        hata = []
        for ad in ("TkAgg", "QtAgg"):
            try:
                plt.switch_backend(ad)
                break
            except Exception as h:
                hata.append(f"  {ad}: {h}")
        else:
            raise SystemExit("PENCERE AÇILAMIYOR: Python'da pencere desteği (Tk/Qt) bulunamadı.\n" + "\n".join(hata)
                             + "\nÇözüm:  python -m pip install PySide6   sonra yeniden çalıştırın.")
    print("Pencere açılıyor... (görünmezse görev çubuğuna bakın; program pencere kapanınca biter)", flush=True)
    w = Pencere(pr)                                              # referans tutulmalı, yoksa düğmeler ölür
    durum = dict(kapandi=False, cizildi=False)
    w.fig.canvas.mpl_connect("close_event", lambda e: durum.update(kapandi=True))
    w.fig.canvas.mpl_connect("draw_event", lambda e: durum.update(cizildi=True))
    t = time.time()
    plt.show(block=True)
    while not durum["kapandi"] and plt.fignum_exists(w.fig.number):   # show() erken döndüyse beklemeyi sürdür
        plt.pause(0.1)
    if not durum["cizildi"] or time.time() - t < 2:
        print(f"UYARI: pencere {time.time() - t:.1f} sn içinde kapandı. Bilgi: matplotlib {matplotlib.__version__}, "
              f"{plt.get_backend()}, Python {sys.version.split()[0]}")
    else:
        print("Pencere kapatıldı, program bitti.")


def main():
    import faulthandler
    faulthandler.enable()                                        # sessiz çökmelerde neden yazılsın
    a = argparse.ArgumentParser(description="Tomografiden 3D model, ölçüm ve lens tahmini")
    a.add_argument("yol", nargs="*", help="klasör, dosya, 'demo' ya da birkaç video")
    a.add_argument("--voksel", nargs=3, type=float, metavar=("X", "Y", "Z"), help="voksel boyu (mm)")
    a.add_argument("--oran", nargs=3, type=float, metavar=("X", "Y", "Z"),
                   help="voksel boyu bilinmiyor ama oranı biliniyorsa (ör. 1 1 2)")
    a.add_argument("--kucult", type=int, default=1, help="büyük veri için küçültme katsayısı (2, 3...)")
    a.add_argument("--esikler", nargs="+", type=float, help="gri eşikleri: hava|cam ve cam|metal")
    a.add_argument("--ayrinti", type=int, default=AG_BOYUTU, help="3D ağ çözünürlüğü (256 hızlı, 400, 600 ince)")
    a.add_argument("--raw-boyut", nargs=3, type=int, metavar=("NX", "NY", "NZ"))
    a.add_argument("--raw-tip", default="uint16")
    a.add_argument("--ana", type=int, help="hacmin kurulacağı video (1, 2, 3)")
    a.add_argument("--kirp", nargs=4, type=int, metavar=("X", "Y", "GENISLIK", "YUKSEKLIK"),
                   help="ana videoda kullanılacak bölge (--ana ile birlikte)")
    a.add_argument("--cikti", help="çıktı klasörü (varsayılan: verinin yanı)")
    a = a.parse_args()
    globals()["AG_BOYUTU"] = a.ayrinti
    yollar = a.yol or yol_sor()
    if not yollar:
        return
    if len(yollar) == 1 and Path(yollar[0]).is_dir():
        v = sorted(f for f in Path(yollar[0]).iterdir() if f.suffix.lower() in VIDEO)
        yollar = [str(f) for f in v] or yollar
    yol, video = yollar[0], all(Path(y).suffix.lower() in VIDEO for y in yollar)
    if len(yollar) > 1 and not video:
        raise SystemExit("Birden fazla dosya yalnızca video için verilebilir.")
    if a.kirp and not a.ana and len(yollar) > 1:
        raise SystemExit("--kirp için hangi video olduğunu --ana ile belirtin.")
    for y in yollar:
        if video and not Path(y).is_file():
            raise SystemExit(f"Bulunamadı: {y}")
    if yol == "demo":
        V, G, *_ = demo_objektif()
        vox, cikti = None, "."
        print("Demo gerçek ölçüleri (mm): flanş çapı 28, yuva boyu 27")
        for i, g in enumerate(G, 1):
            print(f"  Mercek {i}: R1={g['R1']} R2={g['R2']} CT={g['CT']} D={g['D']}")
    elif video:
        V, oran = videolari_oku(yollar, a.kirp, a.ana, not (a.oran or a.voksel))
        vox, cikti = None, Path(yol).parent
        if oran:
            a.oran = oran
        elif not (a.oran or a.voksel):
            print("UYARI: kare aralığı bulunamadı, piksel boyuna eşit varsayılıyor. Eksen yönündeki ölçüler "
                  "ve R değerleri YANLIŞ olabilir; --oran 1 1 K girin.")
        if a.kucult > 1:
            V = _blok_ortalama(V, (a.kucult,) * 3)
    else:
        V, vox = veri_oku(yol, a.raw_boyut, a.raw_tip, a.kucult)
        cikti = Path(yol) if Path(yol).is_dir() else Path(yol).parent
    if a.voksel:
        vox = [v * a.kucult for v in a.voksel]
    pr = Proje(V, vox, a.cikti or cikti, a.esikler)
    if a.oran:
        pr.oran = np.array(a.oran) / a.oran[0]
        if vox:
            print("Not: --oran, dosyadaki kesit aralığının yerine kullanılıyor.")
    print(f"Hacim: {V.shape[2]} x {V.shape[1]} x {V.shape[0]}  ölçek: "
          + (f"{pr.olcek:.5f} mm/piksel ({pr.olcek_kaynak})" if pr.olcek else "yok (referans seçin)"))
    pencereyi_calistir(pr)


if __name__ == "__main__":
    sys.exit(main())
