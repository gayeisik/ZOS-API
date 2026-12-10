"""ZEMAX ÇIKTILARINI DOSYAYA ALMA DENEMESİ - ISO, CURVATURE, SAG TABLE (ZOS-API, Python)

NE YAPAR
  Ekran_Goruntusu_Deneme.py'nin bulduklarına göre ikinci deneme. Analiz
  pencereleri OpticStudio içinde sekme olarak açıldığı için ekran görüntüsü
  yerine Zemax'ın kendi dışa aktarma fonksiyonlarını dener:
    1. ISO Element Drawing: lensin ön yüzeyi + "singlet" (IsSingletLens),
       sonra ayarlardaki ExportISODrawingImage ve ExportISOXML ile dosyaya
       kaydetme. Fonksiyonların imzası (parametreleri) log'a yazılır.
    2. Curvature Cross Section: analizdeki ToFile fonksiyonu ile .png /
       .jpg / .bmp kaydetme.
    3. Sag Table: ayarları API'ye açık olmadığı için ayar dosyası (.cfg)
       ModifySettings ile düzenlenir. Yüzey ve adım anahtar kelimesinin adı
       bilinmediğinden aday adlar tek tek denenir; her denemede tablo
       hesaplanır ve metindeki "surface N" ile Y adımı kontrol edilir.
       Doğru adlar log'a "BULUNDU" olarak yazılır.
  Açık dosya değiştirilmez, kaydedilmez.

NASIL ÇALIŞTIRILIR
  1. OpticStudio'da lens dosyasını aç.
  2. Programming > Interactive Extension'a bas ("Waiting for connection").
  3. python Zemax_Disa_Aktarma_Deneme.py
  4. Lensin ÖN yüzeyini ve sag / curvature için asferik yüzeyi gir.
  5. "ZEMAX DISA AKTARMA DENEMESI" klasöründeki dosyaları ve log'u gönder.

ÇIKTILAR (lens dosyasının klasöründe "ZEMAX DISA AKTARMA DENEMESI" klasörüne)
  ISO_*.png/.jpg/.bmp/.xml, Curvature_*.png/.jpg/.bmp, SagTable_*.txt, deneme2_log.txt
"""

import os
import re
import traceback

import zos_common as zc

LOG = []


def log(*satirlar):
    for s in satirlar:
        print(s)
        LOG.append(str(s))


def imzalar(nesne, ad_):
    """.NET yansıması ile bir metodun bütün imzaları (dönüş tipi, parametreler)."""
    sonuc = []
    try:
        tip = nesne.GetType()
        tipler = [tip] + list(tip.GetInterfaces())
        for t in tipler:
            for m in t.GetMethods():
                if m.Name == ad_:
                    p = ', '.join('%s %s' % (q.ParameterType.Name, q.Name) for q in m.GetParameters())
                    sonuc.append('%s %s(%s)   [%s]' % (m.ReturnType.Name, ad_, p, t.Name))
    except Exception as e:
        sonuc.append('yansıma hata: %s' % e)
    return sorted(set(sonuc)) or ['bulunamadı']


def ozellik_listesi(nesne):
    try:
        return sorted(a for a in dir(nesne) if not a.startswith('_'))
    except Exception as e:
        return ['dir() hata: %s' % e]


def dosya_bilgisi(yol):
    return '%d bayt' % os.path.getsize(yol) if os.path.isfile(yol) else 'OLUŞMADI'


def ayar(analiz):
    s = analiz.GetSettings()
    return getattr(s, '__implementation__', s)


def metin_oku(yol):
    with open(yol, 'rb') as f:
        b = f.read()
    if b[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return b.decode('utf-16')
    try:
        return b.decode('utf-8')
    except UnicodeDecodeError:
        return b.decode('cp1254', errors='replace')


# =============================================================================
# 1) ISO ELEMENT DRAWING
# =============================================================================
def iso_dene(TheSystem, on_yuzey, klasor):
    log('', '=' * 70, 'ISO ELEMENT DRAWING  (ön yüzey %d, singlet)' % on_yuzey)
    an = TheSystem.Analyses.New_Analysis(zc.ZOSAPI.Analysis.AnalysisIDM.ISOElementDrawing)
    try:
        s = ayar(an)
        log('Ayar üyeleri: %s' % ozellik_listesi(s))
        for ad_ in ('ExportISODrawingImage', 'ExportISOXML', 'ModifySettings', 'LoadFrom'):
            for i in imzalar(s, ad_):
                log('  imza: %s' % i)
        s.Surface.SetSurfaceNumber(int(on_yuzey))
        try:
            s.IsSingletLens = True
            log('IsSingletLens = %s' % s.IsSingletLens)
        except Exception as e:
            log('IsSingletLens hata: %s' % e)
        an.ApplyAndWaitForCompletion()

        for uz in ('png', 'jpg', 'bmp'):
            yol = os.path.join(klasor, 'ISO_S%d.%s' % (on_yuzey, uz))
            for deneme in ((yol,), (yol, 1600, 1200), (yol, 1600, 1200, 1)):
                try:
                    r = s.ExportISODrawingImage(*deneme)
                    log('ExportISODrawingImage%s -> %s, dosya: %s' % (str(deneme[1:]) if len(deneme) > 1 else '',
                                                                       r, dosya_bilgisi(yol)))
                    break
                except Exception as e:
                    log('ExportISODrawingImage(%d parametre) hata: %s' % (len(deneme), str(e).splitlines()[0]))
        yol = os.path.join(klasor, 'ISO_S%d.xml' % on_yuzey)
        try:
            r = s.ExportISOXML(yol)
            log('ExportISOXML -> %s, dosya: %s' % (r, dosya_bilgisi(yol)))
        except Exception as e:
            log('ExportISOXML hata: %s' % str(e).splitlines()[0])
        tofile_dene(an, 'ISO_S%d_ToFile' % on_yuzey, klasor)
    finally:
        an.Close()


# =============================================================================
# 2) CURVATURE CROSS SECTION - ToFile
# =============================================================================
def tofile_dene(an, ad_, klasor):
    for i in imzalar(an, 'ToFile'):
        log('  imza: %s' % i)
    for uz in ('png', 'jpg', 'bmp', 'txt'):
        yol = os.path.join(klasor, '%s.%s' % (ad_, uz))
        for deneme in ((yol,), (yol, True), (yol, False)):
            try:
                r = an.ToFile(*deneme)
                log('ToFile%s .%s -> %s, dosya: %s' % ('' if len(deneme) == 1 else str(deneme[1:]), uz, r,
                                                        dosya_bilgisi(yol)))
                break
            except Exception as e:
                log('ToFile(%d parametre) .%s hata: %s' % (len(deneme), uz, str(e).splitlines()[0]))


def curvature_dene(TheSystem, yuzey, klasor):
    log('', '=' * 70, 'CURVATURE CROSS SECTION  (yüzey %d)' % yuzey)
    an = TheSystem.Analyses.New_Analysis(zc.ZOSAPI.Analysis.AnalysisIDM.SurfaceCurvatureCross)
    try:
        s = ayar(an)
        s.Surface.SetSurfaceNumber(int(yuzey))
        an.ApplyAndWaitForCompletion()
        res = an.GetResults()
        log('Veri serisi: %d, veri ızgarası: %d' % (res.NumberOfDataSeries, res.NumberOfDataGrids))
        for i in range(res.NumberOfDataSeries):
            ds = res.GetDataSeries(i)
            x, y = zc.seri_xy(ds)
            try:
                et = [str(e) for e in ds.SeriesLabels]
            except Exception:
                et = []
            log('  seri %d: "%s"  etiketler %s  nokta %d  sütun %d' % (i, ds.Description, et, x.size, y.shape[1]))
        tofile_dene(an, 'Curvature_S%d' % yuzey, klasor)
    finally:
        an.Close()


# =============================================================================
# 3) SAG TABLE - ModifySettings anahtar kelimeleri
# =============================================================================
ONEKLER = ['SAG', 'STB', 'STA', 'SGT', 'SAT', 'SAGT', 'SAGTAB', 'SAGTABLE', 'ST', 'SG', 'TAB', 'SLT']


def sag_calistir(TheSystem, klasor, degisiklikler, etiket):
    """Varsayılan ayar dosyasını alır, değişiklikleri yazar, tabloyu hesaplar.
    Dönüş: (ModifySettings sonuçları, tablodaki yüzey, Y adımı, metin dosyası)"""
    an = TheSystem.Analyses.New_Analysis(zc.ZOSAPI.Analysis.AnalysisIDM.SagTable)
    try:
        s = ayar(an)
        cfg = os.path.join(klasor, 'sag_%s.cfg' % etiket)
        s.SaveTo(cfg)
        donusler = [bool(s.ModifySettings(cfg, kw, str(v))) for kw, v in degisiklikler]
        s.LoadFrom(cfg)
        an.ApplyAndWaitForCompletion()
        txt = os.path.join(klasor, 'SagTable_%s.txt' % etiket)
        an.GetResults().GetTextFile(txt)
        metin = metin_oku(txt)
    finally:
        an.Close()
    m = re.search(r'Clear Semi-Diameter of surface\s+(\d+)', metin, re.IGNORECASE)
    yuzey = int(m.group(1)) if m else None
    ys = []
    for l in metin.splitlines():
        t = l.split()
        if len(t) >= 3:
            try:
                ys.append(float(t[0].replace(',', '.')))
            except ValueError:
                pass
    adim = round(ys[1] - ys[0], 6) if len(ys) > 1 else None
    return donusler, yuzey, adim, txt


def sag_dene(TheSystem, yuzey, klasor):
    log('', '=' * 70, 'SAG TABLE  (yüzey %d)' % yuzey)
    an = TheSystem.Analyses.New_Analysis(zc.ZOSAPI.Analysis.AnalysisIDM.SagTable)
    try:
        s = ayar(an)
        for i in imzalar(s, 'ModifySettings'):
            log('  imza: %s' % i)
        try:
            log('HasAnalysisSpecificSettings = %s' % an.HasAnalysisSpecificSettings)
        except Exception:
            pass
    finally:
        an.Close()

    _, y0, a0, _ = sag_calistir(TheSystem, klasor, [], 'varsayilan')
    log('Varsayılan: yüzey %s, adım %s' % (y0, a0))
    hedef_adim = 1.25 if a0 != 1.25 else 2.5

    yuzey_kw = None
    for on in ONEKLER:
        for son in ('_SURFACE', '_SURF', '_SURFACENUMBER'):
            kw = on + son
            try:
                d, y, a, _ = sag_calistir(TheSystem, klasor, [(kw, yuzey)], kw)
            except Exception as e:
                log('  %s: hata %s' % (kw, str(e).splitlines()[0]))
                continue
            log('  %-22s ModifySettings=%s  tablo yüzeyi=%s' % (kw, d[0], y))
            if y == yuzey and y != y0:
                yuzey_kw = kw
                log('  BULUNDU: yüzey anahtar kelimesi = %s' % kw)
                break
        if yuzey_kw:
            break
    if not yuzey_kw:
        log('Yüzey anahtar kelimesi bulunamadı.')
        return

    on = yuzey_kw.split('_')[0]
    for son in ('_STEP', '_STEPSIZE', '_STEP_SIZE', '_DELTA', '_SPACING', '_INC'):
        kw = on + son
        try:
            d, y, a, txt = sag_calistir(TheSystem, klasor, [(yuzey_kw, yuzey), (kw, hedef_adim)], kw)
        except Exception as e:
            log('  %s: hata %s' % (kw, str(e).splitlines()[0]))
            continue
        log('  %-22s ModifySettings=%s  adım=%s' % (kw, d[1], a))
        if a is not None and abs(a - hedef_adim) < 1e-6:
            log('  BULUNDU: adım anahtar kelimesi = %s  (tablo: %s)' % (kw, os.path.basename(txt)))
            return
    log('Adım anahtar kelimesi bulunamadı.')


def main():
    TheApplication = zc.baglan('extension', deneme_sayisi=3)
    TheSystem = TheApplication.PrimarySystem
    dosya = str(TheSystem.SystemFile)
    klasor = zc.klasor_olustur(os.path.join(os.path.dirname(dosya) or os.getcwd(),
                                            'ZEMAX DISA AKTARMA DENEMESI'))
    cevap = zc.inputdlg(['Lensin ÖN yüzeyi (ISO çizimi, singlet):', 'Asferik yüzey (sag ve curvature):'],
                        'Zemax dışa aktarma denemesi', ['25', '26'])
    if cevap is None:
        return
    on_yuzey, asf = int(cevap[0]), int(cevap[1])
    log('Dosya: %s' % dosya, 'Ön yüzey: %d, asferik yüzey: %d' % (on_yuzey, asf))

    for ad_, f, arg in (('ISO', iso_dene, on_yuzey), ('Curvature', curvature_dene, asf), ('SagTable', sag_dene, asf)):
        try:
            f(TheSystem, arg, klasor)
        except Exception:
            log('HATA (%s):' % ad_, traceback.format_exc())

    with open(os.path.join(klasor, 'deneme2_log.txt'), 'w', encoding='utf-8') as fp:
        fp.write('\n'.join(LOG))
    print('\nBitti. Çıktılar: %s' % klasor)
    zc.kapat(TheApplication)


if __name__ == '__main__':
    main()
