"""ORTAK YARDIMCI FONKSIYONLAR (ZOS-API, Python)

Bu klasordeki Python scriptlerinin hepsi bu modulu kullanir (ZOS-API
baglantisi dahil: tum scriptler OpticStudio'ya zc.baglan() ile baglanir). MATLAB
surumlerinde her dosyanin sonunda tekrar eden yardimci fonksiyonlar
(InitConnection / baglan, uigetdir, inputdlg, listdlg, waitbar, A4 PDF rapor
sayfalari, yield hesabi, ...) burada bir kez yazilmistir.

Gereken paketler (requirements.txt):
    pythonnet, numpy, scipy, pandas, openpyxl, matplotlib

ZOS-API baglantisi resmi Zemax Python standalone ornegiyle ayni yontemle
kurulur (pythonnet ile .NET kutuphaneleri yuklenir). Sadece Windows'ta,
OpticStudio kurulu bir makinede calisir. OpticStudio gerektirmeyen scriptler
(FOV_Analysis.py, Error_Analysis.py) her yerde calisir.
"""

import datetime
import os
import sys

import numpy as np

# ZOS-API namespace'i baglan() cagrildiktan sonra dolar: zc.ZOSAPI.Editors...
ZOSAPI = None
_baglanti = None   # .NET baglanti nesnesi canli kalsin diye saklanir
_mod = None        # 'standalone' ya da 'extension'


# =============================================================================
# ZOS-API BAGLANTISI
# =============================================================================
# Bu klasordeki TUM Python scriptleri OpticStudio'ya buradan baglanir.
# .NET kutuphaneleri bir kez yuklenir; ayni Python oturumunda baglan() tekrar
# cagrilirsa yeniden yuklenmez.
def _zosapi_yukle(kurulum_yolu=None):
    global ZOSAPI
    if ZOSAPI is not None:
        return ZOSAPI
    import clr      # pythonnet
    import winreg

    anahtar = winreg.OpenKey(winreg.ConnectRegistry(None, winreg.HKEY_CURRENT_USER),
                             r'Software\Zemax', 0, winreg.KEY_READ)
    zemax_data = winreg.QueryValueEx(anahtar, 'ZemaxRoot')[0]
    winreg.CloseKey(anahtar)
    net_helper = os.path.join(zemax_data, r'ZOS-API\Libraries\ZOSAPI_NetHelper.dll')
    # Ozel NetHelper yolu icin ustteki satir yerine ornegin:
    # net_helper = r'C:\Users\...\Documents\Zemax\ZOS-API\Libraries\ZOSAPI_NetHelper.dll'
    clr.AddReference(net_helper)
    import ZOSAPI_NetHelper  # noqa: E402  (AddReference'tan sonra yuklenebilir)

    if kurulum_yolu:
        basarili = ZOSAPI_NetHelper.ZOSAPI_Initializer.Initialize(kurulum_yolu)
    else:
        basarili = ZOSAPI_NetHelper.ZOSAPI_Initializer.Initialize()
    if not basarili:
        raise RuntimeError('OpticStudio kurulumu bulunamadi (NOT-Found OpticStudio).')
    zemax_dir = str(ZOSAPI_NetHelper.ZOSAPI_Initializer.GetZemaxDirectory())
    print('Found OpticStudio at: ' + zemax_dir)

    clr.AddReference(os.path.join(zemax_dir, 'ZOSAPI.dll'))
    clr.AddReference(os.path.join(zemax_dir, 'ZOSAPI_Interfaces.dll'))
    import ZOSAPI as _ZOSAPI  # noqa: E402
    ZOSAPI = _ZOSAPI
    return ZOSAPI


def baglan(mod='standalone', kurulum_yolu=None, deneme_sayisi=1, zaman_asimi=20):
    """OpticStudio'ya baglanir ve TheApplication nesnesini dondurur.

    mod = 'standalone': OpticStudio'yu arka planda kendisi acar (arayuz yok,
                        genellikle en hizlisi).
    mod = 'extension' : acik OpticStudio'ya baglanir (once OpticStudio'da
                        Programming > Interactive Extension'a basilmali).
    kurulum_yolu      : birden fazla surum kuruluysa ornek
                        r'C:\\Program Files\\Ansys Zemax OpticStudio 2025 R2.04'
    deneme_sayisi     : extension modunda baglanti kurulamazsa kac kez
                        denensin (her denemeden once Enter beklenir).
    zaman_asimi       : baglanti zaman asimi (s).
    """
    global _baglanti, _mod
    _zosapi_yukle(kurulum_yolu)

    # 'Unable to load one or more of the requested types' hatasi genellikle
    # 32/64 bit uyumsuzlugundan kaynaklanir (Python ve OpticStudio ayni olmali).
    app = None
    for deneme in range(1, max(1, deneme_sayisi) + 1):
        _baglanti = ZOSAPI.ZOSAPI_Connection()
        try:
            _baglanti.ConnectionTimeoutSeconds = zaman_asimi
        except Exception:
            pass
        if mod == 'extension':
            app = _baglanti.ConnectAsExtension(0)
            # Extension modunda IsValidLicenseForAPI = False, OpticStudio'nun o an
            # baglanti beklemedigi anlamina gelir (lisans sorunu degil).
            if app is not None and app.IsValidLicenseForAPI:
                break
            if deneme < deneme_sayisi:
                print('\n!! Extension baglantisi kurulamadi (deneme %d/%d).' % (deneme, deneme_sayisi))
                print("   OpticStudio'da Programming > Interactive Extension'a bas ve pencerede")
                print("   'Waiting for connection' yazisini gor.")
                input("   Sonra Enter'a bas...")
        else:
            app = _baglanti.CreateNewApplication()
            break

    if app is None:
        raise RuntimeError('OpticStudio\'ya baglanilamadi (An unknown connection error occurred).')
    if not app.IsValidLicenseForAPI:
        if mod == 'extension':
            raise RuntimeError(
                'Extension baglantisi kurulamadi. OpticStudio\'da Programming > Interactive Extension\'a '
                'basip "Waiting for connection" yazisini gordukten sonra calistir; ya da mod = "standalone" kullan.')
        try:
            durum = ad(app.LicenseStatus)
        except Exception:
            durum = 'okunamadi'
        try:
            app.CloseApplication()
        except Exception:
            pass
        raise RuntimeError(
            'Lisans kontrolu basarisiz (License check failed). OpticStudio lisans durumu: %s\n'
            'Olasi cozumler:\n'
            '  - Acik baska OpticStudio penceresi / MATLAB baglantisi varsa kapat (lisans ayni anda\n'
            '    acilabilecek OpticStudio sayisini sinirliyor olabilir), sonra tekrar dene.\n'
            '  - Ya da OpticStudio\'yu ac, Programming > Interactive Extension\'a bas ve\n'
            '    zc.baglan(\'extension\') ile acik OpticStudio\'ya baglan.' % durum)
    _mod = mod
    return app


def kapat(app):
    """CleanupConnection: standalone OpticStudio'yu kapatir. Extension modunda
    kullanicinin acik OpticStudio'su kapatilmaz, yalnizca baglanti birakilir."""
    if app is None:
        return
    if _mod == 'extension':
        return
    try:
        app.CloseApplication()
    except Exception:
        pass


class ZOSBaglanti:
    """baglan() sonucunu tek nesnede tutar: .ZOSAPI, .uygulama, .sistem, .kapat().
    (Eski zos_baglanti.py'nin yerine; extender_tasarim.py kullanir.)"""

    def __init__(self, mod='extension', kurulum_yolu=None, deneme_sayisi=3, zaman_asimi=60):
        self.mod = mod
        self.uygulama = baglan(mod, kurulum_yolu, deneme_sayisi, zaman_asimi)
        self.ZOSAPI = ZOSAPI
        self.sistem = self.uygulama.PrimarySystem

    def kapat(self):
        kapat(self.uygulama)
        self.uygulama = None


class hizli_mod:
    """Toplu duzenlemelerde OpticStudio'nun her degisiklikten sonra sistemi ve
    pencereleri yeniden hesaplamasini kapatir; blok bitince eski haline dondurur.

        with zc.hizli_mod(TheSystem, TheApplication):
            ... cok sayida hucre yazma ...

    Yalnizca editorlere (LDE/MCE/MFE) cok sayida deger yazarken kullanin.
    Blok icinde analiz/merit function sonucu okumayin: sistem guncel olmayabilir.
    Blok bitince sistem bir kez guncellenir (UpdateStatus).
    """

    def __init__(self, TheSystem, TheApplication=None):
        self.s = TheSystem
        self.app = TheApplication
        self.eski_update = None
        self.eski_ui = None

    def __enter__(self):
        try:
            lum = ZOSAPI.LensUpdateMode
            yok = getattr(lum, 'None_', None) or getattr(lum, 'None')
            self.eski_update = self.s.UpdateMode
            self.s.UpdateMode = yok
        except Exception:
            self.eski_update = None
        if self.app is not None and _mod == 'extension':
            try:
                self.eski_ui = self.app.ShowChangesInUI
                self.app.ShowChangesInUI = False
            except Exception:
                self.eski_ui = None
        return self

    def __exit__(self, *exc):
        if self.eski_update is not None:
            try:
                self.s.UpdateMode = self.eski_update
            except Exception:
                pass
        if self.eski_ui is not None:
            try:
                self.app.ShowChangesInUI = self.eski_ui
            except Exception:
                pass
        try:
            self.s.UpdateStatus()
        except Exception:
            pass
        return False


# =============================================================================
# .NET / ZOS-API KUCUK YARDIMCILAR
# =============================================================================
def ad(x):
    """.NET enum veya nesnenin metni (MATLAB: char(x.ToString()))."""
    if x is None:
        return ''
    try:
        return str(x.ToString())
    except Exception:
        return str(x)


def net_vektor(a):
    """.NET double[] -> numpy (n,)"""
    try:
        return np.fromiter(a, dtype=float)
    except Exception:
        return np.array([a[i] for i in range(a.Length)], dtype=float)


def net_matris(a):
    """.NET double[,] -> numpy (satir, sutun). MATLAB: data.YData.Data.double"""
    try:
        r, c = a.GetLength(0), a.GetLength(1)
    except Exception:
        return net_vektor(a).reshape(-1, 1)
    try:
        return np.fromiter(a, dtype=float, count=r * c).reshape(r, c)
    except Exception:
        return np.array([[a[i, j] for j in range(c)] for i in range(r)], dtype=float)


def seri_xy(ds):
    """Bir analiz veri serisinin x (n,) ve y (n, k) verisi (y sutunlari x ile hizali)."""
    x = net_vektor(ds.XData.Data).ravel()
    y = net_matris(ds.YData.Data)
    if y.shape[0] != x.size:
        y = y.T
    return x, y


def fft_mtf_ayar(analiz):
    """FFT MTF analizinin ayar nesnesi (IAS_FftMtf).

    pythonnet 3 ayar nesnesini temel arayuz tipiyle dondurur; FFT MTF'e ozel
    ozelliklere (MaximumFrequency, SampleSize, ...) erismek icin arayuze cevrilir.
    """
    s = analiz.GetSettings()
    try:
        return ZOSAPI.Analysis.Settings.Mtf.IAS_FftMtf(s)
    except Exception:
        return getattr(s, '__implementation__', s)


def operand_degeri(TheSystem, operand_adi):
    """MFE.GetOperandValue(<operand>, 0, 0, 0, 0, 0, 0, 0, 0)"""
    tip = getattr(ZOSAPI.Editors.MFE.MeritOperandType, operand_adi)
    return float(TheSystem.MFE.GetOperandValue(tip, 0, 0, 0, 0, 0, 0, 0, 0))


def effl(TheSystem):
    return operand_degeri(TheSystem, 'EFFL')


def kalinlik_solve(surf):
    """Kalinlik hucresinin solve tipi ('Fixed', 'Variable', 'SurfacePickup', ...)."""
    return ad(surf.ThicknessCell.GetSolveData().Type)


def paraxial_mi(surf):
    return ('paraxial' in str(surf.TypeName).lower()) or ('paraxial' in ad(surf.Type).lower())


def paraxial_bul(LDE):
    return [i for i in range(1, LDE.NumberOfSurfaces - 1) if paraxial_mi(LDE.GetSurfaceAt(i))]


def degisken_kalinlik_bul(LDE):
    return [i for i in range(0, LDE.NumberOfSurfaces)
            if kalinlik_solve(LDE.GetSurfaceAt(i)) == 'Variable']


def pickup_bul(LDE):
    return [i for i in range(0, LDE.NumberOfSurfaces)
            if 'Pickup' in kalinlik_solve(LDE.GetSurfaceAt(i))]


def optimize_et(TheSystem, cekirdek):
    """Damped least squares, otomatik cevrim, yerel optimizasyon."""
    opt = TheSystem.Tools.OpenLocalOptimization()
    opt.Algorithm = ZOSAPI.Tools.Optimization.OptimizationAlgorithm.DampedLeastSquares
    opt.Cycles = ZOSAPI.Tools.Optimization.OptimizationCycles.Automatic
    opt.NumberOfCores = int(cekirdek)
    opt.RunAndWaitForCompletion()
    opt.Close()


def find_on_axis_field(TheSystem):
    """(0, 0) koordinatindaki ilk field (1'den baslayan numara); yoksa 1."""
    try:
        alanlar = TheSystem.SystemData.Fields
        for i in range(1, alanlar.NumberOfFields + 1):
            f = alanlar.GetField(i)
            if f.X == 0 and f.Y == 0:
                return i
    except Exception:
        pass
    return 1


def analytic_diff_limit(TheSystem, freqGrid):
    """Dairesel aciklikli sistemin polikromatik diffraction limit MTF'i (eksende).
    Sadece OpticStudio diffraction limit serisi dondurmezse kullanilir."""
    fno = operand_degeri(TheSystem, 'WFNO')
    wls = TheSystem.SystemData.Wavelengths
    mtf = np.zeros(np.size(freqGrid))
    wSum = 0.0
    for i in range(1, wls.NumberOfWavelengths + 1):
        wl = wls.GetWavelength(i)
        fc = 1.0 / (wl.Wavelength * 1e-3 * abs(fno))   # kesim frekansi (cyc/mm)
        nu = np.minimum(np.asarray(freqGrid, float) / fc, 1.0)
        mtf = mtf + wl.Weight * (2 / np.pi) * (np.arccos(nu) - nu * np.sqrt(1 - nu ** 2))
        wSum += wl.Weight
    return mtf / wSum


def read_series(ds, freqGrid, freqScale=1.0):
    """Bir FFT MTF veri serisini okur (sutun 1: tanjansiyel, sutun 2: sajital),
    frekansi cyc/mm'ye cevirir (freqScale) ve ortak frekans izgarasina
    interpolasyon yapar (dogrusal, disari uzatmali)."""
    x, y = seri_xy(ds)
    x = x * freqScale
    t = interp1(x, y[:, 0], freqGrid, extrap=True)
    s = interp1(x, y[:, 1], freqGrid, extrap=True) if y.shape[1] > 1 else t.copy()
    return t, s


def mtf_hesapla(TheSystem, maxFreq, freqGrid, freqScale=1.0, showDiffLimit=False, fieldNo=0,
                sampleSize='S_64x64'):
    """Mevcut sistemde yeni bir polikromatik FFT MTF analizi calistirir.
    Donus: T, S (nFrek x nField), etiketler, diffraction limit dT, dS (yoksa None).
    fieldNo = 0: tum fieldler; fieldNo > 0: sadece o field (tek sutun).
    Her cagrida yeni analiz acilir; onceki sonuc tekrar kullanilamaz."""
    mtf = TheSystem.Analyses.New_FftMtf()
    try:
        ayar = fft_mtf_ayar(mtf)
        ayar.MaximumFrequency = maxFreq / freqScale      # afokalse cyc/mrad
        ayar.SampleSize = getattr(ZOSAPI.Analysis.SampleSizes, sampleSize)
        ayar.Wavelength.UseAllWavelengths()
        if fieldNo > 0:
            ayar.Field.SetFieldNumber(int(fieldNo))
        else:
            ayar.Field.UseAllFields()
        try:
            ayar.ShowDiffractionLimit = bool(showDiffLimit)
        except Exception:
            pass

        mtf.ApplyAndWaitForCompletion()
        sonuc = mtf.GetResults()
        seriler = [sonuc.GetDataSeries(i) for i in range(sonuc.NumberOfDataSeries)]
        isDiff = ['diff' in str(ds.Description).lower() for ds in seriler]
        fieldIdx = [i for i, d in enumerate(isDiff) if not d]

        if fieldNo > 0 and len(fieldIdx) != 1:
            raise RuntimeError('Single-field MTF (field %d) returned %d data series instead of 1.'
                               % (fieldNo, len(fieldIdx)))

        nF = np.size(freqGrid)
        T = np.full((nF, len(fieldIdx)), np.nan)
        S = T.copy()
        etiketler = []
        for f, i in enumerate(fieldIdx):
            T[:, f], S[:, f] = read_series(seriler[i], freqGrid, freqScale)
            etiketler.append(str(seriler[i].Description).strip())

        dT = dS = None
        diffIdx = [i for i, d in enumerate(isDiff) if d]
        if diffIdx:
            dT, dS = read_series(seriler[diffIdx[0]], freqGrid, freqScale)
        return T, S, etiketler, dT, dS
    finally:
        mtf.Close()


def mtf_tek_frekans(TheSystem, frekanslar, nAlan, maxCarpan=1.5, uyar=False):
    """Afokal scriptlerinin MTF okumasi: varsayilan ayarlarla FFT MTF, verilen
    frekans(lar)da T ve S. Donus: T, S (frekans sayisi x alan sayisi).
    Frekans araligin disindaysa NaN (MATLAB interp1 gibi)."""
    frekanslar = np.atleast_1d(np.asarray(frekanslar, float))
    a = TheSystem.Analyses.New_FftMtf()
    try:
        s = fft_mtf_ayar(a)
        s.MaximumFrequency = maxCarpan * float(np.max(frekanslar))
        s.SampleSize = ZOSAPI.Analysis.SampleSizes.S_64x64
        try:
            s.ShowDiffractionLimit = False
        except Exception:
            pass
        a.ApplyAndWaitForCompletion()
        r = a.GetResults()
        if uyar and r.NumberOfDataSeries != nAlan:
            uyari('MTF veri serisi sayisi (%d) alan sayisina (%d) esit degil. Sira kontrol edilmeli.'
                  % (r.NumberOfDataSeries, nAlan))
        T = np.full((frekanslar.size, nAlan), np.nan)
        S = T.copy()
        for i in range(min(r.NumberOfDataSeries, nAlan)):
            x, y = seri_xy(r.GetDataSeries(i))   # sutun 1: tanjansiyel, sutun 2: sajital
            T[:, i] = interp1(x, y[:, 0], frekanslar)
            S[:, i] = interp1(x, y[:, 1], frekanslar)
        return T, S
    finally:
        a.Close()


def find_variable_thickness(TheSystem):
    """Kalinligi variable olan yuzey: MC dosyasinin kompanzatoru. Tam bir tane beklenir."""
    found = degisken_kalinlik_bul(TheSystem.LDE)
    if not found:
        raise RuntimeError('No variable thickness found: the compensator cannot be identified.')
    if len(found) > 1:
        raise RuntimeError('%d variable thicknesses found (surfaces %s): exactly one (the compensator) is expected.'
                           % (len(found), ', '.join(str(f) for f in found)))
    return found[0]


def get_compensator(TheSystem, surfNo):
    return float(TheSystem.LDE.GetSurfaceAt(int(surfNo)).Thickness)


def set_compensator(TheSystem, surfNo, value):
    """Kompanzator kalinligini ayarlar ve sistemin gercekten aldigini kontrol eder."""
    surf = TheSystem.LDE.GetSurfaceAt(int(surfNo))
    surf.Thickness = float(value)
    actual = TheSystem.LDE.GetSurfaceAt(int(surfNo)).Thickness
    if abs(actual - value) > 1e-9:
        raise RuntimeError('Compensator thickness of surface %d could not be changed (wanted %.6f, system has %.6f).'
                           % (surfNo, value, actual))


def units_per_mm(TheSystem):
    """1 mm kac lens birimi (hata paylari um olarak verilir)."""
    u = ad(TheSystem.SystemData.Units.LensUnits).lower()
    if 'milli' in u:
        return 1.0
    if 'centi' in u:
        return 0.1
    if 'inch' in u:
        return 1 / 25.4
    if 'meter' in u:
        return 1e-3
    return 1.0


# =============================================================================
# DOSYA BULMA
# =============================================================================
def zmx_dosyalari(klasor):
    """Klasordeki tum .zmx dosyalari (buyuk/kucuk harf duyarsiz uzanti, tekrarsiz, sirali)."""
    adlar = [f for f in os.listdir(klasor)
             if f.lower().endswith('.zmx') and os.path.isfile(os.path.join(klasor, f))]
    goruldu, sonuc = set(), []
    for a in sorted(adlar):
        if a.lower() not in goruldu:
            goruldu.add(a.lower())
            sonuc.append(a)
    return sonuc


def mc_dosyalari(klasor, onek):
    """Adi tam olarak 'onek' ile baslayan .zmx dosyalari (buyuk/kucuk harf duyarli)."""
    return [a for a in zmx_dosyalari(klasor) if a.startswith(onek)]


def nominal_adaylari(klasor):
    """Adi 'MC_' ile baslamayan .zmx dosyalari (buyuk/kucuk harf duyarsiz)."""
    return [a for a in zmx_dosyalari(klasor) if not a.upper().startswith('MC_')]


def nominal_sec(klasor):
    """Nominal dosyayi bulur; birden fazlaysa listeden sectirir. Iptalde None."""
    adaylar = nominal_adaylari(klasor)
    if not adaylar:
        raise RuntimeError('No nominal .zmx file (name not starting with "MC_") found in the folder.')
    if len(adaylar) == 1:
        return adaylar[0]
    sec = listdlg(adaylar, 'Select the nominal file:')
    return None if sec is None else adaylar[sec]


def dosya_sec(adaylar, baslik, yok_mesaji):
    """Tek aday varsa onu, birden fazlaysa listeden secileni dondurur."""
    if not adaylar:
        raise RuntimeError(yok_mesaji)
    if len(adaylar) == 1:
        return adaylar[0]
    sec = listdlg(adaylar, baslik + ' sec:')
    if sec is None:
        raise RuntimeError('Dosya secilmedi: %s' % baslik)
    return adaylar[sec]


def klasor_olustur(yol):
    os.makedirs(yol, exist_ok=True)
    return yol


def sil_veya_yeni_ad(dosya):
    """Eski dosyayi siler. Silinemezse (baska programda acik) zaman damgali yeni ad dondurur."""
    if os.path.isfile(dosya):
        try:
            os.remove(dosya)
        except OSError:
            kok, uz = os.path.splitext(dosya)
            yeni = '%s_%s%s' % (kok, datetime.datetime.now().strftime('%Y%m%d_%H%M%S'), uz)
            print('\n%s is open in another program; new file: %s' % (os.path.basename(dosya), yeni))
            return yeni
    return dosya


# =============================================================================
# DIYALOGLAR (MATLAB uigetdir / inputdlg / listdlg / waitbar karsiliklari)
# tkinter yoksa konsoldan sorulur.
# =============================================================================
def _tk_kok():
    import tkinter as tk
    kok = tk.Tk()
    kok.withdraw()
    try:
        kok.attributes('-topmost', True)
    except Exception:
        pass
    return kok


def uigetdir(baslik='Select Zemax folder', baslangic=None):
    """Klasor secer; iptal edilirse None."""
    try:
        from tkinter import filedialog
        kok = _tk_kok()
        yol = filedialog.askdirectory(title=baslik, initialdir=baslangic or os.getcwd(), parent=kok)
        kok.destroy()
    except Exception:
        yol = input('%s (bos = iptal): ' % baslik).strip().strip('"')
    if not yol:
        return None
    return os.path.normpath(yol)


def inputdlg(sorular, baslik, varsayilan):
    """Birden fazla metin kutulu giris penceresi. Iptalde None, aksi halde metin listesi."""
    try:
        import tkinter as tk
    except Exception:
        tk = None
    if tk is None:
        print(baslik)
        return [input('%s [%s]: ' % (s, v)).strip() or v for s, v in zip(sorular, varsayilan)]

    sonuc = {'deger': None}
    kok = tk.Tk()
    kok.title(baslik)
    try:
        kok.attributes('-topmost', True)
    except Exception:
        pass
    kutular = []
    for i, (s, v) in enumerate(zip(sorular, varsayilan)):
        tk.Label(kok, text=s, anchor='w').grid(row=2 * i, column=0, columnspan=2, sticky='w', padx=10, pady=(8, 0))
        e = tk.Entry(kok, width=50)
        e.insert(0, v)
        e.grid(row=2 * i + 1, column=0, columnspan=2, padx=10, sticky='we')
        kutular.append(e)

    def tamam(_=None):
        sonuc['deger'] = [e.get() for e in kutular]
        kok.destroy()

    def iptal(_=None):
        kok.destroy()

    n = len(sorular)
    tk.Button(kok, text='OK', width=10, command=tamam).grid(row=2 * n, column=0, pady=10)
    tk.Button(kok, text='Cancel', width=10, command=iptal).grid(row=2 * n, column=1, pady=10)
    kok.bind('<Return>', tamam)
    kok.bind('<Escape>', iptal)
    kok.protocol('WM_DELETE_WINDOW', iptal)
    if kutular:
        kutular[0].focus_set()
    kok.mainloop()
    return sonuc['deger']


def listdlg(secenekler, mesaj):
    """Listeden tek secim. Secilen indeks (0'dan) ya da iptalde None."""
    try:
        import tkinter as tk
    except Exception:
        tk = None
    if tk is None:
        print(mesaj)
        for i, s in enumerate(secenekler):
            print('  %d) %s' % (i + 1, s))
        c = input('Numara (bos = iptal): ').strip()
        return int(c) - 1 if c.isdigit() and 1 <= int(c) <= len(secenekler) else None

    sonuc = {'deger': None}
    kok = tk.Tk()
    kok.title(mesaj)
    try:
        kok.attributes('-topmost', True)
    except Exception:
        pass
    tk.Label(kok, text=mesaj, anchor='w').pack(fill='x', padx=10, pady=(8, 0))
    lb = tk.Listbox(kok, width=70, height=min(15, max(5, len(secenekler))), exportselection=False)
    for s in secenekler:
        lb.insert('end', s)
    lb.selection_set(0)
    lb.pack(padx=10, pady=5, fill='both', expand=True)

    def tamam(_=None):
        sec = lb.curselection()
        sonuc['deger'] = sec[0] if sec else None
        kok.destroy()

    def iptal(_=None):
        kok.destroy()

    cerceve = tk.Frame(kok)
    cerceve.pack(pady=8)
    tk.Button(cerceve, text='OK', width=10, command=tamam).pack(side='left', padx=5)
    tk.Button(cerceve, text='Cancel', width=10, command=iptal).pack(side='left', padx=5)
    lb.bind('<Double-Button-1>', tamam)
    kok.bind('<Return>', tamam)
    kok.bind('<Escape>', iptal)
    kok.protocol('WM_DELETE_WINDOW', iptal)
    kok.mainloop()
    return sonuc['deger']


class WaitBar:
    """MATLAB waitbar karsiligi. Pencere kapatilirsa (ya da tkinter yoksa) konsola yazar."""

    def __init__(self, mesaj, baslik):
        self.kok = None
        self.son_yuzde = -1
        try:
            import tkinter as tk
            from tkinter import ttk
            self.kok = tk.Tk()
            self.kok.title(baslik)
            self.etiket = tk.Label(self.kok, text=mesaj, width=45, anchor='w')
            self.etiket.pack(padx=12, pady=(10, 4))
            self.cubuk = ttk.Progressbar(self.kok, length=320, maximum=1000)
            self.cubuk.pack(padx=12, pady=(0, 12))
            self.kok.protocol('WM_DELETE_WINDOW', self.kapat)
            self.kok.update()
        except Exception:
            self.kok = None

    def guncelle(self, oran, mesaj):
        if self.kok is not None:
            try:
                self.cubuk['value'] = 1000 * oran
                self.etiket['text'] = mesaj
                self.kok.update()
                return
            except Exception:
                self.kok = None
        yuzde = int(100 * oran)
        if yuzde // 10 != self.son_yuzde // 10:
            print('  %s' % mesaj)
            self.son_yuzde = yuzde

    def kapat(self):
        if self.kok is not None:
            try:
                self.kok.destroy()
            except Exception:
                pass
        self.kok = None


# =============================================================================
# ISTATISTIK VE INTERPOLASYON
# =============================================================================
def interp1(x, y, xq, extrap=False):
    """MATLAB interp1(x, y, xq) / interp1(..., 'linear', 'extrap').
    y (n,) ya da (n, k); aralik disi: extrap=False -> NaN."""
    x = np.asarray(x, float).ravel()
    y = np.asarray(y, float)
    xq_arr = np.asarray(xq, float)
    skaler = xq_arr.ndim == 0
    xq_arr = np.atleast_1d(xq_arr).ravel()
    sira = np.argsort(x)
    x = x[sira]
    y = y[sira]
    tek = y.ndim == 1
    Y = y.reshape(len(x), -1)
    out = np.empty((xq_arr.size, Y.shape[1]))
    for j in range(Y.shape[1]):
        out[:, j] = np.interp(xq_arr, x, Y[:, j])
        if extrap and len(x) > 1:
            lo = xq_arr < x[0]
            hi = xq_arr > x[-1]
            e0 = (Y[1, j] - Y[0, j]) / (x[1] - x[0])
            e1 = (Y[-1, j] - Y[-2, j]) / (x[-1] - x[-2])
            out[lo, j] = Y[0, j] + e0 * (xq_arr[lo] - x[0])
            out[hi, j] = Y[-1, j] + e1 * (xq_arr[hi] - x[-1])
        elif not extrap:
            out[(xq_arr < x[0]) | (xq_arr > x[-1]), j] = np.nan
    if tek:
        out = out[:, 0]
        return float(out[0]) if skaler else out
    return out[0] if skaler else out


def std1(x):
    """MATLAB std (N-1); tek elemanda 0."""
    x = np.asarray(x, float).ravel()
    return float(np.std(x, ddof=1)) if x.size > 1 else 0.0


def yield_value(data, yieldPct):
    """data: nSistem x nFrek. Her frekansta sistemlerin en az %yieldPct'inin
    sagladigi (esit veya ustunde kaldigi) deger."""
    data = np.asarray(data, float)
    if data.ndim == 1:
        data = data.reshape(-1, 1)
    sirali = -np.sort(-data, axis=0)
    idx = max(1, int(np.ceil(yieldPct / 100.0 * data.shape[0])))
    return sirali[idx - 1, :]


def verim_degeri(x, yuzde):
    """Degerlerin en az %yuzde'sinin sagladigi (esit veya ustunde kaldigi) deger."""
    x = -np.sort(-np.asarray(x, float).ravel())
    return float(x[max(1, int(np.ceil(yuzde / 100.0 * x.size))) - 1])


def percentile95(x):
    """%95'lik dilim (en yakin sira), toolbox gerekmez."""
    x = np.sort(np.asarray(x, float).ravel())
    return float(x[max(1, int(np.ceil(0.95 * x.size))) - 1])


def yuzdelik(x, p):
    """MATLAB: interp1(linspace(0, 100, n), sort(x), p)"""
    x = np.sort(np.asarray(x, float).ravel())
    if x.size == 0:
        return float('nan')
    if x.size == 1:
        return float(x[0])
    return float(np.interp(p, np.linspace(0, 100, x.size), x))


def gecis_metni(b):
    """True/False -> 'PASS'/'FAIL'"""
    return ['PASS' if v else 'FAIL' for v in np.asarray(b, bool).ravel()]


def sayi(s):
    """MATLAB str2double: sayiya cevrilemezse NaN."""
    try:
        return float(str(s).strip().replace(',', '.'))
    except ValueError:
        return float('nan')


def gnum(v):
    """MATLAB string(sayi) / %g benzeri kisa sayi metni."""
    return '%g' % v


# =============================================================================
# EXCEL / MAT
# =============================================================================
def excel_yaz(dosya, sayfalar):
    """sayfalar: [(sayfa_adi, DataFrame), ...]. Eski dosya silinir (eski satir/sayfa kalmasin)."""
    import pandas as pd
    if os.path.isfile(dosya):
        os.remove(dosya)
    with pd.ExcelWriter(dosya, engine='openpyxl') as w:
        for ad_, df in sayfalar:
            df.to_excel(w, sheet_name=ad_[:31], index=False)


def excel_oku(dosya, sayfa):
    """readtable(dosya, 'Sheet', sayfa); sayfa yoksa ilk sayfa."""
    import pandas as pd
    try:
        return pd.read_excel(dosya, sheet_name=sayfa)
    except Exception:
        return pd.read_excel(dosya)


def hucre_dizisi(liste):
    """Metin listesini .mat dosyasinda hucre dizisi (cell) olarak saklamak icin."""
    a = np.empty((len(liste), 1), dtype=object)
    for i, s in enumerate(liste):
        a[i, 0] = str(s)
    return a


def mat_metin_listesi(deger):
    """loadmat ile okunan hucre/char/metin dizisini Python metin listesine cevirir.
    MATLAB 'string' dizileri scipy ile okunamaz; o durumda ValueError."""
    if isinstance(deger, str):
        return [deger]
    a = np.asarray(deger)
    if a.dtype.kind in ('U', 'S'):
        return [str(s).strip() for s in a.ravel()]
    if a.dtype == object:
        sonuc = []
        for s in a.ravel():
            s = np.asarray(s)
            if s.dtype.kind in ('U', 'S'):
                sonuc.append(''.join(str(c) for c in s.ravel()).strip() if s.size else '')
            else:
                raise ValueError('metin okunamadi')
        return sonuc
    raise ValueError('MATLAB string dizisi scipy ile okunamiyor')


# =============================================================================
# GRAFIK YARDIMCILARI
# =============================================================================
_MATLAB_RENK = [(0, 0.4470, 0.7410), (0.8500, 0.3250, 0.0980), (0.9290, 0.6940, 0.1250),
                (0.4940, 0.1840, 0.5560), (0.4660, 0.6740, 0.1880), (0.3010, 0.7450, 0.9330),
                (0.6350, 0.0780, 0.1840)]

YAZI = ['Arial', 'DejaVu Sans']                  # Turkce harfler icin
YAZI_SABIT = ['Courier New', 'DejaVu Sans Mono']


def lines(n):
    """MATLAB lines(n) renk sirasi."""
    return [_MATLAB_RENK[i % len(_MATLAB_RENK)] for i in range(n)]


def stil_ayarla():
    import logging
    import matplotlib
    logging.getLogger('matplotlib.font_manager').setLevel(logging.ERROR)   # Arial yoksa uyari basmasin
    matplotlib.rcParams['font.family'] = 'sans-serif'
    matplotlib.rcParams['font.sans-serif'] = YAZI + list(matplotlib.rcParams['font.sans-serif'])
    matplotlib.rcParams['pdf.fonttype'] = 42
    matplotlib.rcParams['axes.unicode_minus'] = False


def xline(ax, x, stil='k-', etiket=None, lw=1.0):
    """MATLAB xline(x, stil, etiket): dikey cizgi + ustte etiket (lejanta girmez)."""
    renk, ls = _stil_coz(stil)
    ax.axvline(x, color=renk, linestyle=ls, linewidth=lw, label='_nolegend_')
    if etiket:
        ax.text(x, 0.98, ' ' + etiket, transform=ax.get_xaxis_transform(), rotation=90,
                va='top', ha='right', fontsize=8, color=renk)


def yline(ax, y, stil='k-', etiket=None, lw=1.0):
    """MATLAB yline(y, stil, etiket): yatay cizgi + sagda etiket (lejanta girmez)."""
    renk, ls = _stil_coz(stil)
    ax.axhline(y, color=renk, linestyle=ls, linewidth=lw, label='_nolegend_')
    if etiket:
        ax.text(0.99, y, etiket, transform=ax.get_yaxis_transform(), va='bottom', ha='right',
                fontsize=8, color=renk)


def _stil_coz(stil):
    renkler = {'r': 'r', 'g': 'g', 'k': 'k', 'm': 'm', 'b': 'b', 'c': 'c', 'y': 'y'}
    renk = 'k'
    for c in stil:
        if c in renkler:
            renk = renkler[c]
            break
    for ls in ('--', '-.', ':', '-'):
        if ls in stil:
            return renk, ls
    return renk, '-'


def histogram(ax, x, kenarlar=None, n_bin=None, **kw):
    """MATLAB histogram(x) ('BinMethod', 'auto') ya da verilen kenarlar / bin sayisi."""
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if kenarlar is None:
        kenarlar = n_bin if n_bin is not None else np.histogram_bin_edges(x, bins='auto')
    kw.setdefault('edgecolor', 'k')
    kw.setdefault('linewidth', 0.5)
    kw.setdefault('color', _MATLAB_RENK[0])
    return ax.hist(x, bins=kenarlar, **kw)


def resim_kaydet(fig, dosya, dpi=300):
    """exportgraphics(fig, dosya, 'Resolution', 300)"""
    fig.savefig(dosya, dpi=dpi, bbox_inches='tight', facecolor='white')


# =============================================================================
# A4 PDF RAPOR SAYFALARI
# =============================================================================
A4_INCH = (21 / 2.54, 29.7 / 2.54)
PLOT_POS = [[0.12, 0.63, 0.80, 0.27], [0.12, 0.20, 0.80, 0.27]]   # ust / alt grafik


def new_a4_page():
    """Bos A4 dikey sayfa (21 x 29.7 cm). Ekranda gosterilmez."""
    from matplotlib.figure import Figure
    stil_ayarla()
    return Figure(figsize=A4_INCH, facecolor='white')


def add_page_title(fig, baslik):
    fig.text(0.5, 0.935, baslik, ha='center', va='center', fontsize=11, fontweight='bold',
             family=YAZI, wrap=True)


def _metin_genisligi(metin, punto, aile):
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath
    if not metin:
        return 0.0
    fp = FontProperties(family=aile, size=punto)
    try:
        return TextPath((0, 0), metin.replace(' ', '\u00a0'), prop=fp).get_extents().width
    except Exception:
        return 0.55 * punto * len(metin)


def satir_kaydir(satirlar, punto, aile, genislik_pt):
    """Her paragrafi verilen genislige gore kelime kelime kaydirir (MATLAB textbox gibi)."""
    sonuc = []
    for satir in satirlar:
        satir = str(satir)
        if satir == '' or _metin_genisligi(satir, punto, aile) <= genislik_pt:
            sonuc.append(satir)
            continue
        bas = len(satir) - len(satir.lstrip(' '))
        kelimeler = satir.lstrip(' ').split(' ')
        mevcut = ' ' * bas
        for k in kelimeler:
            deneme = (mevcut + ' ' + k) if mevcut.strip() else (mevcut + k)
            if mevcut.strip() and _metin_genisligi(deneme, punto, aile) > genislik_pt:
                sonuc.append(mevcut)
                mevcut = k
            else:
                mevcut = deneme
        sonuc.append(mevcut)
    return sonuc


def text_page(baslik, satirlar, yazi_tipi='Arial', punto=10):
    """Baslik ve satir kaydirmali metin iceren A4 sayfa (her eleman bir paragraf/satir)."""
    fig = new_a4_page()
    aile = YAZI_SABIT if 'courier' in yazi_tipi.lower() else YAZI
    fig.text(0.08, 0.94, baslik, ha='left', va='top', fontsize=14, fontweight='bold', family=YAZI)
    genislik_pt = 0.84 * A4_INCH[0] * 72
    metin = '\n'.join(satir_kaydir(satirlar, punto, aile, genislik_pt))
    fig.text(0.08, 0.885, metin, ha='left', va='top', fontsize=punto, family=aile, linespacing=1.25)
    return fig


def place_legend(ax, n_sutun):
    """Lejant eksenin altinda ortali (eksen boyutu degismez)."""
    h, l = ax.get_legend_handles_labels()
    if not h:
        return
    ncol = max(1, min(n_sutun, len(h)))
    # matplotlib lejanti sutun sutun doldurur; MATLAB gibi satir satir dolsun diye sirala
    nrow = int(np.ceil(len(h) / ncol))
    sira = [r * ncol + c for c in range(ncol) for r in range(nrow) if r * ncol + c < len(h)]
    ax.legend([h[i] for i in sira], [l[i] for i in sira], loc='upper center', bbox_to_anchor=(0.5, -0.2),
              ncol=ncol, fontsize=8, frameon=True)


def a4_eksen(fig, konum):
    """A4 sayfada MATLAB gibi normalize konumda eksen (pbaspect [1.6 1 1])."""
    ax = fig.add_axes(konum)
    ax.tick_params(labelsize=9)
    ax.set_box_aspect(1 / 1.6)
    return ax


def add_page_frame(fig, ust_bilgi, sayfa_no, n_sayfa):
    """Ust bilgi, alt bilgi (sayfa numarasi) ve ince cizgiler."""
    from matplotlib.lines import Line2D
    for y in (0.965, 0.035):
        fig.add_artist(Line2D([0.06, 0.94], [y, y], transform=fig.transFigure, color=(0.6, 0.6, 0.6), lw=0.5))
    fig.text(0.06, 0.970, ust_bilgi, ha='left', va='bottom', fontsize=8, color=(0.4, 0.4, 0.4), family=YAZI)
    fig.text(0.94, 0.030, 'Sayfa %d / %d' % (sayfa_no, n_sayfa), ha='right', va='top', fontsize=8,
             color=(0.4, 0.4, 0.4), family=YAZI)


def pdf_yaz(sayfalar, pdf_dosya, ust_bilgi, pngler=()):
    """Sayfalara ust bilgi ve sayfa numarasi ekler, tek bir cok sayfali PDF yazar.
    pngler: [(sayfa, png_dosyasi), ...] - bu sayfalar ayrica 300 dpi PNG olarak kaydedilir.
    Eski rapor baska bir programda aciksa zaman damgali yeni ad kullanilir."""
    from matplotlib.backends.backend_pdf import PdfPages
    n = len(sayfalar)
    for p, fig in enumerate(sayfalar, start=1):
        add_page_frame(fig, ust_bilgi, p, n)
    for fig, png in pngler:
        fig.savefig(png, dpi=300, facecolor='white')
    pdf_dosya = sil_veya_yeni_ad(pdf_dosya)
    with PdfPages(pdf_dosya) as pdf:
        for fig in sayfalar:
            pdf.savefig(fig)
    print('\nPDF report saved to:\n%s' % pdf_dosya)
    return pdf_dosya


def grafik_sayfalari(cizimler):
    """Grafikleri A4 sayfalara yerlestirir: her sayfada iki grafik (ust ve alt),
    hepsi ayni boyutta; lejant grafigin altina konur.
    cizimler: [ciz(ax) fonksiyonu, ...] - her biri bir ekseni cizer."""
    konum = [[0.14, 0.61, 0.72, 0.26], [0.14, 0.18, 0.72, 0.26]]
    n_s = int(np.ceil(len(cizimler) / 2))
    figs = []
    for s in range(n_s):
        fig = new_a4_page()
        add_page_title(fig, 'GRAFİKLER (%d / %d)' % (s + 1, n_s))
        for p in range(2):
            i = 2 * s + p
            if i >= len(cizimler):
                break
            ax = fig.add_axes(konum[p])
            ax.tick_params(labelsize=9)
            cizimler[i](ax)
            place_legend(ax, 6)
        figs.append(fig)
    return figs


def mtf_sayfasi(baslik, freqGrid, diffT, diffS, egriT, egriS, fieldLabels, onAxisField, maxFreq,
                ust_baslik='All fields'):
    """MTF yield sayfasi: ustte tum fieldler, altta on-axis field.
    Duz cizgi tanjansiyel, kesikli cizgi sajital, siyah diffraction limit.
    egriT, egriS: nFrek x nField. onAxisField: 1'den baslayan numara."""
    fig = new_a4_page()
    add_page_title(fig, baslik)
    nFields = egriT.shape[1]
    renkler = lines(nFields)
    showDiffS = np.max(np.abs(np.asarray(diffT) - np.asarray(diffS))) > 1e-6
    paneller = [range(nFields), [onAxisField - 1]]
    basliklar = [ust_baslik, 'On-axis field: ' + fieldLabels[onAxisField - 1]]
    for p in range(2):
        ax = a4_eksen(fig, PLOT_POS[p])
        ax.plot(freqGrid, diffT, 'k-', lw=1.5, label='Diff. limit')
        if showDiffS:
            ax.plot(freqGrid, diffS, 'k--', lw=1.5, label='Diff. limit S')
        for f in paneller[p]:
            ax.plot(freqGrid, egriT[:, f], '-', color=renkler[f], lw=1.2, label='F%d T' % (f + 1))
            ax.plot(freqGrid, egriS[:, f], '--', color=renkler[f], lw=1.2, label='F%d S' % (f + 1))
        ax.set_xlim(0, maxFreq)
        ax.set_ylim(0, 1)
        ax.set_xlabel('Spatial frequency (cyc/mm)', fontsize=9)
        ax.set_ylabel('Modulus of the OTF', fontsize=9)
        ax.set_title(basliklar[p], fontsize=10)
        ax.grid(True, alpha=0.3)
        place_legend(ax, 6)
    return fig


def simdi(bicim='%d.%m.%Y %H:%M'):
    return datetime.datetime.now().strftime(bicim)


def hata_cik(mesaj):
    """MATLAB error(): mesaji yazip programi durdurur."""
    raise SystemExit('HATA: ' + mesaj)


def uyari(mesaj):
    """MATLAB warning()"""
    print('Warning: ' + mesaj, file=sys.stderr)
