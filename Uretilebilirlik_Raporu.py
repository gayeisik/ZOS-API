"""ÜRETİLEBİLİRLİK RAPORU - LENS ÇİZİMLERİ, SAG TABLOSU, CURVATURE (ZOS-API, Python)

NE YAPAR
  Seçilen Zemax dosyasındaki her lens için üretim birimine gönderilecek
  A4 PDF raporu hazırlar:
    - ISO çizimi (her lens): kesit, clear ve mekanik çaplar, merkez ve kenar
      kalınlık, yüzey sag'ları; altında yüzey verileri tablosu (R, konik,
      asferik katsayılar, malzeme)
    - Sag tablosu (yalnızca asferik / Binary 2 yüzeyler): Zemax "Sag Table"
      analizinin metin çıktısı (Minimum Volume Removal, BFS değerleri ve
      Y - Sag - BFS Sag tablosu)
    - Curvature cross section (yalnızca asferik / Binary 2 yüzeyler):
      tangential ve sagittal curvature grafikleri
  DOE (Binary 2 faz) zone tablosu rapora konmaz; DoeSag_v2.zpl çıktısı
  ayrıca eklenir.

NASIL ÇALIŞIR
  1. Bir .zmx / .zos dosyası seçilir ve OpticStudio'da açılır (dosya
     değiştirilmez, kaydedilmez).
  2. Lensler LDE'den bulunur: malzemesi olan (MIRROR olmayan) her yüzey i
     bir lensin ön yüzeyi, i+1 arka yüzeyidir (Zemax'ta ISO çiziminde ilk
     yüzeyi seçip "singlet" demekle aynı). Lens numaraları dosyadaki
     sıradır.
  3. Asferik yüzeyler: yüzey tipi Even/Odd/Extended Asphere, Binary 2 vb.
     ya da konik sabiti sıfırdan farklı Standard yüzey.
  SEÇİM: secimPenceresi = True ise iki pencere açılır: önce rapora girecek
     lensler (hepsi seçili gelir), sonra seçilen lenslerin yüzeylerinden
     sag tablosu / curvature istenenler (asferik / Binary 2 olanlar seçili
     gelir; küresel bir yüzey de eklenebilir). Pencere yerine
     lensFirstSurfaces (lenslerin ön yüzeyleri) ve asphereSurfaces ile
     liste elle de verilebilir.
  4. ISO çizimi: ZOS-API analiz pencerelerinin grafiğini resim olarak
     vermez (OpticStudio arka planda, penceresiz çalışır), bu yüzden çizim
     ekran görüntüsü değildir; aynı ölçülerle yeniden çizilir. Yüzey profili
     SAGY operandıyla (Zemax'ın kendi sag hesabı) okunur. Yüzey clear
     semi-diameter'a kadar çizilir, oradan mekanik semi-diameter'a kadar düz
     flanş kabul edilir.
       Kenar kalınlık = CT + sag_arka(SD_arka) − sag_ön(SD_ön)
  5. Sag tablosu: Zemax Sag Table analizi, ilgili yüzey, varsayılan yöntem
     (Minimum Volume Removal). Adım = clear semi-diameter / nSagSteps,
     sagStepResolution'a yukarı yuvarlanır (tabloda ~10 Y değeri olur).
     Tablodaki Sag sütunu SAGY ile karşılaştırılır; tutmazsa sayfada uyarı
     yazılır (yanlış yüzey / ayar uygulanmamış olabilir).
  6. Curvature cross section: Zemax analizi, ilgili yüzey, varsayılan ayar
     (Remove: None). Aynı eğriler SAGY profilinden de hesaplanır:
       tangential k_t = z'' / (1 + z'^2)^(3/2)
       sagittal   k_s = z' / (r · (1 + z'^2)^(1/2))
     Grafikte Zemax'ın verisi kullanılır; iki hesap arasındaki fark sayfada
     yazılır. Zemax verisi alınamazsa SAGY hesabı çizilir ve belirtilir.

AYARLAR (User settings)
  secimPenceresi, lensFirstSurfaces, asphereSurfaces, nSagSteps, sagStepResolution,
  nProfilePoints, useDecimalComma, reportTitle

ÇIKTILAR (dosyanın klasöründe "URETILEBILIRLIK RAPORU" klasörüne)
  <dosya>_Uretilebilirlik.pdf : A4; özet sayfası, her lens için ISO çizimi
                                ve asferik yüzeylerin sag tablosu ve
                                curvature grafikleri
  <dosya>_SagTable_S<n>.txt   : Zemax Sag Table metin çıktıları (ham)
"""

import os
import re

import numpy as np

import zos_common as zc

# %% User settings
lensFirstSurfaces = None    # None = otomatik; ya da lenslerin ön yüzey numaraları, örn. [3, 5, 9]
asphereSurfaces   = None    # None = otomatik; ya da sag/curvature istenen yüzeyler, örn. [4, 13]
nSagSteps         = 10      # sag tablosunda 0'dan clear semi-diameter'a kadar adım sayısı
sagStepResolution = 0.1     # adım bu değerin katına yukarı yuvarlanır (mm); 0 = yuvarlama yok
nProfilePoints    = 200     # çizim ve curvature hesabında 0..SD arası nokta sayısı
useDecimalComma   = True    # rapordaki sayılarda ondalık ayırıcı virgül
reportTitle       = ''      # '' = dosya adı; ör. 'F5.5 TERMAL KAMERA'
secimPenceresi    = True    # True: lensler ve yüzeyler çalışırken pencereden seçilir
                            #       (yukarıdaki iki liste verilmişse pencere açılmaz)
mod               = 'standalone'   # 'standalone' ya da 'extension'


# =============================================================================
# ANA AKIŞ
# =============================================================================
def main():
    zemaxFile = dosya_sec()
    if not zemaxFile:
        return
    klasor, dosyaAdi = os.path.split(zemaxFile)
    baseName = os.path.splitext(dosyaAdi)[0]
    baslik = reportTitle or baseName
    outFolder = zc.klasor_olustur(os.path.join(klasor, 'URETILEBILIRLIK RAPORU'))

    TheApplication = zc.baglan(mod)
    try:
        TheSystem = TheApplication.PrimarySystem
        if not TheSystem.LoadFile(zemaxFile, False):
            zc.hata_cik('OpticStudio could not load the file: %s' % dosyaAdi)
        veri = verileri_oku(TheSystem, baseName, outFolder)
    finally:
        zc.kapat(TheApplication)

    sayfalar = rapor_sayfalari(baslik, dosyaAdi, veri)
    pdfFile = os.path.join(outFolder, baseName + '_Uretilebilirlik.pdf')
    zc.pdf_yaz(sayfalar, pdfFile, baslik + '  -  Üretilebilirlik Raporu')


def dosya_sec():
    try:
        from tkinter import filedialog
        kok = zc._tk_kok()
        yol = filedialog.askopenfilename(title='Zemax dosyasını seçin', parent=kok,
                                         filetypes=[('Zemax dosyası', '*.zmx *.zos *.ZMX *.ZOS')])
        kok.destroy()
    except Exception:
        yol = input('Zemax dosyası (bos = iptal): ').strip().strip('"')
    return yol or None


def coklu_secim(secenekler, mesaj, secili):
    """Listeden çoklu seçim (secili: başta seçili indeksler). Seçilen indeksler
    (0'dan) döner; iptal edilirse program durur."""
    try:
        import tkinter as tk
        kok = tk.Tk()
    except Exception:
        tk = None
    if tk is None:
        print(mesaj)
        for i, s in enumerate(secenekler):
            print('  %d) %s%s' % (i + 1, s, '  *' if i in secili else ''))
        c = input('Numaralar, virgülle (bos = * olanlar): ').strip()
        if not c:
            return list(secili)
        return [int(t) - 1 for t in c.replace(' ', '').split(',') if t.isdigit() and 1 <= int(t) <= len(secenekler)]

    sonuc = {'deger': None}
    kok.title(mesaj)
    try:
        kok.attributes('-topmost', True)
    except Exception:
        pass
    tk.Label(kok, text=mesaj + '  (tıklayarak seçin / seçimi kaldırın)', anchor='w').pack(fill='x', padx=10, pady=(8, 0))
    lb = tk.Listbox(kok, width=80, height=min(25, max(5, len(secenekler))), selectmode='multiple',
                    exportselection=False, font=('Courier New', 10))
    for s in secenekler:
        lb.insert('end', s)
    for i in secili:
        lb.selection_set(i)
    lb.pack(padx=10, pady=5, fill='both', expand=True)

    def tamam(_=None):
        sonuc['deger'] = list(lb.curselection())
        kok.destroy()

    cerceve = tk.Frame(kok)
    cerceve.pack(pady=8)
    tk.Button(cerceve, text='Tümü', width=10, command=lambda: lb.selection_set(0, 'end')).pack(side='left', padx=5)
    tk.Button(cerceve, text='Hiçbiri', width=10, command=lambda: lb.selection_clear(0, 'end')).pack(side='left', padx=5)
    tk.Button(cerceve, text='Tamam', width=10, command=tamam).pack(side='left', padx=5)
    tk.Button(cerceve, text='İptal', width=10, command=kok.destroy).pack(side='left', padx=5)
    kok.bind('<Return>', tamam)
    kok.bind('<Escape>', lambda _=None: kok.destroy())
    kok.mainloop()
    if sonuc['deger'] is None:
        zc.hata_cik('Seçim iptal edildi.')
    return sonuc['deger']


def verileri_oku(TheSystem, baseName, outFolder):
    """LDE'den lensleri ve asferik yüzeyleri bulur, SAGY profillerini, sag
    tablolarını ve curvature eğrilerini okur. Sonuç yalnızca Python verisidir
    (rapor sayfaları OpticStudio'suz çizilir)."""
    lensUnits = 'mm'
    try:
        lensUnits = zc.ad(TheSystem.SystemData.Units.LensUnits)
        if 'millimeter' not in lensUnits.lower() and lensUnits.lower() != 'mm':
            zc.uyari('Lens units are %s, not millimeters; the report labels say mm.' % lensUnits)
    except Exception:
        pass

    surfs = yuzeyleri_oku(TheSystem)
    nSurf = len(surfs)

    # Lensler: ön yüzey i (malzemesi var), arka yüzey i+1
    tumOnler = [s['no'] for s in surfs[1:nSurf - 1]
                if s['isGlass'] and s['thickness'] > 0 and not s['isCoordBreak']]
    if not tumOnler and not lensFirstSurfaces:
        zc.hata_cik('No lens found in the file (no surface with a material).')
    lensNo = {f: i for i, f in enumerate(tumOnler, start=1)}   # dosyadaki sırayla lens numarası

    if lensFirstSurfaces:
        onler = [int(i) for i in lensFirstSurfaces]
    elif secimPenceresi:
        etiketler = ['Lens %d:  S%d / S%d   %-10s  R %s / %s%s' % (
            lensNo[f], f, f + 1, surfs[f]['material'], fmt_r(surfs[f]['radius']), fmt_r(surfs[f + 1]['radius']),
            ''.join('   [asferik S%d]' % n for n in (f, f + 1) if surfs[n]['isAsphere'])) for f in tumOnler]
        sec = coklu_secim(etiketler, 'Rapora girecek lensleri seçin', list(range(len(tumOnler))))
        onler = [tumOnler[i] for i in sec]
    else:
        onler = tumOnler
    if not onler:
        zc.hata_cik('No lens selected.')
    for f in onler:
        if f + 1 > nSurf - 1:
            zc.hata_cik('Lens front surface %d has no back surface.' % f)

    lensSurfNos = sorted(set(onler) | {f + 1 for f in onler})
    if asphereSurfaces:
        asph = [int(i) for i in asphereSurfaces]
    elif secimPenceresi and not lensFirstSurfaces:
        etiketler = ['S%d   %-16s  R %s%s' % (n, surfs[n]['typeName'], fmt_r(surfs[n]['radius']),
                                             '   (asferik / Binary 2)' if surfs[n]['isAsphere'] else '')
                     for n in lensSurfNos]
        varsayilan = [i for i, n in enumerate(lensSurfNos) if surfs[n]['isAsphere']]
        sec = coklu_secim(etiketler, 'Sag tablosu ve curvature istenen yüzeyleri seçin', varsayilan)
        asph = [lensSurfNos[i] for i in sec]
    else:
        asph = [n for n in lensSurfNos if surfs[n]['isAsphere']]

    print('Lenses (front surfaces): %s' % onler)
    print('Aspheric / Binary 2 surfaces: %s' % asph)

    # Lens yüzeylerinin profilleri (SAGY)
    profiller = {}
    for sn in sorted(set(lensSurfNos) | set(asph)):
        sd = surfs[sn]['semiDia']
        r = np.linspace(0, sd, nProfilePoints + 1)
        h = r[1] - r[0] if sd > 0 else 1e-3
        z = sag_at(TheSystem, sn, np.append(r, sd + h))   # kenarda türev için bir nokta fazla
        profiller[sn] = {'r': r, 'z': z[:-1], 'zExt': z, 'h': h}

    lenses = []
    for k, f in enumerate(onler, start=1):
        k = lensNo.get(f, k)
        sF, sB = surfs[f], surfs[f + 1]
        pF, pB = profiller[f], profiller[f + 1]
        L = {'no': k, 'front': sF, 'back': sB, 'material': sF['material'], 'ct': sF['thickness'],
             'mechSemiDia': max(sF['mechSemiDia'], sB['mechSemiDia'], sF['semiDia'], sB['semiDia']),
             'sagFront': pF['z'][-1], 'sagBack': pB['z'][-1], 'profFront': pF, 'profBack': pB,
             'asph': [n for n in (f, f + 1) if n in asph]}
        L['et'] = L['ct'] + L['sagBack'] - L['sagFront']   # flanşlarda kenar kalınlık
        lenses.append(L)

    asphData = {}
    for sn in asph:
        sd = surfs[sn]['semiDia']
        step = sd / nSagSteps
        if sagStepResolution > 0:
            step = np.ceil(step / sagStepResolution - 1e-9) * sagStepResolution
        print('Surface %d: sag table (step %.4g mm) and curvature...' % (sn, step))
        txtFile = os.path.join(outFolder, '%s_SagTable_S%d.txt' % (baseName, sn))
        satirlar, sagNot = sag_tablosu(TheSystem, sn, step, txtFile)
        egriler, curvNot = curvature_zemax(TheSystem, sn)
        asphData[sn] = {'surf': sn, 'step': step, 'sagLines': satirlar, 'sagNote': sagNot,
                        'calc': curvature_profilden(profiller[sn]), 'apiCurves': egriler,
                        'curvNote': curvNot}

    return {'lenses': lenses, 'asph': asph, 'asphData': asphData, 'units': lensUnits}


# =============================================================================
# ZOS-API OKUMALARI
# =============================================================================
def yuzeyleri_oku(TheSystem):
    """Her yüzeyin (0..N-1) raporda kullanılan LDE verileri."""
    lde = TheSystem.LDE
    surfs = []
    for i in range(lde.NumberOfSurfaces):
        s = lde.GetSurfaceAt(i)
        tip = zc.ad(s.Type)
        try:
            tipAdi = str(s.TypeName)
        except Exception:
            tipAdi = tip
        try:
            mech = float(s.MechanicalSemiDiameter)
        except Exception:
            mech = 0.0
        malzeme = str(s.Material or '').strip()
        d = {'no': i, 'type': tip, 'typeName': tipAdi, 'radius': float(s.Radius),
             'thickness': float(s.Thickness), 'conic': float(s.Conic),
             'semiDia': float(s.SemiDiameter), 'mechSemiDia': mech, 'material': malzeme,
             'isCoordBreak': 'coordinatebreak' in tip.lower(),
             'isGlass': bool(malzeme) and malzeme.upper() != 'MIRROR',
             'params': parametreleri_oku(s)}
        t = (tip + ' ' + tipAdi).lower()
        d['isAsphere'] = (any(k in t for k in ('asphere', 'aspheric', 'binary', 'qtype', 'q-type', 'zernike'))
                          or ('standard' in t and d['conic'] != 0))
        surfs.append(d)
    return surfs


def parametreleri_oku(surf):
    """Sıfır olmayan parametre sütunları (asferik katsayılar vb.), LDE başlıklarıyla."""
    pars = []
    for k in range(1, 25):
        try:
            col = getattr(zc.ZOSAPI.Editors.LDE.SurfaceColumn, 'Par%d' % k)
            c = surf.GetSurfaceCell(col)
            v = float(c.DoubleValue)
        except Exception:
            continue
        if not np.isfinite(v) or v == 0:
            continue
        try:
            h = str(c.Header).strip()
        except Exception:
            h = ''
        pars.append((h or 'Par %d' % k, v))
    return pars


_sagy_sutun = None   # SAGY'de Y koordinatinin yazildigi veri sutunu (0: Hx, 1: Hy)


def sag_at(TheSystem, surfNo, r):
    """Yüzeyin r (yerel y) noktalarındaki sag'ı, SAGY operandıyla.
    Y koordinatının hangi veri sütununa yazıldığı ilk eğri yüzeyde denenerek
    bulunur: yanlış sütunda Y = 0 kalır ve sag sıfır döner."""
    global _sagy_sutun
    op = zc.ZOSAPI.Editors.MFE.MeritOperandType.SAGY
    mfe = TheSystem.MFE

    def deger(y, sutun):
        d = [0.0] * 6
        d[sutun] = float(y)
        return float(mfe.GetOperandValue(op, int(surfNo), 0, *d))

    r = np.ravel(r)
    if _sagy_sutun is None:
        ymax = float(np.max(np.abs(r))) if r.size else 0.0
        v = [abs(deger(ymax, s)) for s in (0, 1)]
        if max(v) == 0:
            return np.zeros(r.size)          # düz yüzey: sütun henüz belirlenemez
        _sagy_sutun = int(np.argmax(v))
        print('SAGY: Y koordinati %s sutununda.' % ('Hx' if _sagy_sutun == 0 else 'Hy'))
    return np.array([deger(y, _sagy_sutun) for y in r])


def analiz_tipi(adlar):
    idm = zc.ZOSAPI.Analysis.AnalysisIDM
    for a in adlar:
        if hasattr(idm, a):
            return getattr(idm, a)
    raise RuntimeError('Analysis type not found in this ZOS-API version: %s' % ' / '.join(adlar))


def ayar_nesnesi(analiz, tip_adlari):
    """Analiz ayar nesnesi. pythonnet 3 ayarları temel arayüz tipiyle döndürür;
    analize özel özelliklere erişmek için arayüze çevrilir."""
    s = analiz.GetSettings()
    for yol in tip_adlari:
        try:
            tip = zc.ZOSAPI
            for parca in yol.split('.'):
                tip = getattr(tip, parca)
            return tip(s)
        except Exception:
            continue
    return getattr(s, '__implementation__', s)


def sag_tablosu(TheSystem, surfNo, step, txtFile):
    """Zemax Sag Table'ı bir yüzeyde çalıştırır; "Units are ..." satırından sona
    kadar metni döndürür. not: tablo SAGY ile tutuyorsa '', yoksa uyarı."""
    try:
        an = TheSystem.Analyses.New_Analysis(analiz_tipi(['SagTable', 'SurfaceSagTable']))
    except Exception as e:
        return ['Sag tablosu alınamadı:', str(e)], 'Zemax Sag Table analizi açılamadı.'
    try:
        s = ayar_nesnesi(an, ['Analysis.Settings.Surface.IAS_SagTable',
                              'Analysis.Settings.Surface.IAS_SurfaceSagTable'])
        setOk = stepOk = True
        try:
            s.Surface.SetSurfaceNumber(int(surfNo))
        except Exception:
            setOk = False
        try:
            s.StepSize = float(step)
        except Exception:
            stepOk = False
        an.ApplyAndWaitForCompletion()
        res = an.GetResults()
        if os.path.isfile(txtFile):
            os.remove(txtFile)
        res.GetTextFile(txtFile)
        txt = zemax_metin_oku(txtFile)
    except Exception as e:
        return ['Sag tablosu alınamadı:', str(e)], 'Zemax Sag Table analizi çalıştırılamadı.'
    finally:
        an.Close()

    tum = txt.splitlines()
    bas = next((i for i, l in enumerate(tum) if 'Units are' in l), None)
    if bas is None:
        bas = next((i for i, l in enumerate(tum) if 'Method' in l), 0)
    satirlar = tum[bas:]
    while satirlar and not satirlar[-1].strip():
        satirlar.pop()

    # Kontrol: metindeki yüzey numarası ve Sag sütunu - SAGY
    notlar = []
    m = re.search(r'surface\s+(\d+)', txt, re.IGNORECASE)
    if m and int(m.group(1)) != surfNo:
        notlar.append('Tablo yüzey %s için (istenen %d).' % (m.group(1), surfNo))
    if not setOk:
        notlar.append('Yüzey ayarı API ile yapılamadı.')
    if not stepOk:
        notlar.append('Adım (step size) API ile ayarlanamadı; varsayılan adım kullanıldı.')
    rows = sayi_satirlari(satirlar, 3)
    if len(rows):
        zRef = sag_at(TheSystem, surfNo, rows[:, 0])
        err = np.max(np.abs(np.abs(rows[:, 1]) - np.abs(zRef)))
        if err > 1e-4 * max(1.0, np.max(np.abs(zRef))):
            notlar.append('Tablodaki sag değerleri SAGY ile tutmuyor (fark %.3g mm).' % err)
    else:
        notlar.append('Tablodan sayısal satır okunamadı.')
    return satirlar, ' '.join(notlar)


def zemax_metin_oku(dosya):
    """Zemax metin çıktısı genellikle BOM'lu UTF-16 LE'dir."""
    with open(dosya, 'rb') as f:
        b = f.read()
    if b[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return b.decode('utf-16')
    if b[:3] == b'\xef\xbb\xbf':
        return b[3:].decode('utf-8', errors='replace')
    try:
        return b.decode('utf-8')
    except UnicodeDecodeError:
        return b.decode('cp1254', errors='replace')


def sayi_satirlari(satirlar, nSutun):
    """Tam olarak nSutun sayıdan oluşan satırlar (ondalık virgül ya da nokta)."""
    rows = []
    for l in satirlar:
        tok = l.split()
        if len(tok) != nSutun:
            continue
        try:
            rows.append([float(t.replace(',', '.')) for t in tok])
        except ValueError:
            continue
    return np.array(rows).reshape(-1, nSutun)


def curvature_zemax(TheSystem, surfNo):
    """Zemax Curvature Cross Section'ı bir yüzeyde çalıştırır (varsayılan ayar,
    remove: none). Dönüş: [(etiket, x, y), ...], not."""
    egriler, not_ = [], ''
    try:
        an = TheSystem.Analyses.New_Analysis(analiz_tipi(['SurfaceCurvatureCross']))
    except Exception as e:
        return egriler, 'Zemax Curvature Cross Section açılamadı: %s' % e
    try:
        s = ayar_nesnesi(an, ['Analysis.Settings.Surface.IAS_SurfaceCurvatureCross'])
        try:
            s.Surface.SetSurfaceNumber(int(surfNo))
        except Exception:
            not_ = 'Yüzey ayarı API ile yapılamadı.'
        an.ApplyAndWaitForCompletion()
        res = an.GetResults()
        for i in range(res.NumberOfDataSeries):
            ds = res.GetDataSeries(i)
            x, y = zc.seri_xy(ds)
            desc = str(ds.Description).strip()
            try:
                etiketler = [str(e) for e in ds.SeriesLabels]
            except Exception:
                etiketler = []
            kucuk = [e.lower() for e in etiketler]
            ic = next((j for j, e in enumerate(kucuk) if 'coord' in e), None)
            iv = next((j for j, e in enumerate(kucuk) if 'curv' in e), None)
            if ic is not None and iv is not None and max(ic, iv) < y.shape[1]:
                # Tek seri, sütunlar 'Y-Coordinate' ve 'Curvature' (OpticStudio 2025 R2):
                # yalnızca açıklamadaki eğri (Tangential Curvature) gelir
                egriler.append((desc, y[:, ic], y[:, iv]))
                continue
            for j in range(y.shape[1]):
                lab = etiketler[j] if j < len(etiketler) and etiketler[j] else desc
                egriler.append((lab, x, y[:, j]))
    except Exception as e:
        not_ = 'Zemax Curvature Cross Section alınamadı: %s' % e
    finally:
        an.Close()
    return egriler, not_


# =============================================================================
# HESAPLAR (OpticStudio gerekmez)
# =============================================================================
def curvature_profilden(P):
    """Dönel simetrik yüzeyin tangential ve sagittal curvature'ı, sag profilinden
    merkezi farklarla; -SD..SD'ye aynalanır."""
    zE, h, r = P['zExt'], P['h'], P['r']
    n = r.size
    zm = np.concatenate(([zE[1]], zE[:n - 1]))     # z(r - h), z(-h) = z(h)
    zp = zE[1:n + 1]
    z0 = zE[:n]
    d1 = (zp - zm) / (2 * h)
    d2 = (zp - 2 * z0 + zm) / h ** 2
    kt = d2 / (1 + d1 ** 2) ** 1.5
    with np.errstate(divide='ignore', invalid='ignore'):
        ks = d1 / (r * np.sqrt(1 + d1 ** 2))
    ks[0] = kt[0]
    return {'x': np.concatenate((-r[:0:-1], r)), 'kt': np.concatenate((kt[:0:-1], kt)),
            'ks': np.concatenate((ks[:0:-1], ks))}


def egri_sec(A, tur):
    """tur: 'tan' ya da 'sag'. Bulunursa Zemax verisi, yoksa SAGY hesabı."""
    C = A['calc']
    yCalc = C['kt'] if tur == 'tan' else C['ks']
    x, y, kaynak = C['x'], yCalc, 'SAGY profilinden hesap'
    cv = A['apiCurves']
    idx = next((i for i, c in enumerate(cv) if tur in c[0].lower()), None)
    if idx is None and len(cv) == 2:
        idx = 0 if tur == 'tan' else 1        # etiketsiz: önce tangential, sonra sagittal
    if idx is not None:
        x, y = np.asarray(cv[idx][1], float), np.asarray(cv[idx][2], float)
        kaynak = 'Zemax Curvature Cross Section'
        ok = np.isfinite(y) & (x >= C['x'][0]) & (x <= C['x'][-1])
        if ok.any():
            yc = np.interp(x[ok], C['x'], yCalc)
            aralik = max(np.ptp(yCalc), np.max(np.abs(yCalc)) * 1e-3, 1e-300)
            rel = np.max(np.abs(y[ok] - yc)) / aralik
            kaynak += '  (SAGY hesabıyla fark: aralığın %%%.2g\'i)' % (100 * rel)
            if rel > 0.05:
                kaynak += '  UYARI: farklı yüzey / ayar olabilir'
    return x, y, kaynak


# =============================================================================
# RAPOR SAYFALARI
# =============================================================================
def rapor_sayfalari(baslik, dosyaAdi, veri):
    sayfalar = [ozet_sayfasi(baslik, dosyaAdi, veri)]
    for L in veri['lenses']:
        if not L['asph']:
            sayfalar.append(lens_sayfasi(L, None))
            continue
        sayfalar.append(lens_sayfasi(L, veri['asphData'][L['asph'][0]]))
        for sn in L['asph'][1:]:
            sayfalar.append(asferik_sayfasi(L, veri['asphData'][sn]))
    return sayfalar


def ozet_sayfasi(baslik, dosyaAdi, veri):
    fig = zc.new_a4_page()
    fig.text(0.5, 0.90, baslik + '\nÜretilebilirlik Raporu', ha='center', va='center', fontsize=15,
             fontweight='bold', family=zc.YAZI, linespacing=1.4)
    lenses = veri['lenses']
    satir = ['Dosya        : %s' % dosyaAdi,
             'Tarih        : %s' % zc.simdi(),
             'Birim        : %s' % veri['units'],
             'Lens sayısı  : %d' % len(lenses),
             'Asferik / Binary 2 yüzeyler: %s' % ('  '.join(str(n) for n in veri['asph']) or '-'), '']
    hdr = '%-4s %-7s %-10s %10s %10s %8s %8s %9s %9s %8s' % (
        'Lens', 'Yüzey', 'Malzeme', 'R ön', 'R arka', 'CT', 'ET', 'Ø CA ön', 'Ø CA ark', 'Ø Mek.')
    satir += [hdr, '-' * len(hdr)]
    for L in lenses:
        satir.append('%-4d %-7s %-10s %10s %10s %8s %8s %9s %9s %8s' % (
            L['no'], '%d-%d' % (L['front']['no'], L['back']['no']), L['material'][:10],
            fmt_r(L['front']['radius']), fmt_r(L['back']['radius']), fmt(L['ct'], 4), fmt(L['et'], 4),
            fmt(2 * L['front']['semiDia'], 3), fmt(2 * L['back']['semiDia'], 3), fmt(2 * L['mechSemiDia'], 3)))
    satir += ['', 'Notlar:',
              '- R: eğrilik yarıçapı (asferiklerde taban yarıçapı). CT: merkez kalınlık.',
              '- ET: kenar kalınlık = CT + sag_arka(SD_arka) - sag_ön(SD_ön) (flanşlarda).',
              '- Ø CA: clear aperture (2 x semi-diameter). Ø Mek.: mekanik çap.',
              '- Çizimler SAGY profilinden çizilmiştir; ölçek orantılıdır.',
              '- Asferik yüzeylerin sag tablosu ve curvature grafikleri ilgili lens sayfasındadır.',
              '- DOE (Binary 2) zone tablosu ayrıca eklenir.']
    fig.text(0.06, 0.84, '\n'.join(satir), ha='left', va='top', fontsize=8, family=zc.YAZI_SABIT,
             linespacing=1.3)
    return fig


def lens_sayfasi(L, A):
    fig = zc.new_a4_page()
    zc.add_page_title(fig, 'LENS %d  -  %s  -  Yüzey %d / %d'
                      % (L['no'], L['material'], L['front']['no'], L['back']['no']))
    if A is None:
        lens_ciz(fig.add_axes([0.10, 0.50, 0.80, 0.40]), L)
        veri_tablosu(fig, L, 0.47, 8)
        return fig
    lens_ciz(fig.add_axes([0.04, 0.60, 0.47, 0.31]), L)
    sag_kutusu(fig, A, 0.53, 0.905, 6.5)
    veri_tablosu(fig, L, 0.585, 6.5)
    curvature_grafikleri(fig, A, [0.13, 0.33, 0.80, 0.14], [0.13, 0.12, 0.80, 0.14])
    return fig


def asferik_sayfasi(L, A):
    fig = zc.new_a4_page()
    zc.add_page_title(fig, 'LENS %d  -  %s  -  Asferik yüzey %d' % (L['no'], L['material'], A['surf']))
    sag_kutusu(fig, A, 0.08, 0.90, 8)
    curvature_grafikleri(fig, A, [0.13, 0.36, 0.80, 0.15], [0.13, 0.13, 0.80, 0.15])
    return fig


def sag_kutusu(fig, A, x, y, punto):
    satir = ['SAG TABLE  -  Yüzey %d  (adım %s mm)' % (A['surf'], fmt(A['step'], 4)), ''] + list(A['sagLines'])
    if A['sagNote']:
        genislik = (0.94 - x) * zc.A4_INCH[0] * 72
        satir += [''] + zc.satir_kaydir(['UYARI: ' + A['sagNote']], punto, zc.YAZI_SABIT, genislik)
    fig.text(x, y, '\n'.join(satir), ha='left', va='top', fontsize=punto, family=zc.YAZI_SABIT,
             linespacing=1.25, bbox=dict(boxstyle='square,pad=0.6', fc='white', ec=(0.7, 0.7, 0.7), lw=0.5))


def veri_tablosu(fig, L, y, punto):
    """Lensin yüzey verileri, eşit aralıklı yazıyla."""
    satir = ['Malzeme: %s    CT: %s    ET: %s    Ø Mek.: %s    (mm)'
             % (L['material'], fmt(L['ct'], 4), fmt(L['et'], 4), fmt(2 * L['mechSemiDia'], 4)), '']
    for ad_, s, sag in (('Ön', L['front'], L['sagFront']), ('Arka', L['back'], L['sagBack'])):
        satir.append('%s yüzey (S%d)  Tip: %s   R: %s   Konik: %s   Ø CA: %s   Sag@CA: %s'
                     % (ad_, s['no'], s['typeName'], fmt_r(s['radius']), fmt(s['conic'], 6),
                        fmt(2 * s['semiDia'], 4), fmt(sag, 5)))
        parcalar = ['%s = %s' % (h, fmt_e(v)) for h, v in s['params']]
        for j in range(0, len(parcalar), 2):
            satir.append('     ' + '     '.join(parcalar[j:j + 2]))
        if 'binary' in s['type'].lower():
            satir.append('     Binary 2 (DOE) faz katsayıları ve zone tablosu ayrıca eklenir.')
    genislik = 0.88 * zc.A4_INCH[0] * 72
    fig.text(0.06, y, '\n'.join(zc.satir_kaydir(satir, punto, zc.YAZI_SABIT, genislik)), ha='left', va='top',
             fontsize=punto, family=zc.YAZI_SABIT, linespacing=1.25)


def curvature_grafikleri(fig, A, posT, posS):
    for tur, bas, pos in (('tan', 'Tangential Curvature', posT), ('sag', 'Sagittal Curvature', posS)):
        x, y, kaynak = egri_sec(A, tur)
        ax = fig.add_axes(pos)
        ax.plot(x, y, 'b-', lw=1)
        ax.grid(True, alpha=0.4)
        ax.set_xlim(np.nanmin(x), np.nanmax(x))
        yr = (np.nanmin(y), np.nanmax(y))
        if yr[1] > yr[0]:
            pay = 0.05 * (yr[1] - yr[0])
            ax.set_ylim(yr[0] - pay, yr[1] + pay)
        ax.tick_params(labelsize=7)
        ax.yaxis.get_offset_text().set_fontsize(7)
        ax.set_xlabel('Position in Millimeters', fontsize=7)
        ax.set_ylabel('Curvature in\ninverse Millimeters', fontsize=7)
        ax.set_title('%s  -  Yüzey %d' % (bas, A['surf']), fontsize=8)
        not_ = 'Kaynak: ' + kaynak
        if tur == 'tan' and A['curvNote']:
            not_ += '   ' + A['curvNote']
        ax.text(0, -0.32, not_, transform=ax.transAxes, fontsize=6, color=(0.35, 0.35, 0.35), va='top')


def lens_ciz(ax, L):
    """Singlet'in ISO tarzı kesiti: SAGY profili, clear semi-diameter'dan mekanik
    semi-diameter'a düz flanş, ölçüler."""
    ax.set_aspect('equal')
    ax.axis('off')
    rm = L['mechSemiDia']
    pF, pB, ct = L['profFront'], L['profBack'], L['ct']
    zFe = pF['z'][-1]                 # ön yüzeyin clear SD'deki sag'ı
    zBe = ct + pB['z'][-1]            # arka yüzeyin clear SD'deki z'si

    xF = np.concatenate(([zFe], pF['z'][::-1], pF['z'], [zFe]))
    yF = np.concatenate(([rm], pF['r'][::-1], -pF['r'], [-rm]))
    xB = np.concatenate(([zBe], ct + pB['z'][::-1], ct + pB['z'], [zBe]))
    yB = np.concatenate(([rm], pB['r'][::-1], -pB['r'], [-rm]))
    for xx, yy in ((xF, yF), (xB, yB), ([zFe, zBe], [rm, rm]), ([zFe, zBe], [-rm, -rm])):
        ax.plot(xx, yy, 'k-', lw=1.4)

    D = 2 * rm
    zMin, zMax = min(xF.min(), xB.min()), max(xF.max(), xB.max())
    W = max(zMax - zMin, 0.15 * D)
    g = 0.06 * D
    fs = 7
    gri = (0.5, 0.5, 0.5)

    ax.plot([zMin - 0.3 * W, zMax + 0.3 * W], [0, 0], '-.', color=(0.3, 0.3, 0.3), lw=0.5)

    olcu_dikey(ax, zMin - 0.6 * W, -L['front']['semiDia'], L['front']['semiDia'],
               'Ø ' + fmt(2 * L['front']['semiDia'], 4), fs)
    olcu_dikey(ax, zMax + 0.6 * W, -L['back']['semiDia'], L['back']['semiDia'],
               'Ø ' + fmt(2 * L['back']['semiDia'], 4), fs)
    olcu_dikey(ax, zMax + 1.3 * W, -rm, rm, 'Ø ' + fmt(D, 4) + ' (mek.)', fs)

    olcu_yatay(ax, 0, ct, -rm - g, 'CT ' + fmt(ct, 4), fs, 'alt')
    olcu_yatay(ax, zFe, zBe, rm + g, 'ET ' + fmt(L['et'], 4), fs, 'ust')
    olcu_yatay(ax, 0, zFe, rm + 2.4 * g, 'sag ' + fmt(L['sagFront'], 5), fs, 'ust')
    olcu_yatay(ax, ct, zBe, rm + 3.8 * g, 'sag ' + fmt(L['sagBack'], 5), fs, 'ust')
    for xx, y2 in ((0, -rm - g), (ct, -rm - g), (0, rm + 2.4 * g), (ct, rm + 3.8 * g)):
        ax.plot([xx, xx], [0, y2], ':', color=gri, lw=0.5)

    ax.text(zMin - 0.15 * W, -rm - 2.5 * g, 'S%d' % L['front']['no'], fontsize=fs, ha='center')
    ax.text(zMax + 0.15 * W, -rm - 2.5 * g, 'S%d' % L['back']['no'], fontsize=fs, ha='center')
    ax.text((zMin + zMax) / 2, -rm - 4.2 * g, L['material'], fontsize=10, fontweight='bold', ha='center')

    ax.set_xlim(zMin - 1.2 * W, zMax + 2.0 * W)
    ax.set_ylim(-rm - 5 * g, rm + 5 * g)


def olcu_dikey(ax, x, y1, y2, etiket, fs):
    ax.annotate('', xy=(x, y2), xytext=(x, y1),
                arrowprops=dict(arrowstyle='<|-|>', lw=0.6, color='k', mutation_scale=6, shrinkA=0, shrinkB=0))
    ax.text(x, (y1 + y2) / 2, etiket, rotation=90, fontsize=fs, ha='right', va='center',
            bbox=dict(fc='white', ec='none', pad=0.5))


def olcu_yatay(ax, x1, x2, y, etiket, fs, yer):
    ax.annotate('', xy=(x2, y), xytext=(x1, y),
                arrowprops=dict(arrowstyle='<|-|>', lw=0.6, color='k', mutation_scale=6, shrinkA=0, shrinkB=0))
    ax.text(max(x1, x2), y, '  ' + etiket, fontsize=fs, ha='left', va='bottom' if yer == 'ust' else 'top')


# =============================================================================
# SAYI BİÇİMİ
# =============================================================================
def _virgul(s):
    return s.replace('.', ',') if useDecimalComma else s


def fmt(v, nd):
    return _virgul('%.*f' % (nd, v))


def fmt_e(v):
    return _virgul('%.6E' % v)


def fmt_r(r):
    return 'Sonsuz' if (not np.isfinite(r) or r == 0) else fmt(r, 4)


if __name__ == '__main__':
    main()
