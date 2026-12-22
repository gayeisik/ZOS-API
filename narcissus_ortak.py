"""NARCISSUS ORTAK MODULU (ZOS-API, Python)

Narcissus_Birebir.py ve Narcissus_Gelismis.py'nin ortak kullandigi kodlar:
  * ZOS-API yardimcilari: batch ray trace (polarizasyonlu / polarizasyonsuz),
    analiz metin ciktisi, merit operand degeri
  * Lens dosyasini ana sisteme dokunmadan ayri sistem olarak acma
  * Tasarim hazirligi (makaledeki kosullar) ve ghost dosyalarinin kodla uretimi
  * Multi-config: her config icin tek config'lik kopya
  * Tum configlerin sonuclarini tek bir A4 PDF raporda toplama

AKIS (ayar['ghostKaynagi'] = 'otomatik', varsayilan)
  Orijinal dosyaya dokunulmaz. Her config icin:

    <lens klasoru>/NARCISSUS/Config_c/<lens>_Cc.zmx       <- tek config'lik kopya
                                     <lens>_Cc_NARC.zmx  <- hazirlanmis sistem (analiz bunun uzerinde)
                                     GH002000.zmx ...    <- bu sistemden uretilen ghostlar

  1. Tek config'lik kopya (MakeSingleConfiguration, MCE operandlari silinir).
  2. hazirla(): solve/pickup'lar ve yari caplar fixed; LDE'deki stop'tan onceki
     yuzeyler (dedektor penceresi, filtre vb.) silinir, obje kalinligina eklenir ->
     stop = yuzey 1; etkisiz coordinate break ve dummy (iki tarafi hava) yuzeyler
     silinir, kalinliklari onceki yuzeye eklenir; tilt/decenter varsa hata;
     kaplamasiz yuzeyler uyarilir ya da istenen kaplama atanir.
  3. ghost_uret(): ZOS-API'de Ghost Focus Generator olmadigi icin her yuzey
     s = 2 .. goruntu-1 icin tek yansimali sistem kodla kurulur
     (s'de ayna + ghost reflector kaplamasi, donus yolunda 1..s-1 yuzeyleri,
     goruntu dedektor duzleminde) ve GHsss000.zmx olarak kaydedilir.
  4. Seçilen analiz(ler) her config icin calisir; analiz basina bir PDF.

  ayar['ghostKaynagi'] = 'mevcut': Ghost Focus Generator ile elle uretilmis
  dosyalar kullanilir (dogrulama icin). Tek config'te lens klasorunde,
  multi-config'te NARCISSUS/Config_c klasorlerinde (<lens>_Cc.zmx kopyasindan
  uretilmis) aranir; olmayan configler atlanir.
"""

import contextlib
import datetime
import math
import os
import re
import tempfile

import numpy as np

import zos_common as zc


class NarcissusHata(Exception):
    """Bir config'in analizini durduran hata (diger configler devam eder)."""


# =============================================================================
# ZOS-API YARDIMCILARI
# =============================================================================
def nsur(system):
    """ZPL NSUR() karsiligi: goruntu yuzeyinin numarasi."""
    return int(system.LDE.NumberOfSurfaces) - 1


def wavelengths(system):
    w = system.SystemData.Wavelengths
    return [w.GetWavelength(i).Wavelength for i in range(1, w.NumberOfWavelengths + 1)]


def primary_wave(system):
    w = system.SystemData.Wavelengths
    for i in range(1, w.NumberOfWavelengths + 1):
        if w.GetWavelength(i).IsPrimary:
            return i
    return 1


def lens_dir(system):
    return os.path.dirname(str(system.SystemFile))


def read_text_auto(path):
    """OpticStudio metin ciktilari genelde UTF-16 (BOM'lu) yazilir; kodlamayi tahmin et."""
    with open(path, 'rb') as f:
        raw = f.read()
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return raw.decode('utf-16')
    if raw[:3] == b'\xef\xbb\xbf':
        return raw[3:].decode('utf-8')
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw.decode('latin-1')


def zpl_sval(s):
    """ZPL SVAL() gibi: bastaki sayisal kismi oku, okunamazsa 0 (C atof davranisi).
    Ondalik ayirac nokta ya da virgul olabilir: Turkce (vb.) Windows'ta OpticStudio metin
    ciktilarini '2,133' gibi yazar; virgul nokta kabul edilmezse 2,133 -> 2 ve 0,987 -> 0 okunur."""
    m = re.match(r'\s*[-+]?(\d+[.,]?\d*|[.,]\d+)([eE][-+]?\d+)?', s)
    return float(m.group(0).replace(',', '.')) if m else 0.0


def analysis_text(system, Z, analysis_id, cfg_file=None):
    """Bir analizi calistirip metin ciktisini dondurur (ZPL GETTEXTFILE karsiligi)."""
    ana = system.Analyses.New_Analysis(analysis_id)
    try:
        if cfg_file:
            ana.GetSettings().LoadFrom(cfg_file)
        ana.ApplyAndWaitForCompletion()
        fd, tmp = tempfile.mkstemp(suffix='.txt')
        os.close(fd)
        try:
            ana.GetResults().GetTextFile(tmp)
            return read_text_auto(tmp)
        finally:
            os.remove(tmp)
    finally:
        ana.Close()


def vig_cfg_bul(app, lens_klasor, yaz=print):
    """Vignetting Plot ayar dosyasi verilmediyse makronun kullandigi ayari arar.
    Makro nominal icin GETTEXTFILE ..., Vig, "vig_set.cfg", 2 kullanir; ghost dosyalarinda ayar vermez ve
    OpticStudio'da 'Save' ile kaydedilmis varsayilan ayar (Ray Density, Field Density) gecerli olur.
    ZOS-API'nin New_Analysis'i bu kaydedilmis ayari her zaman almaz; ayar dosyasi bulunamazsa fabrika ayari
    (az sayida alan noktasi) kullanilir ve egriler koseli cikar.
    Arama sirasi: lens klasoru ve iki ust klasoru (NARCISSUS/Config_c icin), sonra <Zemax>/Configs;
    dosya adlari vig_set.cfg, VIG.CFG."""
    adaylar = []
    k = os.path.abspath(lens_klasor)
    for _ in range(3):
        adaylar.append(k)
        k = os.path.dirname(k)
    try:
        adaylar.append(os.path.join(str(app.ZemaxDataDir), 'Configs'))
    except Exception:
        pass
    for kl in adaylar:
        try:
            adlar = {a.lower(): a for a in os.listdir(kl)}
        except OSError:
            continue
        for ad in ('vig_set.cfg', 'vig.cfg'):
            if ad in adlar:
                yol = os.path.join(kl, adlar[ad])
                yaz('Vignetting Plot ayari: %s' % yol)
                return yol
    yaz('UYARI: Vignetting Plot ayar dosyasi (vig_set.cfg) bulunamadi; OpticStudio fabrika ayari kullaniliyor. '
        'Egriler koseli ve makrodan farkli cikabilir: arayuzde makaledeki ayarla (Ray Density 50, Field '
        'Density 100) kaydedilmis .CFG dosyasini verin.')
    return None


def _read_next(data, n_out):
    """pythonnet surumune gore out parametreleri: once argumansiz, olmazsa yer tutucularla."""
    try:
        return data.ReadNextResult()
    except TypeError:
        return data.ReadNextResult(*([0] * n_out))


def trace_unpol(system, Z, rays, to_surface):
    """Normalize koordinatli, polarizasyonsuz batch ray trace.
    rays: (wave, hx, hy, px, py) listesi. Donen: (err_code, vig_code) dizileri."""
    tool = system.Tools.OpenBatchRayTrace()
    try:
        data = tool.CreateNormUnpol(len(rays), Z.Tools.RayTrace.RaysType.Real, to_surface)
        om = Z.Tools.RayTrace.OPDMode
        opd = getattr(om, 'None_', None) or getattr(om, 'None')
        for (w, hx, hy, px, py) in rays:
            data.AddRay(int(w), float(hx), float(hy), float(px), float(py), opd)
        tool.RunAndWaitForCompletion()
        data.StartReadingResults()
        err = np.zeros(len(rays), dtype=int)
        vig = np.zeros(len(rays), dtype=int)
        for i in range(len(rays)):
            r = _read_next(data, 14)
            if not r[0]:
                err[i:] = -1
                break
            err[i], vig[i] = r[2], r[3]
        return err, vig
    finally:
        tool.Close()


def trace_xy(system, Z, rays, to_surface):
    """trace_unpol gibi; ayrica isinlarin to_surface uzerindeki x, y konumlarini dondurur.
    Donen: (err, vig, x, y) dizileri."""
    tool = system.Tools.OpenBatchRayTrace()
    try:
        data = tool.CreateNormUnpol(len(rays), Z.Tools.RayTrace.RaysType.Real, to_surface)
        om = Z.Tools.RayTrace.OPDMode
        opd = getattr(om, 'None_', None) or getattr(om, 'None')
        for (w, hx, hy, px, py) in rays:
            data.AddRay(int(w), float(hx), float(hy), float(px), float(py), opd)
        tool.RunAndWaitForCompletion()
        data.StartReadingResults()
        n = len(rays)
        err, vig = np.full(n, -1, dtype=int), np.zeros(n, dtype=int)
        x, y = np.zeros(n), np.zeros(n)
        for i in range(n):
            r = _read_next(data, 14)
            if not r[0]:
                break
            err[i], vig[i], x[i], y[i] = r[2], r[3], r[4], r[5]
        return err, vig, x, y
    finally:
        tool.Close()


def trace_pol_intensity(system, Z, rays, to_surface):
    """Polarizasyonsuz isik icin gecirgenlik: x ve y dogrusal polarizasyonla yapilan
    polarizasyonlu isin izlemesindeki yogunluklarin ortalamasi (OpticStudio'nun
    'unpolarized' hesabi ve ZPL POLTRACE de boyle yapar). Basarisiz isin = 0."""
    out = np.zeros(len(rays))
    for ex, ey in ((1.0, 0.0), (0.0, 1.0)):
        tool = system.Tools.OpenBatchRayTrace()
        try:
            data = tool.CreateNormPol(len(rays), Z.Tools.RayTrace.RaysType.Real, ex, ey, 0.0, 0.0, to_surface)
            for (w, hx, hy, px, py) in rays:
                # baslangic alani AddRay'de de ayni polarizasyonla veriliyor (exr, exi, eyr, eyi, ezr, ezi)
                data.AddRay(int(w), float(hx), float(hy), float(px), float(py), ex, 0.0, ey, 0.0, 0.0, 0.0)
            tool.RunAndWaitForCompletion()
            data.StartReadingResults()
            for i in range(len(rays)):
                r = _read_next(data, 9)
                if not r[0]:
                    break
                if r[2] == 0:
                    out[i] += 0.5 * r[9]
        finally:
            tool.Close()
    return out


def operand(system, Z, name, srf=0, wave=0, hx=0.0, hy=0.0, px=0.0, py=0.0, ex=0.0, ey=0.0):
    """Merit operandi degerini dogrudan hesaplar (ZPL OPEV/OCOD karsiligi)."""
    t = getattr(Z.Editors.MFE.MeritOperandType, name)
    return system.MFE.GetOperandValue(t, int(srf), int(wave), float(hx), float(hy),
                                      float(px), float(py), float(ex), float(ey))


def uc_basamak(*eksenler):
    """NITD eksenlerinde degerler 3 ondalik basamakla (0.012 gibi)."""
    from matplotlib.ticker import FormatStrFormatter
    for e in eksenler:
        e.set_major_formatter(FormatStrFormatter('%.3f'))


def makro_eksen(ax, x_max, y_lo, y_hi):
    """Narcissus.zpl'deki eksenler: PLOT RANGEX 0, maks alan; TICK alan/13 ve (y araligi)/10.
    Boylece en ust y etiketi tam maksimum degerdir (makrodaki 0.475 gibi), etiketler 3 basamak."""
    from matplotlib.ticker import FormatStrFormatter
    x_max = float(x_max) if x_max and x_max > 0 else 1.0
    if not y_hi > y_lo:
        y_hi = y_lo + 1e-6
    ax.set_xlim(0, x_max)
    ax.set_ylim(y_lo, y_hi)
    ax.set_xticks(np.linspace(0, x_max, 14))
    ax.set_yticks(np.linspace(y_lo, y_hi, 11))
    ax.xaxis.set_major_formatter(FormatStrFormatter('%.3f'))
    ax.yaxis.set_major_formatter(FormatStrFormatter('%.3f'))
    for t in ax.get_xticklabels():
        t.set_rotation(45)


class SistemAc:
    """Lens dosyasini ana sisteme dokunmadan ayri sistem olarak acar (LoadNewSystem).
    OpticStudio buna izin vermezse (or. bazi Interactive Extension kurulumlari) dosya ana
    sisteme yuklenir ve blok bitince eski dosya geri yuklenir (ZPL 'loadlens' gibi).
    Bu durumda ana sistemdeki KAYDEDILMEMIS degisiklikler kaybolur: dosyayi once kaydedin.

        with SistemAc(app, yol) as s:
            ...
    """

    def __init__(self, app, yol):
        self.app, self.yol = app, yol
        self.s = None
        self.eski = None

    def __enter__(self):
        try:
            s = self.app.LoadNewSystem(self.yol)
        except Exception:
            s = None
        if s is not None:
            self.s = s
            return s
        p = self.app.PrimarySystem
        self.eski = str(p.SystemFile)
        if not p.LoadFile(self.yol, False):
            raise NarcissusHata('Dosya acilamadi: %s' % self.yol)
        self.s = p
        return p

    def __exit__(self, *exc):
        if self.eski is None:
            try:
                self.s.Close(False)
            except Exception:
                pass
        elif self.eski:
            self.app.PrimarySystem.LoadFile(self.eski, False)
        return False


# =============================================================================
# MULTI-CONFIG
# =============================================================================
GHOST_RE = re.compile(r'^GH(\d{3})(\d{3})\.(ZMX|ZOS)$', re.IGNORECASE)
CIKTI_KLASOR = 'NARCISSUS'


def ghost_var_mi(klasor):
    """Klasorde tek yansimali ghost dosyasi (GHsss000.zmx/.zos) var mi?"""
    if not os.path.isdir(klasor):
        return False
    return any(GHOST_RE.match(a) and GHOST_RE.match(a).group(2) == '000' for a in os.listdir(klasor))


def config_listesi(n_cfg, secim):
    """secim: None (hepsi), int ya da liste. Gecersiz numara hata verir."""
    if secim is None:
        return list(range(1, n_cfg + 1))
    if isinstance(secim, int):
        secim = [secim]
    secim = sorted(set(int(c) for c in secim))
    kotu = [c for c in secim if not 1 <= c <= n_cfg]
    if kotu:
        zc.hata_cik('Dosyada olmayan config secildi: %s (config sayisi %d).' % (kotu, n_cfg))
    return secim


def maks_yari_caplar(system, Z=None, yeniden=True):
    """Makrodaki 'Set maximum diameter': {yuzey: tum configlerdeki en buyuk yari cap}.
    yeniden=True (makro gibi): obje, stop ve goruntu disindaki tum yuzeylerin yari capi Automatic yapilir,
      yani tasarimdaki (yuvarlanmis, uretilebilirlik paylı) degerler yerine isin demetinin gercekten
      kapladigi acik aciklik (CA) her configde yeniden hesaplanir ve en buyugu alinir.
    yeniden=False: tasarimdaki fixed degerler korunur; yalnizca Automatic olan ya da configden confige
      degisen yari caplar en buyuk degere sabitlenir.
    Stop yuzeyi hicbir zaman degistirilmez (soguk durak acikligi / sistem aperturu)."""
    LDE, mce = system.LDE, system.MCE
    n_cfg = int(mce.NumberOfConfigurations)
    stop = int(LDE.StopSurface)
    yuzeyler = [i for i in range(1, nsur(system)) if i != stop]     # obje, stop ve goruntu haric
    if yeniden:
        # Makrodaki SOLVETYPE n, SM (Maximum: tum configlerdeki otomatik degerin en buyugu); yoksa Automatic
        oto = getattr(Z.Editors.SolveType, 'Maximum', None) or Z.Editors.SolveType.Automatic
        for i in yuzeyler:
            cell = LDE.GetSurfaceAt(i).SemiDiameterCell
            cell.SetSolveData(cell.CreateSolveType(oto))
    try:
        eski = int(mce.CurrentConfiguration)
    except Exception:
        eski = 1
    degerler = {i: [] for i in yuzeyler}
    try:
        for c in range(1, n_cfg + 1):
            mce.SetCurrentConfiguration(c)
            try:
                system.UpdateStatus()
            except Exception:
                pass
            for i in yuzeyler:
                degerler[i].append(float(LDE.GetSurfaceAt(i).SemiDiameter))
    finally:
        mce.SetCurrentConfiguration(eski)
    sonuc = {}
    for i in yuzeyler:
        v = degerler[i]
        if not v:
            continue
        otomatik = yeniden or _solve_adi(LDE.GetSurfaceAt(i).SemiDiameterCell) != 'Fixed'
        if otomatik or max(v) - min(v) > 1e-9 * max(1.0, abs(max(v))):
            sonuc[i] = max(v)
    return sonuc


def _yari_cap_ata(system, yari_cap, Z=None):
    """Yari caplari fixed yazar. OpticStudio'da aperturu 'None' olan ve dummy olmayan bir yuzeyin yari capi
    Automatic'ten Fixed'e cevrilince aperturu kendiliginden Floating Aperture olur (yardim: Floating Aperture).
    Makro zincirinde (prepare makrosu -> U) olan budur ve Vignetting Plot isinlari yalnizca apertur ile keser;
    API'de bu yan etki garanti olmadigi icin ayni kural burada acikca uygulanir.
    Donen: Floating Aperture verilen yuzeyler."""
    LDE = system.LDE
    floating = []
    for i, v in sorted(yari_cap.items()):
        srf = LDE.GetSurfaceAt(i)
        try:
            srf.SemiDiameterCell.MakeSolveFixed()
        except Exception:
            pass
        srf.SemiDiameter = float(v)
        if Z is None:
            continue
        try:
            ap = srf.ApertureData
            if zc.ad(ap.CurrentType) not in ('None', 'None_'):
                continue
            onceki = str(LDE.GetSurfaceAt(i - 1).Material).strip().upper()
            bu = str(srf.Material).strip().upper()
            if onceki == bu:                      # ayni ortam iki tarafta: dummy yuzey -> apertur verilmez
                continue
            tip = Z.Editors.LDE.SurfaceApertureTypes.FloatingAperture
            ap.ChangeApertureTypeSettings(ap.CreateApertureTypeSettings(tip))
            floating.append(i)
        except Exception:
            pass
    return floating


def _apertur_adi(srf):
    try:
        return zc.ad(srf.ApertureData.CurrentType).replace('Aperture', '').replace('None_', 'None') or '?'
    except Exception:
        return '?'


def _tek_config_kopya(app, nominal, c, kopya, yari_cap=None, Z=None):
    """yari_cap: {yuzey: deger}; tek config'e indirdikten sonra bu yari caplar fixed olarak yazilir.
    Donen: Floating Aperture verilen yuzeyler."""
    floating = []
    with SistemAc(app, nominal) as s:
        mce = s.MCE
        mce.SetCurrentConfiguration(c)
        mce.MakeSingleConfiguration()
        while int(mce.NumberOfOperands) > 1:
            mce.RemoveOperandAt(int(mce.NumberOfOperands))
        if int(mce.NumberOfOperands) == 1:
            try:
                tip = zc.ad(mce.GetOperandAt(1).Type)
            except Exception:
                tip = ''
            if tip not in ('', 'MOFF', 'OFF'):
                mce.RemoveOperandAt(1)
        if int(mce.NumberOfConfigurations) != 1:
            raise NarcissusHata('Config %d tek config\'e indirilemedi.' % c)
        if yari_cap:
            floating = _yari_cap_ata(s, yari_cap, Z)
        s.SaveAs(kopya)
    return floating


def config_hazirla(app, nominal, n_cfg, configler, yenile=False, yaz=print):
    """Her config icin (lens_yolu, klasor) dondurur.
    Tek config'li lens: lensin kendisi ve klasoru (eski davranis).
    Multi-config: NARCISSUS/Config_c/<kok>_Cc.zmx kopyasi gerekirse olusturulur."""
    kok_klasor = os.path.dirname(nominal)
    if n_cfg == 1:
        return {1: (nominal, kok_klasor)}
    kok = os.path.splitext(os.path.basename(nominal))[0]
    hazir = {}
    for c in configler:
        klasor = zc.klasor_olustur(os.path.join(kok_klasor, CIKTI_KLASOR, 'Config_%d' % c))
        kopya = os.path.join(klasor, '%s_C%d.zmx' % (kok, c))
        ghost = ghost_var_mi(klasor)
        var = os.path.isfile(kopya)
        eski = var and os.path.getmtime(nominal) > os.path.getmtime(kopya)
        if not var or (not ghost and (yenile or eski)):
            _tek_config_kopya(app, nominal, c, kopya)
            yaz('Config %d: tek config\'lik kopya yazildi -> %s' % (c, kopya))
        elif eski:
            yaz('UYARI: Config %d: nominal dosya, kopyadan ve ghost dosyalarindan daha yeni. Tasarim '
                'degistiyse Config_%d klasorunu silip scripti tekrar calistirin.' % (c, c))
        hazir[c] = (kopya, klasor)
    return hazir


def eksik_talimati(eksikler, hazir):
    satirlar = ['', 'Ghost dosyasi olmayan configler: %s' % ', '.join(str(c) for c in eksikler),
                'Her biri icin:',
                '  1. Asagidaki dosyayi OpticStudio\'da acin.',
                '  2. Analyze > ... > Ghost Focus Generator: tek yansima (single bounce), yuzey 2\'den,',
                '     "Save Files" acik. Dosyalar kopyanin klasorune kaydedilir.',
                '  3. Scripti tekrar calistirin.']
    satirlar += ['     Config %d: %s' % (c, hazir[c][0]) for c in eksikler]
    return satirlar


def sicaklik_coz(deger, i, system, ad_):
    """Sicaklik ayari: sayi [K] (tum configler), liste (config basina, secilen config
    sirasiyla) ya da 'MCE' (config'in sistem sicakligi, Celsius -> K)."""
    if isinstance(deger, str):
        if deger.upper() != 'MCE':
            raise NarcissusHata('%s sicakligi icin gecersiz ayar: %r' % (ad_, deger))
        return float(system.SystemData.Environment.Temperature) + 273.15
    if isinstance(deger, (list, tuple, np.ndarray)):
        if i >= len(deger):
            raise NarcissusHata('%s sicaklik listesi secilen config sayisindan kisa.' % ad_)
        return float(deger[i])
    return float(deger)


# =============================================================================
# TASARIM HAZIRLIGI (Narcissus.zpl'in istedigi bicime getirme)
# =============================================================================
# Makaledeki kosullar: tasarim dedektorden ortama (ters), STOP = yuzey 1,
# coordinate break ve dummy yuzey yok, donel simetrik, tek config, kaplamalar
# atanmis. Asagidaki islemler TEK CONFIG'LIK KOPYADA yapilir; orijinale dokunulmaz.

def _hava(mat):
    return str(mat).strip().upper() in ('', 'AIR')


def _ayna(mat):
    return str(mat).strip().upper() == 'MIRROR'


def dummy_mi(mat_onceki, mat):
    """Narcissus.zpl'deki dummy tanimi: yuzeyin iki tarafi da hava
    (once gelen yuzey hava ya da ayna, bu yuzey hava)."""
    return (_hava(mat_onceki) or _ayna(mat_onceki)) and _hava(mat) and not _ayna(mat)


def _solve_adi(cell):
    try:
        return zc.ad(cell.Solve)
    except Exception:
        return 'Fixed'


def solve_sabitle(system):
    """Radius / thickness / conic / material solve ve pickup'larini (degerleri koruyarak)
    fixed yapar; yari caplari da fixed yapar. Yuzey silinince bozulacak pickup kalmaz,
    yari caplar ghost dosyalarina nominal degerleriyle gecer."""
    n = 0
    for i in range(0, nsur(system) + 1):
        srf = system.LDE.GetSurfaceAt(i)
        for ad_ in ('RadiusCell', 'ThicknessCell', 'ConicCell', 'MaterialCell', 'SemiDiameterCell'):
            try:
                cell = getattr(srf, ad_)
            except Exception:
                continue
            if _solve_adi(cell) not in ('Fixed', 'Variable') or ad_ == 'SemiDiameterCell':
                try:
                    if cell.MakeSolveFixed():
                        n += 1
                except Exception:
                    pass
    return n


def _cb_parametreleri(srf, Z):
    col = Z.Editors.LDE.SurfaceColumn
    deger = []
    for k in range(1, 6):   # Par1..Par5: decenter X, decenter Y, tilt X, tilt Y, tilt Z
        try:
            deger.append(float(srf.GetSurfaceCell(getattr(col, 'Par%d' % k)).DoubleValue))
        except Exception:
            deger.append(0.0)
    return deger


def _tilt_decenter_var(srf):
    try:
        td = srf.TiltDecenterData
    except Exception:
        return False
    for ad_ in ('BeforeSurfaceDecenterX', 'BeforeSurfaceDecenterY', 'BeforeSurfaceTiltX', 'BeforeSurfaceTiltY',
                'BeforeSurfaceTiltZ', 'AfterSurfaceDecenterX', 'AfterSurfaceDecenterY', 'AfterSurfaceTiltX',
                'AfterSurfaceTiltY', 'AfterSurfaceTiltZ'):
        try:
            if abs(float(getattr(td, ad_))) > 1e-12:
                return True
        except Exception:
            pass
    return False


ASIMETRIK_TIPLER = ('TOROID', 'BICONIC', 'XY', 'ZERNIKE', 'FREEFORM', 'TILTED', 'IRREGULAR', 'GRID', 'CYLINDER',
                    'ANAMORPH', 'CHEBYSHEV', 'SUPERCONIC', 'QTYPE')


def _kalinlik_ekle(system, i, ek):
    srf = system.LDE.GetSurfaceAt(i)
    srf.Thickness = float(srf.Thickness) + ek


def _yuzey_adi(srf, i):
    yorum = str(srf.Comment).strip()
    return 'S%d %s%s' % (i, str(srf.Material).strip() or 'hava', (' "%s"' % yorum) if yorum else '')


def _indis(system, Z, i):
    """Yuzey i'den sonraki ortamin birincil dalga boyundaki kirilma indisi (INDX). Hava = 1."""
    if not str(system.LDE.GetSurfaceAt(i).Material).strip():
        return 1.0
    n = float(operand(system, Z, 'INDX', i, primary_wave(system)))
    if not (math.isfinite(n) and n > 0):
        raise NarcissusHata('Yuzey %d malzemesinin (%s) kirilma indisi okunamadi.'
                            % (i, str(system.LDE.GetSurfaceAt(i).Material).strip()))
    return n


def _duz_mu(srf):
    try:
        r = float(srf.Radius)
    except Exception:
        return True
    return r == 0 or not math.isfinite(r) or abs(r) > 1e10


def _silinen_mesafe(system, Z, hedef, ilk, son, esdeger_hava):
    """S(ilk)..S(son) silinip kalinliklari 'hedef' yuzeyine eklenecek. Donen: (eklenecek kalinlik, aciklama,
    uyarilar). esdeger_hava: her ortam kalinligi indisine bolunur ve hedef ortamin indisiyle carpilir
    (t_es = n_hedef * sum t_i / n_i). Duz plaka icin bu paraksiyel olarak tam esdegerdir: sonraki yuzeylere
    isinlar ayni yukseklik ve aciyla gelir, odak ve WFNO degismez (fiziksel boy kisalir).
    Hedef yuzeyin kendi kalinligi de toplama katilmaz; o zaten hedef ortamindadir."""
    LDE = system.LDE
    geo = sum(float(LDE.GetSurfaceAt(i).Thickness) for i in range(ilk, son + 1))
    uyari = []
    camli = [i for i in range(ilk, son + 1) if str(LDE.GetSurfaceAt(i).Material).strip()]
    # Gucu olan (egrilikli) bir cam yuzeyi silinirse hicbir kalinlik onu telafi edemez
    for i in range(ilk, son + 1):
        srf = LDE.GetSurfaceAt(i)
        cam_kom = bool(str(srf.Material).strip()) or (i - 1 in camli)
        if cam_kom and not _duz_mu(srf):
            uyari.append('UYARI: silinen S%d egrilikli (R = %g): optik gucu olan eleman silindi, birinci derece '
                         'ozellikler (odak, WFNO) korunamaz.' % (i, float(srf.Radius)))
    if not esdeger_hava:
        return geo, 'geometrik mesafe korundu', uyari
    n_h = _indis(system, Z, hedef)
    es = n_h * sum(float(LDE.GetSurfaceAt(i).Thickness) / _indis(system, Z, i) for i in range(ilk, son + 1))
    return es, ('esdeger hava kalinligi t/n: %.4f (geometrik toplam %.4f); odak ve WFNO korunur'
                % (es, geo)), uyari


def hazirla(system, Z, kaplama_ata=None, yaz=print, ded_son=0, esdeger_hava=True):
    """Sistemi Narcissus analizine hazirlar (yerinde). Donen: yapilanlarin listesi.
    ded_son: dedektor tarafinin (dewar penceresi, filtre vb.) son yuzeyi, LDE numarasi.
    Stop'tan sonra kalan S(stop+1)..S(ded_son) de silinir, kalinliklari stop'a eklenir.
    0: yalnizca stop'tan onceki yuzeyler silinir.
    esdeger_hava: silinen yuzeylerin kalinliklari t/n (esdeger hava) olarak eklenir; boylece camlarin
    (pencere, filtre) silinmesi sistemi defokus etmez, WFNO korunur. False: geometrik toplam (boy korunur).
    Duzeltilemeyen durumda NarcissusHata verir."""
    LDE = system.LDE
    islem = []
    if int(system.MCE.NumberOfConfigurations) != 1:
        raise NarcissusHata('Hazirlik tek config\'lik sistemde yapilir.')

    n_fix = solve_sabitle(system)
    islem.append('Solve/pickup\'lar ve yari caplar fixed yapildi (%d hucre).' % n_fix)

    # 1) Durak = yuzey 1: dedektor ile soguk durak arasindaki yuzeyler silinir
    t0 = float(LDE.GetSurfaceAt(0).Thickness)
    if not math.isfinite(t0) or abs(t0) > 1e9:
        raise NarcissusHata('Obje sonsuzda: tasarim dedektorden ortama (ters) degil gibi. Obje = dedektor olmali.')
    stop = int(LDE.StopSurface)
    if stop < 1:
        raise NarcissusHata('Stop yuzeyi bulunamadi.')
    ded_son = int(ded_son or 0)
    if ded_son > stop:
        if ded_son >= nsur(system) - 1:
            raise NarcissusHata('Dedektor tarafinin son yuzeyi (S%d) gecersiz: sistemde %d yuzey var.'
                                % (ded_son, nsur(system) + 1))
        ek, nasil, uyari = _silinen_mesafe(system, Z, stop, stop + 1, ded_son, esdeger_hava)
        silinen = [_yuzey_adi(LDE.GetSurfaceAt(i), i) for i in range(stop + 1, ded_son + 1)]
        LDE.RemoveSurfacesAt(stop + 1, ded_son - stop)
        _kalinlik_ekle(system, stop, ek)
        islem.append('Durak ile dedektor tarafinin son yuzeyi arasindaki %d yuzey silindi (%s); durak yuzeyine '
                     '%.4f eklendi (%s).' % (ded_son - stop, ', '.join(silinen), ek, nasil))
        islem.extend(uyari)
    if stop > 1:
        ek, nasil, uyari = _silinen_mesafe(system, Z, 0, 1, stop - 1, esdeger_hava)
        silinen = [_yuzey_adi(LDE.GetSurfaceAt(i), i) for i in range(1, stop)]
        LDE.RemoveSurfacesAt(1, stop - 1)
        LDE.GetSurfaceAt(0).Thickness = t0 + ek
        islem.append('Dedektor ile soguk durak arasindaki %d yuzey silindi (%s). Obje kalinligi %.4f -> %.4f '
                     '(%s).' % (stop - 1, ', '.join(silinen), t0, t0 + ek, nasil))
        islem.extend(uyari)
        if int(LDE.StopSurface) != 1:
            raise NarcissusHata('Silme sonrasi stop yuzeyi 1 olmadi (stop = %d).' % int(LDE.StopSurface))

    # 1b) Ignore edilmis yuzeyler (makrodaki SPRO(m,16)): silinir, kalinliklari eklenmez
    i = 2
    while i < nsur(system):
        try:
            yok_say = bool(LDE.GetSurfaceAt(i).TypeData.IgnoreSurface)
        except Exception:
            yok_say = False
        if yok_say:
            islem.append('Ignore edilmis yuzey silindi: %s.' % _yuzey_adi(LDE.GetSurfaceAt(i), i))
            LDE.RemoveSurfaceAt(i)
            continue
        i += 1

    # 2) Coordinate break'ler: degerleri sifirsa silinir, degilse donel simetri yok -> hata
    cb_tip = Z.Editors.LDE.SurfaceType.CoordinateBreak
    i = 1
    while i < nsur(system):
        srf = LDE.GetSurfaceAt(i)
        if srf.Type == cb_tip:
            p = _cb_parametreleri(srf, Z)
            if any(abs(v) > 1e-12 for v in p):
                raise NarcissusHata('Yuzey %d coordinate break tilt/decenter iceriyor (%s): tasarim donel simetrik '
                                    'degil, silinemez.' % (i, ', '.join('%g' % v for v in p)))
            t = float(srf.Thickness)
            if i == 1:
                raise NarcissusHata('Yuzey 1 (stop) coordinate break olamaz.')
            _kalinlik_ekle(system, i - 1, t)
            LDE.RemoveSurfaceAt(i)
            islem.append('Etkisiz coordinate break silindi (eski yuzey %d, kalinligi %.4f onceki yuzeye eklendi).'
                         % (i, t))
            continue
        if _tilt_decenter_var(srf):
            raise NarcissusHata('Yuzey %d\'de tilt/decenter var: tasarim donel simetrik degil.' % i)
        i += 1

    # 3) Dummy yuzeyler (iki tarafi hava): kalinlik onceki yuzeye eklenir, yuzey silinir.
    #    Makrodaki aralik: FOR k, 2, nsurf-3 -> silinebilen yuzey k+1 = 3 .. goruntu-2
    #    (stop'tan hemen sonraki S2 ve goruntudan onceki son yuzey silinmez).
    i = 3
    while i <= nsur(system) - 2:
        srf = LDE.GetSurfaceAt(i)
        if dummy_mi(LDE.GetSurfaceAt(i - 1).Material, srf.Material):
            t = float(srf.Thickness)
            yorum = str(srf.Comment).strip()
            _kalinlik_ekle(system, i - 1, t)
            LDE.RemoveSurfaceAt(i)
            islem.append('Dummy yuzey silindi (eski yuzey %d%s, kalinligi %.4f onceki yuzeye eklendi).'
                         % (i, (' "%s"' % yorum) if yorum else '', t))
            continue
        i += 1

    # 4) Donel simetri: asimetrik yuzey tipleri
    for i in range(1, nsur(system)):
        tip = str(LDE.GetSurfaceAt(i).TypeName).upper().replace(' ', '')
        if any(a in tip for a in ASIMETRIK_TIPLER):
            islem.append('UYARI: yuzey %d tipi "%s" donel simetrik olmayabilir.' % (i, LDE.GetSurfaceAt(i).TypeName))

    # 5) Kaplamalar
    kaplamasiz = [i for i in range(2, nsur(system)) if not str(LDE.GetSurfaceAt(i).Coating).strip()]
    if kaplamasiz and kaplama_ata:
        for i in kaplamasiz:
            LDE.GetSurfaceAt(i).Coating = kaplama_ata
        islem.append('Kaplamasiz yuzeylere "%s" atandi: %s' % (kaplama_ata, ', '.join('S%d' % i for i in kaplamasiz)))
    elif kaplamasiz:
        islem.append('UYARI: kaplamasiz yuzeyler (ciplak Fresnel gecirgenligi): %s'
                     % ', '.join('S%d' % i for i in kaplamasiz))

    try:
        ft = zc.ad(system.SystemData.Fields.GetFieldType())
        if 'Angle' in ft:
            islem.append('UYARI: alan tipi "%s". Ters tasarimda alan genelde obje (dedektor) yuksekligidir.' % ft)
    except Exception:
        pass
    islem.append('Hazir sistem: %d yuzey (goruntu = %d), ghost yuzeyleri 2..%d.'
                 % (nsur(system) + 1, nsur(system), nsur(system) - 1))
    for s in islem:
        yaz('  ' + s)
    return islem


# =============================================================================
# GHOST DOSYALARI (Ghost Focus Generator karsiligi: tek yansima)
# =============================================================================
def ghost_temizle(klasor):
    """Klasordeki GHsss000/GHsssttt ghost dosyalarini siler (yalnizca bu ad kalibindakiler)."""
    for a in os.listdir(klasor):
        if GHOST_RE.match(a):
            os.remove(os.path.join(klasor, a))


def _hucre_sabitle(srf, *adlar):
    for ad_ in adlar:
        try:
            getattr(srf, ad_).MakeSolveFixed()
        except Exception:
            pass


def tek_yansima_kur(LDE, s, mats, kalin):
    """Yerinde: yuzey s'de yansiyan tek yansimali (single bounce) ghost sistemi.
    mats[k], kalin[k]: hazir sistemin yuzey k malzemesi ve kalinligi (k = 0..s).
      * s'den sonraki yuzeyler silinir (goruntu kalir),
      * Ss MIRROR olur, kalinligi -t(s-1),
      * Ss-1 .. S1 ters sirayla kopyalanir; Sk kopyasinin malzemesi S(k-1)'in malzemesi
        (donus yonunde k'dan sonraki ortam), kalinligi -t(k-1). S1 kopyasinin kalinligi
        -t0: goruntu = dedektor duzlemi.
    Sonuc: 2s yuzey (goruntu = 2s)."""
    fazla = int(LDE.NumberOfSurfaces) - 2 - s
    if fazla > 0:
        LDE.RemoveSurfacesAt(s + 1, fazla)
    poz = s + 1                                  # goruntu yuzeyinin yeri; kopyalar onun onune eklenir
    for k in range(s - 1, 0, -1):
        kaynak = LDE.GetSurfaceAt(k)
        r_kaynak = float(kaynak.Radius)
        once = int(LDE.NumberOfSurfaces)
        LDE.CopySurfaces(k, 1, poz)
        yeni = LDE.GetSurfaceAt(poz)
        ayni = (r_kaynak == float(yeni.Radius)) or (abs(r_kaynak - float(yeni.Radius)) <= 1e-9 * max(1.0, abs(r_kaynak)))
        if int(LDE.NumberOfSurfaces) != once + 1 or not ayni:
            raise NarcissusHata('Yuzey %d kopyalanamadi (CopySurfaces beklenen yere eklemedi).' % k)
        _hucre_sabitle(yeni, 'ThicknessCell', 'MaterialCell')
        yeni.Material = mats[k - 1]
        yeni.Thickness = -kalin[k - 1]
        poz += 1
    ayna = LDE.GetSurfaceAt(s)
    _hucre_sabitle(ayna, 'ThicknessCell', 'MaterialCell')
    ayna.Material = 'MIRROR'
    ayna.Thickness = -kalin[s - 1]
    n = int(LDE.NumberOfSurfaces) - 1
    if n != 2 * s or not _ayna(LDE.GetSurfaceAt(s).Material):
        raise NarcissusHata('Ghost sistemi beklenen yapida degil (yuzey %d: goruntu %d, beklenen %d).' % (s, n, 2 * s))
    return ayna


def hazirla_makro(system, Z, last=0, yaz=print):
    """narcissus_prepare_v2.ZPL'in birebir karsiligi (config secimi ve 'Set maximum diameter' disinda;
    onlar otomatik_hazirla'da, tek config'e indirilmeden once yapilir). Sira ve donguler makrodaki gibidir:
      DELETEMFO ALL, REMOVEVARIABLES
      label is_stop_1      : stop yuzey 1 degilse durur ("Make the first surface aperture STOP!")
      label ignored_surfaces: m = 2..nsurf-1 icin CF, TF (egrilik, kalinlik fixed); ignore edilmisse silinir
      label detector       : i = 2..last icin thickness_counter += THIC(2)/INDX(2); DELETE 2;
                             sonra SURP 1, THIC, thickness_counter + THIC(1)
      label delete_dummy   : k = 2..nsurf-3; k ve k+1'in malzemesi bossa THIC(k) += THIC(k+1), DELETE k+1
    'last' makrodaki gibi orijinal (ignore silinmeden onceki) yuzey numarasidir."""
    LDE = system.LDE
    islem = []
    if int(system.MCE.NumberOfConfigurations) != 1:
        raise NarcissusHata('Hazirlik tek config\'lik sistemde yapilir.')
    try:
        system.MFE.DeleteAllRows()
    except Exception:
        pass
    try:
        system.Tools.RemoveAllVariables()
    except Exception:
        pass

    # is_stop_1
    if int(LDE.StopSurface) != 1:
        raise NarcissusHata('Make the first surface aperture STOP! (stop = S%d)' % int(LDE.StopSurface))

    # ignored_surfaces (ZPL FOR dongusu, icerde m degistirilerek)
    nsurf = nsur(system)
    counter = 0
    m = 2
    while m <= nsurf - 1:
        if m <= nsur(system) - 1:
            srf = LDE.GetSurfaceAt(m)
            for ad_ in ('RadiusCell', 'ThicknessCell'):
                try:
                    getattr(srf, ad_).MakeSolveFixed()
                except Exception:
                    pass
            try:
                yok_say = bool(srf.TypeData.IgnoreSurface)
            except Exception:
                yok_say = False
            if yok_say:
                islem.append('Ignore edilmis yuzey silindi: %s.' % _yuzey_adi(srf, m))
                LDE.RemoveSurfaceAt(m)
                m -= 1
                counter += 1
        if counter + m == nsurf - 1:
            m = nsurf - 1
        m += 1

    # detector
    last = int(last or 0)
    if last >= 2:
        if last >= nsur(system):
            raise NarcissusHata('Dedektor penceresinin son yuzeyi (S%d) gecersiz: sistemde %d yuzey var.'
                                % (last, nsur(system) + 1))
        thickness_counter = 0.0
        silinen = []
        for _i in range(2, last + 1):
            thickness_counter += float(LDE.GetSurfaceAt(2).Thickness) / _indis(system, Z, 2)
            silinen.append(_yuzey_adi(LDE.GetSurfaceAt(2), _i))
            LDE.RemoveSurfaceAt(2)
        t1 = float(LDE.GetSurfaceAt(1).Thickness)
        LDE.GetSurfaceAt(1).Thickness = thickness_counter + t1
        islem.append('Dedektor penceresi silindi (%s); S1 kalinligi %.4f -> %.4f (sum THIC/INDX).'
                     % (', '.join(silinen), t1, thickness_counter + t1))
    else:
        islem.append('No window')

    # delete_dummy
    nsurf = nsur(system)
    counter = 0
    k = 2
    while k <= nsurf - 3:
        if k + 1 <= nsur(system) - 1:
            g1 = str(LDE.GetSurfaceAt(k).Material).strip()
            g2 = str(LDE.GetSurfaceAt(k + 1).Material).strip()
            if g1 == '' and g2 == '':
                t = float(LDE.GetSurfaceAt(k + 1).Thickness)
                islem.append('Dummy yuzey silindi: %s (kalinligi %.4f S%d\'ye eklendi).'
                             % (_yuzey_adi(LDE.GetSurfaceAt(k + 1), k + 1), t, k))
                _kalinlik_ekle(system, k, t)
                LDE.RemoveSurfaceAt(k + 1)
                k -= 1
                counter += 1
        if counter + k == nsurf - 3:
            k = nsurf - 3
        k += 1
    return islem


def ghost_uret(app, Z, hazir_yol, klasor, kaplama='I.99', apertur=True, yaz=print):
    """Hazir sistemden tek yansimali ghost dosyalari uretir: yuzey s = 2 .. goruntu-1 icin
      1. tek_yansima_kur: Ss ayna, donus yolunda S(s-1)..S1 kopyalari, goruntu = dedektor duzlemi
         (Ghost Focus Generator'in single bounce dosyasiyla ayni yapi),
      2. yansitan yuzeye ghost reflector kaplamasi (makaledeki ayar: I.99 -> %1 yansitma) verilir,
      3. istenirse yari caplar (nominal degerler) dairesel aperture cevrilir; donus yolundaki
         soguk durak ve lens caplari soguk donusu sinirlar (goruntu yuzeyi sinirlamaz),
      4. GHsss000.zmx olarak kaydedilir (Ghost Focus Generator'in ad kalibi)."""
    ghost_temizle(klasor)
    with SistemAc(app, hazir_yol) as s0:
        n_sur = nsur(s0)
        mats = [str(s0.LDE.GetSurfaceAt(k).Material).strip() for k in range(n_sur + 1)]
        kalin = [float(s0.LDE.GetSurfaceAt(k).Thickness) for k in range(n_sur + 1)]
    yuzeyler = list(range(2, n_sur))
    for s in yuzeyler:
        hedef = os.path.join(klasor, 'GH%03d000.zmx' % s)
        with SistemAc(app, hazir_yol) as g:
            LDE = g.LDE
            ayna = tek_yansima_kur(LDE, s, mats, kalin)
            if kaplama:                         # bos: yuzeyin tasarimdaki kaplamasi kalir
                ayna.Coating = kaplama
            if apertur:
                img = LDE.GetSurfaceAt(nsur(g))
                _hucre_sabitle(img, 'SemiDiameterCell')
                img.SemiDiameter = 1.0e4      # goruntu yuzeyi isinlari kesmesin
                LDE.RunTool_ConvertSemiDiametersToCircularApertures()
            g.SaveAs(hedef)
    yaz('  %d ghost dosyasi uretildi (yuzey 2..%d, yansitici kaplama %s%s).'
        % (len(yuzeyler), n_sur - 1, kaplama or 'tasarimdaki', ', dairesel aperturler' if apertur else ''))
    return yuzeyler


def otomatik_hazirla(app, Z, nominal, n_cfg, configler, ayar, yaz=print):
    """Her config icin: tek config'lik kopya -> hazirlik -> ghost dosyalari.
    Donen: {c: (hazir_lens, klasor, hazirlik_satirlari)} ve hatalar [(c, mesaj)]."""
    kok = os.path.splitext(os.path.basename(nominal))[0]
    hazir, hatalar = {}, []
    # Makrodaki 'Set maximum diameter': yari caplar tum configlerin en buyugu (yalnizca analiz edilenler degil)
    yeniden = bool(ayar.get('yariCapYeniden', True))
    with SistemAc(app, nominal) as s:
        yari_cap = maks_yari_caplar(s, Z, yeniden)
    if yari_cap:
        yaz('Yari caplar %s, %d configin en buyuguyle sabitlendi: %s' % (
            'isin demetinden yeniden hesaplanip (CA)' if yeniden else 'otomatik/degisken olanlar', n_cfg,
            ', '.join('S%d=%.4f' % (i, v) for i, v in sorted(yari_cap.items()))))
    else:
        yaz('Yari caplar tasarimda fixed ve tum configlerde ayni: degistirilmedi.')
    for c in configler:
        klasor = zc.klasor_olustur(os.path.join(os.path.dirname(nominal), CIKTI_KLASOR, 'Config_%d' % c))
        tek = os.path.join(klasor, '%s_C%d.zmx' % (kok, c))
        narc = os.path.join(klasor, '%s_C%d_NARC.zmx' % (kok, c))
        yaz('\n--- Config %d: hazirlik ---' % c)
        try:
            floating = []
            if n_cfg > 1:
                floating = _tek_config_kopya(app, nominal, c, tek, yari_cap, Z)
            else:
                with SistemAc(app, nominal) as s:
                    if yari_cap:
                        floating = _yari_cap_ata(s, yari_cap, Z)
                    s.SaveAs(tek)
            if floating:
                yaz('Fixed yari capli yuzeylere Floating Aperture verildi (OpticStudio\'nun fix kurali): %s'
                    % ', '.join('S%d' % i for i in floating))
            with SistemAc(app, tek) as s:
                yaz('Apertur tipleri: %s' % ', '.join(
                    'S%d=%s' % (i, _apertur_adi(s.LDE.GetSurfaceAt(i))) for i in range(1, nsur(s))))
            with SistemAc(app, tek) as s:
                if ayar.get('hazirlik') == 'makro':
                    satirlar = hazirla_makro(s, Z, ayar.get('dedektorSonYuzey') or 0, yaz)
                else:
                    satirlar = hazirla(s, Z, ayar.get('kaplamaAta') or None, yaz, ayar.get('dedektorSonYuzey') or 0,
                                       bool(ayar.get('esdegerHava', True)))
                s.SaveAs(narc)
            ghost_uret(app, Z, narc, klasor, ayar.get('ghostKaplama', 'I.99'),
                       bool(ayar.get('aperturCevir', False)), yaz)
        except NarcissusHata as e:
            yaz('Config %d hazirlanamadi: %s' % (c, e))
            hatalar.append((c, str(e)))
            continue
        hazir[c] = (narc, klasor, satirlar)
    return hazir, hatalar


# =============================================================================
# ORTAK AKIS: hazirlik + ghost + config basina analiz + PDF rapor
# =============================================================================
def calistir(app, Z, TheSystem, ayar, analizler, yaz=print):
    """analizler: [(ad, analiz, baslik, yontem, pdf_adi), ...]
       analiz(sistem, T_govde, T_dedektor, T_ortam, cikti_klasoru) -> sonuc sozlugu.
    ayar['ghostKaynagi']:
       'otomatik' : her config icin tek config'lik kopya, tasarim hazirligi ve ghost dosyalari
                    kodla uretilir (varsayilan).
       'mevcut'   : Ghost Focus Generator ile elle uretilmis dosyalar kullanilir (hazirlik yapilmaz;
                    tek config'te lens klasoru, multi-config'te NARCISSUS/Config_c).
    Donen: {ad: pdf_yolu ya da None}."""
    nominal = str(TheSystem.SystemFile)
    if not nominal or not os.path.isfile(nominal):
        zc.hata_cik('Lens dosyasi kayitli degil. Once dosyayi kaydedin.')
    n_cfg = int(TheSystem.MCE.NumberOfConfigurations)
    configler = config_listesi(n_cfg, ayar['configler'])
    kaynak = ayar.get('ghostKaynagi', 'otomatik')
    yaz('Lens: %s  (%d config, analiz edilecek: %s, ghost: %s)' % (nominal, n_cfg, configler, kaynak))

    hatalar, eksikler = [], []
    if kaynak == 'otomatik':
        hazir, hatalar = otomatik_hazirla(app, Z, nominal, n_cfg, configler, ayar, yaz)
    else:
        h0 = config_hazirla(app, nominal, n_cfg, configler, ayar.get('kopyalariYenile', False), yaz)
        hazir = {}
        for c in configler:
            if ghost_var_mi(h0[c][1]):
                hazir[c] = (h0[c][0], h0[c][1], [])
            else:
                eksikler.append(c)
        if eksikler:
            for satir in eksik_talimati(eksikler, h0):
                yaz(satir)

    sonuclar = {a[0]: [] for a in analizler}
    hata_ad = {a[0]: list(hatalar) for a in analizler}
    for i, c in enumerate(configler):
        if c not in hazir:
            continue
        lens_yol, klasor, hazirlik = hazir[c]
        ayni = kaynak != 'otomatik' and n_cfg == 1
        for ad_, analiz, _b, _y, _p in analizler:
            yaz('\n===== Config %d / %d : %s =====' % (c, n_cfg, ad_))
            ctx = contextlib.nullcontext(TheSystem) if ayni else SistemAc(app, lens_yol)
            try:
                with ctx as s:
                    h = sicaklik_coz(ayar['govde'], i, s, 'Govde')
                    d = sicaklik_coz(ayar['dedektor'], i, s, 'Dedektor')
                    a = sicaklik_coz(ayar['ortam'], i, s, 'Ortam')
                    r = analiz(s, h, d, a, klasor)
            except NarcissusHata as e:
                yaz('Config %d atlandi: %s' % (c, e))
                hata_ad[ad_].append((c, str(e)))
                continue
            r['config'] = c
            r['hazirlik'] = hazirlik
            sonuclar[ad_].append(r)

    pdfler = {}
    kok = zc.klasor_olustur(os.path.join(os.path.dirname(nominal), CIKTI_KLASOR))
    for ad_, _a, baslik, yontem, pdf_adi in analizler:
        if not sonuclar[ad_]:
            yaz('\n%s: analiz edilen config yok; PDF rapor yazilmadi.' % ad_)
            pdfler[ad_] = None
            continue
        ek = ['Ghost dosyalari: %s.' % ('kodla uretildi (tek yansima, yansitici kaplama %s%s)'
                                         % (ayar.get('ghostKaplama', 'I.99') or 'tasarimdaki',
                                            ', yari caplar dairesel aperture cevrildi' if ayar.get('aperturCevir', False)
                                            else '') if kaynak == 'otomatik' else 'Ghost Focus Generator ile elle uretildi')]
        pdfler[ad_] = rapor_yaz(sonuclar[ad_], os.path.join(kok, pdf_adi), baslik, nominal, list(yontem) + ek,
                                eksikler, hata_ad[ad_])
    return pdfler


# =============================================================================
# PDF RAPOR
# =============================================================================
KONUM = [[0.14, 0.58, 0.72, 0.29], [0.14, 0.15, 0.72, 0.29]]


def _iki_grafik(baslik, ust, alt=None):
    fig = zc.new_a4_page()
    zc.add_page_title(fig, baslik)
    for p, ciz in enumerate((ust, alt)):
        if ciz is None:
            continue
        ax = fig.add_axes(KONUM[p])
        ax.tick_params(labelsize=9)
        ciz(ax)
        ax.grid(True, alpha=0.3)
        zc.place_legend(ax, 6)
    return fig


def _cizgi(fv, egriler, etiketler, baslik, xl, yl='NITD (K)', y_alt=None, pay=0.0001):
    """y_alt: eksenin alt siniri (None = egrilerin en kucugu); ust sinir = en buyuk + pay (makrodaki gibi)."""
    def ciz(ax):
        renk = zc.lines(len(egriler))
        for k, (y, e) in enumerate(zip(egriler, etiketler)):
            ax.plot(fv, y, '-', color=renk[k], lw=1.3, label=e)
        ax.set_title(baslik, fontsize=10)
        ax.set_xlabel(xl, fontsize=9)
        ax.set_ylabel(yl, fontsize=9)
        lo = float(np.min(egriler)) if y_alt is None else y_alt
        makro_eksen(ax, float(np.max(fv)), lo, float(np.max(egriler)) + pay)
        for t in ax.get_xticklabels():
            t.set_fontsize(7)
    return ciz


def _ozet_satiri(r):
    h, d, a = r['temps']
    j = int(np.argmax(r['nitd'].max(axis=1)))
    return '%6d %8.1f %8.1f %8.1f %11.4f %9.4f..%-8.4f  S%d (%.4f)' % (
        r['config'], h, d, a, r['off_axis'].max(), r['on_axis'].min(), r['on_axis'].max(),
        r['surfaces'][j], r['nitd'][j].max())


def rapor_yaz(sonuclar, pdf_yol, baslik, lens_yol, yontem_satirlari, eksikler=(), hatalar=()):
    """sonuclar: config basina sozluk listesi. Anahtarlar:
       config, temps (gövde, dedektör, ortam [K]), field_vals, field_label, surfaces,
       nitd [yuzey, alan], off_axis, on_axis, yni (dizi ya da None), i_ibar,
       fpa (harita, extent ya da None), notlar (satir listesi)."""
    sayfalar = []
    ozet = ['Lens: %s' % lens_yol, 'Tarih: %s' % zc.simdi(),
            'Analiz edilen configler: %s' % (', '.join(str(r['config']) for r in sonuclar) or '-')]
    if eksikler:
        ozet.append('Ghost dosyasi olmadigi icin atlanan configler: %s' % ', '.join(str(c) for c in eksikler))
    for c, m in hatalar:
        ozet.append('Config %s HATA: %s' % (c, m))
    ozet += ['', 'Sicakliklar K. NITD (K): off-axis ref. maksimum, on-axis ref. araligi, en buyuk katkili yuzey.', '',
             'Config  T_govde   T_ded.  T_ortam  NITD maks  on-axis aralik       en etkili yuzey',
             '-' * 86]
    ozet += [_ozet_satiri(r) for r in sonuclar]
    ozet += ['', 'YÖNTEM', ''] + list(yontem_satirlari)
    sayfalar.append(zc.text_page(baslik + ' - ÖZET', ozet, yazi_tipi='Courier New', punto=8))

    if len(sonuclar) > 1:
        etk = ['Config %d' % r['config'] for r in sonuclar]
        xl = sonuclar[0]['field_label']
        ayni_alan = all(len(r['field_vals']) == len(sonuclar[0]['field_vals']) for r in sonuclar)

        def toplam(anahtar, bas):
            def ciz(ax):
                renk = zc.lines(len(sonuclar))
                for k, r in enumerate(sonuclar):
                    ax.plot(r['field_vals'], r[anahtar], '-', color=renk[k], lw=1.3, label=etk[k])
                ax.set_title(bas, fontsize=10)
                ax.set_xlabel(xl, fontsize=9)
                ax.set_ylabel('NITD (K)', fontsize=9)
                uc_basamak(ax.yaxis)
            return ciz

        sayfalar.append(_iki_grafik('CONFIG KARŞILAŞTIRMASI',
                                    toplam('off_axis', 'Toplam NITD (off-axis ref.)'),
                                    toplam('on_axis', 'Toplam NITD (on-axis ref.)')))

        def bar(ax):
            yuzeyler = sorted(set(s for r in sonuclar for s in r['surfaces']))
            gen = 0.8 / len(sonuclar)
            renk = zc.lines(len(sonuclar))
            for k, r in enumerate(sonuclar):
                m = dict(zip(r['surfaces'], r['nitd'].max(axis=1)))
                x = np.arange(len(yuzeyler)) + (k - (len(sonuclar) - 1) / 2) * gen
                ax.bar(x, [m.get(s, 0.0) for s in yuzeyler], gen, color=renk[k], label=etk[k])
            ax.set_xticks(np.arange(len(yuzeyler)))
            ax.set_xticklabels(['S%d' % s for s in yuzeyler], fontsize=8)
            ax.set_title('Yüzey başına maksimum NITD katkısı', fontsize=10)
            ax.set_ylabel('NITD (K)', fontsize=9)
            uc_basamak(ax.yaxis)
        sayfalar.append(_iki_grafik('CONFIG KARŞILAŞTIRMASI', bar))
        if not ayni_alan:
            zc.uyari('Configlerin alan ornek sayilari farkli; karsilastirma grafiklerinde her egri kendi alan '
                     'degerleriyle cizildi.')

    for r in sonuclar:
        c = r['config']
        fv, xl, S = r['field_vals'], r['field_label'], r['surfaces']
        et = ['S%d' % s for s in S]
        on_s = r['nitd'][:, :1] - r['nitd']
        sayfalar.append(_iki_grafik(
            'CONFIG %d - YÜZEY KATKILARI' % c,
            _cizgi(fv, list(r['nitd']), et, 'Yüzey NITD katkıları (off-axis ref.)', xl, y_alt=0.0),
            _cizgi(fv, list(on_s), et, 'Yüzey NITD katkıları (on-axis ref.)', xl)))

        def fpa(ax, r=r):
            harita, extent = r['fpa']
            im = ax.imshow(harita, cmap='gray_r', origin='lower', extent=extent)
            uc_basamak(ax.figure.colorbar(im, ax=ax, label='NITD (K)').ax.yaxis)
            ax.set_title('FPA üzerinde NITD (on-axis ref.)', fontsize=10)
            ax.grid(False)
        sayfalar.append(_iki_grafik(
            'CONFIG %d - TOPLAM NITD' % c,
            _cizgi(fv, [r['off_axis'], r['on_axis']], ['off-axis ref.', 'on-axis ref.'], 'Toplam NITD', xl, pay=0.0),
            fpa))

        h, d, a = r['temps']
        tablo = ['Sıcaklıklar: gövde %.2f K, dedektör %.2f K, ortam %.2f K' % (h, d, a)]
        tablo += list(r.get('notlar', []))
        if r.get('hazirlik'):
            tablo += ['', 'Tasarım hazırlığı:'] + ['  ' + x for x in r['hazirlik']]
        tablo += ['', 'Yüzey   YNI          i/ibar     maks NITD (K)   merkez NITD (K)', '-' * 66]
        for j, s in enumerate(S):
            yni = '%11.6f' % r['yni'][j] if r.get('yni') is not None else '%11s' % '-'
            tablo.append('S%-5d %s %10.4f %15.6f %17.6f' % (s, yni, r['i_ibar'][j], r['nitd'][j].max(),
                                                              r['nitd'][j, 0]))
        tablo += ['', 'Toplam NITD (off-axis ref.) maks : %.6f K' % r['off_axis'].max(),
                  'Toplam NITD (on-axis ref.) aralık: %.6f .. %.6f K' % (r['on_axis'].min(), r['on_axis'].max())]
        if r.get('yni_text'):
            tablo += ['', 'YNI (OpticStudio YNI Contributions metni):'] + list(r['yni_text'])
        sayfalar.append(zc.text_page('CONFIG %d - TABLO' % c, tablo, yazi_tipi='Courier New', punto=8))

    ust = '%s  |  %s  |  %s' % (baslik, os.path.basename(lens_yol), datetime.datetime.now().strftime('%d.%m.%Y'))
    return zc.pdf_yaz(sayfalar, pdf_yol, ust)
