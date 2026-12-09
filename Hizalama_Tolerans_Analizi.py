"""HIZALAMA TOLERANS ANALIZI (ZOS-API, Python)

Amac: hangi lensin hizalamasi (decenter/tilt) MTF yield'ini ne kadar
etkiliyor, toleransi sikilastirinca yield ne kadar artiyor?

Kod adim adim yaziliyor. Su an sadece ADIM 1 var.

 ADIM 1 - OKU VE GOSTER (dosyada hicbir sey degistirilmez)
   .zmx dosyasi acilir ve su bilgiler cekilir:
     - Sistem: lens birimi, afokal mod, dalga boylari, alanlar
     - LDE   : her yuzey (tip, yorum, R, kalinlik, malzeme, solve tipi,
               coordinate break parametreleri, global z konumu)
     - TDE   : her satir (operand, parametreler, min/max, hangi STAT'in
               altinda oldugu), satirin sinifi (Uretim / Hizalama /
               Bosluk / Kompanzator / Kontrol) ve okunur birimi
               (decenter um, tilt arcmin)
     - Hizalama hiyerarsisi: TEDX/TEDY/TETX/TETY satirlarinin yuzey
               araliklari karsilastirilir. Baska araligi icine alan aralik
               "Grup" (hucre/govde), almayan "Eleman" sayilir.
   Supheli girisler icin uyari verilir (ornegin 0.5 dereceden buyuk tilt).
   Ciktilar: konsol + <cikti>_adim1.xlsx + <cikti>_adim1.mat

Notlar
 - Zemax'te TETX/TETY/TSTX/TSTY DERECE, TEDX/TEDY/TSDX/TSDY/TIRX/TIRY
   LENS BIRIMI (mm) cinsindendir.
 - TETX/TETY elemani, araligin ILK yuzeyinin tepe noktasi etrafinda dondurur
   (Zemax varsayilani). Pivot sutunu bu yuzeyi gosterir.

MATLAB surumu: Hizalama_Tolerans_Analizi.m (matlab branch'i)
"""

import math
import os

import numpy as np
import pandas as pd
from scipy.io import savemat

import zos_common as zc

# ===================== KULLANICI AYARLARI =====================
ayar = dict(
    dosya=r'C:\...\tasarim.zmx',   # TDE'si dolu nominal tasarim
    cikti='hizalama',              # cikti dosyalarinin on adi
    # Uyari esikleri (sadece kontrol icin, analiz degil)
    uyari_tiltDeg=0.5,   # [derece] bundan buyuk tilt -> "arcmin yerine derece mi girildi?"
    uyari_decMm=0.5,     # [mm] bundan buyuk decenter -> supheli
)

nan = float('nan')


def main():
    # "Yol olarak kopyala" ile gelen cift tirnaklari temizle
    ayar['dosya'] = ayar['dosya'].replace('"', '').strip()
    if not os.path.isfile(ayar['dosya']):
        zc.hata_cik('Dosya bulunamadi: %s' % ayar['dosya'])

    # ===================== BAGLANTI =====================
    TheApplication = zc.baglan()
    try:
        TheSystem = TheApplication.PrimarySystem
        if not TheSystem.LoadFile(ayar['dosya'], False):
            zc.hata_cik('Dosya acilamadi: %s' % ayar['dosya'])
        adim1(TheSystem)
    finally:
        zc.kapat(TheApplication)


def adim1(TheSystem):
    print('\n================ ADIM 1: DOSYA OKUMA ================')
    print('Dosya: %s' % ayar['dosya'])

    # ---------- 1a. Sistem ----------
    SD = TheSystem.SystemData
    birimAd = zc.ad(SD.Units.LensUnits)
    umCarpan = birimdenUm(birimAd)            # 1 lens birimi kac um
    afokal = False
    try:
        afokal = bool(SD.Aperture.AFocalImageSpace)
    except Exception:
        pass

    nDalga = SD.Wavelengths.NumberOfWavelengths
    dalga = np.full(nDalga, nan)
    dalgaW = np.full(nDalga, nan)
    for i in range(nDalga):
        w = SD.Wavelengths.GetWavelength(i + 1)
        dalga[i], dalgaW[i] = w.Wavelength, w.Weight

    F = SD.Fields
    alanTip = zc.ad(F.GetFieldType())
    nAlan = F.NumberOfFields
    alanX = np.full(nAlan, nan)
    alanY = np.full(nAlan, nan)
    alanW = np.full(nAlan, nan)
    for i in range(nAlan):
        f = F.GetField(i + 1)
        alanX[i], alanY[i], alanW[i] = f.X, f.Y, f.Weight

    print('\n--- SISTEM ---')
    print('Lens birimi      : %s (1 birim = %g um)' % (birimAd, umCarpan))
    print('Afocal Image Space: %s' % evetHayir(afokal))
    print('Dalga boylari    : %s um' % ', '.join('%.3f' % d for d in dalga))
    print('Alan tipi        : %s | Alan sayisi: %d' % (alanTip, nAlan))
    Talan = pd.DataFrame({'Alan': np.arange(1, nAlan + 1), 'X': alanX, 'Y': alanY, 'Agirlik': alanW})
    print(Talan.to_string(index=False))

    uyarilar = []
    if np.all(alanX == 0) and np.all(alanY >= 0):
        uyarilar.append('Alanlarin hepsi +y ekseninde. Decenter/tilt simetriyi bozar: '
                        'analizde -y ve +/-x alanlarini da eklemek gerekebilir.')

    # ---------- 1b. LDE ----------
    LDE = TheSystem.LDE
    nYuzey = LDE.NumberOfSurfaces
    Y = []
    for i in range(nYuzey):
        s = LDE.GetSurfaceAt(i)
        y = dict(No=i, Tip=str(s.TypeName), Yorum=str(s.Comment).strip(), R=s.Radius, Kalinlik=s.Thickness,
                 KalinlikSolve=zc.kalinlik_solve(s), Malzeme=str(s.Material).strip(), YariCap=s.SemiDiameter,
                 CB='')
        if 'coordinate' in y['Tip'].lower():
            p = [hucreSayi(s.GetSurfaceCell(parSutun(k))) for k in range(1, 7)]   # Par6 (sira) tamsayi hucre
            y['CB'] = 'dX=%g dY=%g tX=%g tY=%g tZ=%g sira=%g' % tuple(p)
        y['GlobalZ'] = globalZ(LDE, i)
        Y.append(y)
    yuzey = {y['No']: y for y in Y}
    Tlde = pd.DataFrame(Y)
    print('\n--- LDE (%d yuzey) ---' % nYuzey)
    print(Tlde[['No', 'Tip', 'Yorum', 'R', 'Kalinlik', 'KalinlikSolve', 'Malzeme', 'GlobalZ', 'CB']].to_string(index=False))

    # ---------- 1c. TDE ----------
    TDE = TheSystem.TDE
    nOp = TDE.NumberOfOperands
    if nOp == 0:
        zc.hata_cik('TDE bos. Dosyayi TDE dolu haliyle .zmx olarak kaydet.')

    statAd = 'Normal 2sigma (varsayilan)'
    R = []
    for i in range(1, nOp + 1):
        op = TDE.GetOperandAt(i)
        r = dict(Satir=i, Operand=zc.ad(op.Type).strip().upper())
        prm = [parametreOku(op, k) for k in range(1, 5)]
        r['P1'], r['P2'], r['P3'], r['P4'] = prm
        r['Min'], r['Max'] = minMaxOku(op)
        yorum = ''
        try:
            yorum = str(op.Comment).strip()
        except Exception:
            pass

        if r['Operand'] == 'STAT':
            statAd = statMetin(prm[0], prm[1])
        r['Sinif'], tur = siniflandir(r['Operand'], prm, yuzey)
        r['Birim'], r['Okunur'] = okunurBirim(tur, r['Min'], r['Max'], birimAd, umCarpan)
        r['AitOldugu'] = aitOldugu(r['Operand'], tur, prm, yuzey)
        r['Dagilim'] = '-' if r['Sinif'] in ('Kontrol', 'Kompanzator') else statAd
        r['Yorum'] = yorum
        R.append(r)

        # --- Birim kontrolleri ---
        buyuk = np.nanmax(np.abs([r['Min'], r['Max']])) if not (math.isnan(r['Min']) and math.isnan(r['Max'])) else nan
        if tur == 'aci' and buyuk > ayar['uyari_tiltDeg']:
            uyarilar.append('Satir %d %s: %.4g derece buyuk. Arcmin yerine derece mi girildi? '
                            '(1 arcmin = 0.0167 derece)' % (i, r['Operand'], buyuk))
        if r['Operand'] in ('TEDX', 'TEDY', 'TSDX', 'TSDY') and buyuk > ayar['uyari_decMm']:
            uyarilar.append('Satir %d %s: %.4g %s buyuk. Kontrol et.' % (i, r['Operand'], buyuk, birimAd))
        if (r['Sinif'] not in ('Kontrol', 'Kompanzator') and not math.isnan(r['Min']) and not math.isnan(r['Max'])
                and abs(r['Min'] + r['Max']) > 1e-12 * max(1, buyuk)):
            uyarilar.append('Satir %d %s: min (%g) ve max (%g) simetrik degil.' % (i, r['Operand'], r['Min'], r['Max']))

    Ttde = pd.DataFrame(R)
    print('\n--- TDE (%d satir) ---' % nOp)
    print(Ttde[['Satir', 'Operand', 'P1', 'P2', 'P3', 'Min', 'Max', 'Okunur', 'Sinif', 'AitOldugu', 'Dagilim']]
          .to_string(index=False))

    # Sinif ozeti
    sayim = Ttde['Sinif'].value_counts()
    print('Sinif ozeti: ' + '   '.join('%s = %d' % (s, sayim[s]) for s in sorted(sayim.index)))

    # ---------- 1d. Kompanzator ----------
    print('\n--- KOMPANZATOR ---')
    kRows = [r for r in R if r['Operand'] == 'COMP']
    if not kRows:
        print('TDE\'de COMP satiri yok.')
        uyarilar.append('TDE\'de COMP satiri yok: analiz kompanzatorsuz kosulur.')
    for r in kRows:
        sNo = r['P1']
        yy = yuzey.get(int(sNo)) if not math.isnan(sNo) else None
        if yy is None:
            print('Satir %d: yuzey %g bulunamadi' % (r['Satir'], sNo))
            continue
        print('Satir %d: yuzey %d (%s) | kod %g | kalinlik %.4f %s | strok %+g ... %+g'
              % (r['Satir'], sNo, bosIse(yy['Yorum'], '-'), r['P2'], yy['Kalinlik'], birimAd, r['Min'], r['Max']))

    # ---------- 1e. Hizalama hiyerarsisi ----------
    hz = [r for r in R if r['Sinif'] == 'Hizalama']
    print('\n--- HIZALAMA HIYERARSISI ---')
    if not hz:
        print('Hizalama satiri (TEDX/TEDY/TETX/TETY) bulunamadi.')
        Thiz = pd.DataFrame()
    else:
        aralik = sorted({(int(r['P1']), int(r['P2'])) for r in hz})
        nA = len(aralik)
        derinlik = [0] * nA
        altSayi = [0] * nA
        for a in range(nA):
            for b in range(nA):
                if a == b:
                    continue
                icinde = aralik[b][0] >= aralik[a][0] and aralik[b][1] <= aralik[a][1]
                kesisir = aralik[b][0] <= aralik[a][1] and aralik[b][1] >= aralik[a][0]
                if icinde:
                    altSayi[a] += 1
                    derinlik[b] += 1
                elif kesisir and a < b and not (aralik[a][0] >= aralik[b][0] and aralik[a][1] <= aralik[b][1]):
                    uyarilar.append('Hizalama araliklari S%d-S%d ve S%d-S%d kismen kesisiyor '
                                    '(biri digerini tam icermiyor). Hiyerarsi belirsiz.' % (aralik[a] + aralik[b]))

        H = []
        sira = sorted(range(nA), key=lambda a: (aralik[a][0], -aralik[a][1]))
        for a in sira:
            h = dict(Seviye=derinlik[a], Ad=aralikAdi(aralik[a], yuzey), Yuzeyler='S%d-S%d' % aralik[a])
            h['Tip'] = 'Grup (%d alt aralik)' % altSayi[a] if altSayi[a] > 0 else 'Eleman'
            bu = [r for r in hz if int(r['P1']) == aralik[a][0] and int(r['P2']) == aralik[a][1]]
            h['Decenter'] = ozetle(bu, ('TEDX', 'TEDY'))
            h['Tilt'] = ozetle(bu, ('TETX', 'TETY', 'TETZ'))
            yy = yuzey.get(aralik[a][0], {'Yorum': '', 'GlobalZ': nan})
            h['Pivot'] = 'S%d %s' % (aralik[a][0], bosIse(yy['Yorum'], ''))
            h['PivotZ'] = yy['GlobalZ']
            h['Satirlar'] = ','.join('%d' % r['Satir'] for r in bu)
            H.append(h)
            print('%s%s [%s] %s | dec: %s | tilt: %s | pivot: %s'
                  % ('    ' * h['Seviye'], h['Ad'], h['Yuzeyler'], h['Tip'], h['Decenter'], h['Tilt'], h['Pivot']))
        Thiz = pd.DataFrame(H)

    # ---------- 1f. Uyarilar ----------
    print('\n--- UYARILAR ---')
    if not uyarilar:
        print('Uyari yok.')
    else:
        uyarilar = list(dict.fromkeys(uyarilar))   # tekrarsiz, sira korunur
        for u in uyarilar:
            print('! %s' % u)

    # ---------- 1g. Kaydet ----------
    xlsx = ayar['cikti'] + '_adim1.xlsx'
    Tsis = pd.DataFrame({'Bilgi': ['Dosya', 'Lens birimi', 'Afocal Image Space', 'Dalga boylari [um]', 'Alan tipi'],
                         'Deger': [ayar['dosya'], birimAd, evetHayir(afokal), ', '.join('%.4f' % d for d in dalga),
                                   alanTip]})
    sayfalar = [('Sistem', Tsis), ('Alanlar', Talan), ('LDE', Tlde), ('TDE', Ttde)]
    if not Thiz.empty:
        sayfalar.append(('Hizalama', Thiz))
    sayfalar.append(('Uyarilar', pd.DataFrame({'Uyari': uyarilar})))
    zc.excel_yaz(xlsx, sayfalar)

    def yapi_tablo(df):
        """DataFrame -> .mat struct (her sutun bir alan)"""
        return {c: (df[c].to_numpy(float).reshape(-1, 1) if pd.api.types.is_numeric_dtype(df[c])
                    else zc.hucre_dizisi(df[c].astype(str).tolist())) for c in df.columns}

    yapi = dict(dosya=ayar['dosya'], birim=birimAd, umCarpan=umCarpan, afokal=afokal,
                dalga=dalga.reshape(-1, 1), alanlar=yapi_tablo(Talan), lde=yapi_tablo(Tlde),
                tde=yapi_tablo(Ttde), hizalama=yapi_tablo(Thiz) if not Thiz.empty else np.zeros((0, 0)),
                uyarilar=zc.hucre_dizisi(uyarilar))
    savemat(ayar['cikti'] + '_adim1.mat', {'yapi': yapi})
    print('\nKaydedildi: %s ve %s_adim1.mat' % (xlsx, ayar['cikti']))
    print('Dosyada hicbir degisiklik yapilmadi.')


# ===================== YARDIMCI FONKSIYONLAR =====================
def birimdenUm(ad):
    ad = ad.lower()
    if 'milli' in ad:
        return 1e3
    if 'centi' in ad:
        return 1e4
    if 'inch' in ad:
        return 25400
    if 'meter' in ad:
        return 1e6
    return nan


def evetHayir(b):
    return 'Evet' if b else 'Hayir'


def bosIse(s, yedek):
    return s if s else yedek


def parSutun(k):
    return getattr(zc.ZOSAPI.Editors.LDE.SurfaceColumn, 'Par%d' % k)


def hucreSayi(h):
    """Hucre tipi Double ya da Integer olabilir: once metin degerinden oku"""
    v = nan
    try:
        v = float(str(h.Value))
    except Exception:
        pass
    if math.isnan(v):
        try:
            v = float(h.IntegerValue)
        except Exception:
            try:
                v = float(h.DoubleValue)
            except Exception:
                pass
    return v


def globalZ(LDE, i):
    """Yuzeyin global koordinattaki z konumu (pivot yerini gormek icin).
    GetGlobalMatrix'in 12 cikis parametresi var; pythonnet bunlari tuple olarak dondurur."""
    try:
        sonuc = LDE.GetGlobalMatrix(i, *([0.0] * 12))
        if sonuc[0]:
            return float(sonuc[-1])
    except Exception:
        pass
    return nan


def parametreOku(op, k):
    try:
        c = getattr(zc.ZOSAPI.Editors.TDE.TolerancingColumn, 'Param%d' % k)
        return hucreSayi(op.GetOperandCell(c))
    except Exception:
        return nan


def minMaxOku(op):
    try:
        return float(op.Min), float(op.Max)
    except Exception:
        try:
            col = zc.ZOSAPI.Editors.TDE.TolerancingColumn
            return (float(op.GetOperandCell(col.Min).DoubleValue), float(op.GetOperandCell(col.Max).DoubleValue))
        except Exception:
            return nan, nan


def statMetin(tip, sigma):
    if tip == 0:
        return 'Normal %gsigma' % sigma
    if tip == 1:
        return 'Uniform'
    if tip == 2:
        return 'Parabolic'
    if tip == 3:
        return 'Kullanici tanimli'
    return 'STAT %g' % tip


UZUNLUK = ('TEDX', 'TEDY', 'TSDX', 'TSDY', 'TIRX', 'TIRY', 'TTHI', 'TRAD', 'TUDX', 'TUDY')
ACI = ('TETX', 'TETY', 'TETZ', 'TSTX', 'TSTY', 'TUTX', 'TUTY', 'TUTZ')
FRINGE = ('TFRN', 'TIRR', 'TEZI', 'TEXI')
ARALIKLI = ('TEDX', 'TEDY', 'TETX', 'TETY', 'TETZ', 'TUDX', 'TUDY', 'TUTX', 'TUTY', 'TUTZ')
KONTROL = ('STAT', 'TWAV', 'SAVE', 'SEED', 'TOFF', 'CEXP', 'TMCO', 'TMCC')


def siniflandir(op, prm, yuzey):
    """tur: okunur birimi belirler ('uzunluk', 'aci', 'fringe', 'diger')"""
    if op in UZUNLUK:
        tur = 'uzunluk'
    elif op in ACI:
        tur = 'aci'
    elif op in FRINGE:
        tur = 'fringe'
    else:
        tur = 'diger'

    if op in ARALIKLI:
        sinif = 'Hizalama'
    elif op == 'TTHI':
        # Hava boslugu mekanik/hizalama, cam kalinligi uretim
        yy = yuzey.get(int(prm[0])) if not math.isnan(prm[0]) else None
        if yy is None or not yy['Malzeme'] or yy['Malzeme'].upper() == 'AIR':
            sinif = 'Bosluk'
        else:
            sinif = 'Uretim'
    elif op in ('COMP', 'CPAR', 'CMCO'):
        sinif = 'Kompanzator'
    elif op in KONTROL:
        sinif = 'Kontrol'
    elif op in ('TRAD', 'TCUR', 'TFRN', 'TCON', 'TIND', 'TABB', 'TSDX', 'TSDY', 'TSTX', 'TSTY',
                'TIRX', 'TIRY', 'TIRR', 'TEZI', 'TEXI', 'TPAR', 'TEXA', 'TNPS', 'TCMU', 'TCIO', 'TCEO'):
        sinif = 'Uretim'
    else:
        sinif = 'Diger'
    return sinif, tur


def okunurBirim(tur, mn, mx, birimAd, umCarpan):
    vals = [v for v in (mn, mx) if not math.isnan(v)]
    buyuk = max(abs(v) for v in vals) if vals else nan
    simetrik = (not math.isnan(buyuk)) and abs(mn + mx) <= 1e-12 * max(1, buyuk)
    if tur == 'uzunluk':
        if simetrik:
            return birimAd, '+/-%.4g um' % (buyuk * umCarpan)
        return birimAd, '%.4g ... %.4g um' % (mn * umCarpan, mx * umCarpan)
    if tur == 'aci':
        if simetrik:
            return 'derece', '+/-%.4g arcmin (%.4g arcsec)' % (buyuk * 60, buyuk * 3600)
        return 'derece', '%.4g ... %.4g arcmin' % (mn * 60, mx * 60)
    if tur == 'fringe':
        return 'fringe', '%.4g ... %.4g fringe' % (mn, mx)
    if math.isnan(buyuk):
        return '-', '-'
    return '-', '%.4g ... %.4g' % (mn, mx)


def aitOldugu(op, tur, prm, yuzey):
    if op in KONTROL:
        return '-'
    if op in ARALIKLI:
        ad = aralikAdi((prm[0], prm[1]), yuzey)
    else:
        yy = yuzey.get(int(prm[0])) if not math.isnan(prm[0]) else None
        ad = '-' if yy is None else 'S%d %s' % (prm[0], bosIse(yy['Yorum'], ''))
    if tur == 'diger' and math.isnan(prm[0]):
        ad = '-'
    return ad


def aralikAdi(ar, yuzey):
    """Ad: araligin ilk yuzeyinin yorumu; bossa araliktaki ilk dolu yorum; o da yoksa S#-S#"""
    if any(math.isnan(v) for v in ar):
        return 'S%g-S%g' % tuple(ar)
    a0, a1 = int(ar[0]), int(ar[1])
    yy = yuzey.get(a0)
    if yy is not None and yy['Yorum']:
        return yy['Yorum']
    for k in range(a0, a1 + 1):
        yy = yuzey.get(k)
        if yy is not None and yy['Yorum']:
            return yy['Yorum']
    return 'S%d-S%d' % (a0, a1)


def ozetle(satirlar, ops):
    p = ['%s %s' % (r['Operand'], r['Okunur']) for r in satirlar if r['Operand'] in ops]
    return '; '.join(p) if p else '-'


if __name__ == '__main__':
    main()
