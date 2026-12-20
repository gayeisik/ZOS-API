"""NARCISSUS ORTAK MODULU (ZOS-API, Python)

Narcissus_Birebir.py ve Narcissus_Gelismis.py'nin ortak kullandigi kodlar:
  * ZOS-API yardimcilari: batch ray trace (polarizasyonlu / polarizasyonsuz),
    analiz metin ciktisi, merit operand degeri
  * Lens dosyasini ana sisteme dokunmadan ayri sistem olarak acma
  * Multi-config: her config icin tek config'lik kopya hazirlama ve ghost
    dosyalarinin config klasorlerinde aranmasi
  * Tum configlerin sonuclarini tek bir A4 PDF raporda toplama

MULTI-CONFIG AKISI
  ZOS-API'de Ghost Focus Generator yok; ghost dosyalarini OpticStudio'da elle
  uretmek gerekir. Ayrica ghost dosyalari MCE'deki operandlarla uyumlu degil
  (yuzey numaralari degisir), bu yuzden her config icin ayri ghost seti gerekir:

    <lens klasoru>/NARCISSUS/Config_1/<lens>_C1.zmx   <- tek config'lik kopya
                                     GH002000.zmx ...  <- bu kopyadan uretilen ghostlar
    <lens klasoru>/NARCISSUS/Config_2/<lens>_C2.zmx
                                     ...

  1. Script ilk calistiginda kopyalari olusturur ve ghost dosyasi olmayan
     configleri listeler.
  2. Her kopyayi OpticStudio'da acip Ghost Focus Generator'i (tek yansima,
     yuzey 2'den, "Save Files" acik) calistirirsiniz; dosyalar kopyanin
     klasorune kaydedilir.
  3. Script tekrar calistirilir; ghost dosyasi olan her config analiz edilir ve
     tek PDF rapor yazilir.

  Tek config'li lenslerde eskisi gibi: ghost dosyalari lens klasorunde aranir.
"""

import contextlib
import datetime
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
    """ZPL SVAL() gibi: bastaki sayisal kismi oku, okunamazsa 0 (C atof davranisi)."""
    m = re.match(r'\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?', s)
    return float(m.group(0)) if m else 0.0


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


def _tek_config_kopya(app, nominal, c, kopya):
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
        s.SaveAs(kopya)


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
# ORTAK AKIS: config basina analiz + PDF rapor
# =============================================================================
def calistir(app, TheSystem, ayar, analiz, baslik, yontem, pdf_adi):
    """analiz(sistem, T_govde, T_dedektor, T_ortam, cikti_klasoru) -> sonuc sozlugu.
    Kopyalari hazirlar, ghost dosyasi olan her config'i analiz eder, PDF rapor yazar.
    Donen: PDF yolu (analiz edilen config yoksa None)."""
    nominal = str(TheSystem.SystemFile)
    if not nominal or not os.path.isfile(nominal):
        zc.hata_cik('Lens dosyasi kayitli degil. Once dosyayi kaydedin.')
    n_cfg = int(TheSystem.MCE.NumberOfConfigurations)
    configler = config_listesi(n_cfg, ayar['configler'])
    print('Lens: %s  (%d config, analiz edilecek: %s)' % (nominal, n_cfg, configler))
    hazir = config_hazirla(app, nominal, n_cfg, configler, ayar.get('kopyalariYenile', False))

    sonuclar, eksikler, hatalar = [], [], []
    for i, c in enumerate(configler):
        lens_yol, klasor = hazir[c]
        if not ghost_var_mi(klasor):
            eksikler.append(c)
            continue
        print('\n===== Config %d / %d =====' % (c, n_cfg))
        ctx = contextlib.nullcontext(TheSystem) if n_cfg == 1 else SistemAc(app, lens_yol)
        try:
            with ctx as s:
                h = sicaklik_coz(ayar['govde'], i, s, 'Govde')
                d = sicaklik_coz(ayar['dedektor'], i, s, 'Dedektor')
                a = sicaklik_coz(ayar['ortam'], i, s, 'Ortam')
                r = analiz(s, h, d, a, klasor)
        except NarcissusHata as e:
            print('Config %d atlandi: %s' % (c, e))
            hatalar.append((c, str(e)))
            continue
        r['config'] = c
        sonuclar.append(r)

    if eksikler:
        for satir in eksik_talimati(eksikler, hazir):
            print(satir)
    if not sonuclar:
        print('\nAnaliz edilen config yok; PDF rapor yazilmadi.')
        return None
    pdf = os.path.join(zc.klasor_olustur(os.path.join(os.path.dirname(nominal), CIKTI_KLASOR)), pdf_adi)
    return rapor_yaz(sonuclar, pdf, baslik, nominal, yontem, eksikler, hatalar)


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


def _cizgi(fv, egriler, etiketler, baslik, xl, yl='NITD (K)'):
    def ciz(ax):
        renk = zc.lines(len(egriler))
        for k, (y, e) in enumerate(zip(egriler, etiketler)):
            ax.plot(fv, y, '-', color=renk[k], lw=1.3, label=e)
        ax.set_title(baslik, fontsize=10)
        ax.set_xlabel(xl, fontsize=9)
        ax.set_ylabel(yl, fontsize=9)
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
            _cizgi(fv, list(r['nitd']), et, 'Yüzey NITD katkıları (off-axis ref.)', xl),
            _cizgi(fv, list(on_s), et, 'Yüzey NITD katkıları (on-axis ref.)', xl)))

        def fpa(ax, r=r):
            harita, extent = r['fpa']
            im = ax.imshow(harita, cmap='gray_r', origin='lower', extent=extent)
            ax.figure.colorbar(im, ax=ax, label='NITD (K)')
            ax.set_title('FPA üzerinde NITD (on-axis ref.)', fontsize=10)
            ax.grid(False)
        sayfalar.append(_iki_grafik(
            'CONFIG %d - TOPLAM NITD' % c,
            _cizgi(fv, [r['off_axis'], r['on_axis']], ['off-axis ref.', 'on-axis ref.'], 'Toplam NITD', xl),
            fpa))

        h, d, a = r['temps']
        tablo = ['Sıcaklıklar: gövde %.2f K, dedektör %.2f K, ortam %.2f K' % (h, d, a)]
        tablo += list(r.get('notlar', []))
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
