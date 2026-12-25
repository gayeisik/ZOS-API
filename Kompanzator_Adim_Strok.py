"""MEKANIK KOMPANZATOR: ADIM (COZUNURLUK) VE STROK (ZOS-API, Python)

Mekanikciye verilecek iki sayiyi OpticStudio'da elle yapilan adimlarin aynisiyla
otomatik bulur:

 A. ADIM (cozunurluk)
   1. Dosyanin kopyasinda Optimize > Remove All Variables (arka dummy'deki -1
      pickup kalir; on dummy hareket edince arka dummy ters yonde hareket eder,
      yani grup kayar).
   2. On dummy'nin kalinligi -tarama..+tarama araliginda adim adim degistirilir
      (Universal Plot 1-D ile ayni: Surface > Thickness, on dummy).
   3. Her adimda MTFT ve MTFS operandlari (Samp, Wave 0, Field, Freq) TUM
      alanlarda okunur.
   4. Her egri icin sinir = 0'daki MTF x (1 - mtfDusus). Egrinin sinirin altina
      indigi nokta 0'in iki yaninda (dogrusal interpolasyonla) bulunur, 0'a yakin
      olani o egrinin delta'sidir. Hicbir egri sinira inmiyorsa tarama araligi
      genisletilir (taramaListesi).
   5. delta = tum alanlar ve T/S icinde en kucuk deger. ADIM = delta / 2.

 B. STROK
   1. Tolerance Data Editor'da tek COMP satiri kalir (Surf = on dummy,
      Min/Max = +/- compSinir). Digerleri silinir (yalnizca kopyada).
   2. Tolerancing: Skip Sensitivity, Criterion = RMS Wavefront,
      Comp = Optimize All (DLS), Monte Carlo = mcKosu kosu; MC dosyalari kaydedilir.
   3. Kaydedilen her MC dosyasinda kompanzatorun hareketi okunur
      (dz = MC degeri - nominal). Raporun "Compensator Statistics" bolumundeki
      Minimum / Maximum ile aynidir. Mutlak degeri en buyuk olan = tolerans hareketi.
      +/- compSinir'e dayanan kosu varsa strok yetmiyor demektir (uyari verilir).
   4. Gereken strok = (tolerans + termal) x (1 + pay). Termal hareket termal
      analizden (en soguk / en sicak) elle girilir.

 C. MEKANIKCIYE NOT
   Hareket araligi : +/- [B sonucu] mm
   Adim            : <= [delta/2] um
   Bosluk dahil toplam konum hatasi : <= +/- [delta/2] um
   Adim sayisi     = toplam hareket / adim

 ONEMLI: Tolerans listesinde TUM sistemin toleranslari olmali (yalnizca afokal
 grubunki degil). Kod bunu kontrol edemez; TDE'deki operand sayisini yazdirir.

DOSYALAR: Kod bir klasor sectirir; adi "MC_" ile baslamayan .zmx dosyalari
   arasindan nominal dosya secilir. Orijinal dosyaya DOKUNULMAZ: once
   "KOMPANZATOR ADIM STROK" klasorune kopyasi kaydedilir ve tum islemler
   kopyada yapilir. MC dosyalari da bu klasore yazilir.

CIKTI ("KOMPANZATOR ADIM STROK" klasoru):
   kompanzator_sonuc.xlsx      : A tarama verisi, egri bazinda delta, B MC hareketleri, ozet
   kompanzator_A_MTF.png       : MTF - kompanzator kaymasi grafikleri
   kompanzator_B_hareket.png   : MC kompanzator hareketi histogrami
   kompanzator_mekanikci.txt   : mekanikciye gonderilecek not (C)
   kompanzator_rapor.pdf       : A4 rapor (ozet, yontem, grafikler)
"""

import os

import numpy as np
import pandas as pd

import zos_common as zc

# ===================== KULLANICI AYARLARI =====================
ayar = dict(
    calistirA=True,          # A: adim (cozunurluk) taramasi
    calistirB=True,          # B: strok (Monte Carlo toleranslama)
    mod='standalone',        # 'standalone' ya da 'extension' (acik OpticStudio)
    cekirdek=8,              # tolerancing cekirdek sayisi
)

A = dict(
    onDummy=0,               # on dummy yuzey numarasi; 0 = otomatik (TDE'deki COMP, yoksa tek degisken kalinlik)
    frek=7.98,               # MTF frekansi. Afokal modda cycles/mrad (ornek: Nyquist = EFL / (2 x piksel um))
    samp=3,                  # MTFT/MTFS Samp: 1 = 32x32, 2 = 64x64, 3 = 128x128, ...
    alanlar=None,            # None = tum alanlar; ornek [1, 5, 12] (eksen, orta, kenar)
    taramaListesi=[0.03, 0.06, 0.12, 0.25],   # [mm] +/- tarama araliklari; hic egri sinira inmezse bir sonrakine gecilir
    adimSayisi=30,           # Steps (cift sayi olmali: 0 noktasi taramada bulunsun)
    mtfDusus=0.05,           # kabul edilen goreli MTF dususu (0.05 = %5). Gercek isterin varsa onu yaz
    kontrol=True,            # 0'daki MTF'i FFT MTF analiziyle karsilastir (adim 6'daki kontrol)
)

B = dict(
    compSinir=1.0,           # [mm] COMP Min/Max (+/-)
    compDuzelt=True,         # True: kopyada diger COMP satirlarini sil, Min/Max'i compSinir yap
    mcKosu=500,              # Monte Carlo kosu sayisi
    kaydet=500,              # kaydedilecek MC dosyasi sayisi (istatistik bu dosyalardan hesaplanir)
    termalSoguk=0.0,         # [mm] termal analizden: en soguk sicaklikta gereken kompanzator hareketi (isaretli)
    termalSicak=0.0,         # [mm] termal analizden: en sicak sicaklikta gereken kompanzator hareketi (isaretli)
    pay=0.20,                # emniyet payi (0.20 = %20)
    mcOnek='MC_T',           # Zemax'in kaydettigi MC dosyalarinin on eki
)

CIKTI_KLASOR = 'KOMPANZATOR ADIM STROK'


# =============================================================================
def main():
    zc.stil_ayarla()
    if A['adimSayisi'] % 2:
        zc.hata_cik('A adimSayisi cift sayi olmali (0 noktasi taramada bulunsun).')

    klasor = zc.uigetdir('Zemax klasorunu sec (nominal dosya)')
    if klasor is None:
        return
    nominal = zc.nominal_sec(klasor)
    if nominal is None:
        return
    ciktiKlasor = zc.klasor_olustur(os.path.join(klasor, CIKTI_KLASOR))
    kok = os.path.splitext(nominal)[0]
    kopya = os.path.join(ciktiKlasor, kok + '_kopya.zmx')

    app = zc.baglan(ayar['mod'], deneme_sayisi=3 if ayar['mod'] == 'extension' else 1)
    TheSystem = app.PrimarySystem
    log = []

    def yaz(metin=''):
        print(metin)
        log.append(metin)

    sonucA = sonucB = None
    try:
        # ----- Kopya: orijinale dokunulmaz -----
        if not TheSystem.LoadFile(os.path.join(klasor, nominal), False):
            zc.hata_cik('Acilamadi: %s' % nominal)
        TheSystem.SaveAs(kopya)
        yaz('Nominal dosya : %s' % nominal)
        yaz('Calisma kopyasi: %s' % kopya)

        mmLU = zc.units_per_mm(TheSystem)          # 1 mm kac lens birimi
        onDummy = on_dummy_bul(TheSystem)
        arkaDummy = arka_dummy_bul(TheSystem, onDummy)
        T0 = zc.get_compensator(TheSystem, onDummy)
        yaz('On dummy  : yuzey %d, kalinlik = %.6g (0 olmali)' % (onDummy, T0))
        yaz('Arka dummy: %s' % ('yuzey %d (on dummy\'den -1 pickup)' % arkaDummy if arkaDummy
                                 else 'BULUNAMADI - on dummy\'den -1 pickup yok, grup kaymiyor olabilir!'))
        if abs(T0) > 1e-9:
            zc.uyari('On dummy kalinligi 0 degil (%.6g). Tarama bu degerin etrafinda yapilir.' % T0)

        if ayar['calistirA']:
            sonucA = adim_bul(TheSystem, onDummy, T0, mmLU, yaz)
        if ayar['calistirB']:
            # A tasarimi degistirmedi (kaydedilmedi); temiz kopya yeniden acilir
            TheSystem.LoadFile(kopya, False)
            sonucB = strok_bul(TheSystem, onDummy, T0, mmLU, ciktiKlasor, kopya, yaz)
    finally:
        zc.kapat(app)

    raporla(sonucA, sonucB, ciktiKlasor, nominal, log)


# =============================================================================
# A. ADIM
# =============================================================================
def adim_bul(TheSystem, onDummy, T0, mmLU, yaz):
    ZOSAPI = zc.ZOSAPI
    yaz('\n===== A. ADIM (COZUNURLUK) =====')
    TheSystem.Tools.RemoveAllVariables()
    yaz('Remove All Variables yapildi (pickup solve\'lari kalir).')

    nAlan = TheSystem.SystemData.Fields.NumberOfFields
    alanlar = list(A['alanlar']) if A['alanlar'] else list(range(1, nAlan + 1))
    tip = ZOSAPI.Editors.MFE.MeritOperandType
    MFE = TheSystem.MFE

    def mtf_oku():
        """Her alan icin [T, S] (MTFT / MTFS operandlari, Wave 0 = polikromatik)."""
        out = np.zeros((len(alanlar), 2))
        for i, f in enumerate(alanlar):
            for j, op in enumerate((tip.MTFT, tip.MTFS)):
                # Param: Samp, Wave, Field, Freq, Grid (0), Data (0 = modulus)
                out[i, j] = MFE.GetOperandValue(op, int(A['samp']), 0, float(f), float(A['frek']),
                                                0.0, 0.0, 0.0, 0.0)
        return out

    surf = TheSystem.LDE.GetSurfaceAt(onDummy)
    N = A['adimSayisi']
    i0 = N // 2

    def tara(R):
        """On dummy'yi -R..+R [mm] araliginda N adimda kaydirir; dz ve MTF (adim x alan x T/S)."""
        dz = np.linspace(-R, R, N + 1)
        mtf = np.zeros((dz.size, len(alanlar), 2))
        yaz('Tarama +/- %.4f mm (ornek araligi %.2f um), frekans %g, %d alan...'
            % (R, 2000 * R / N, A['frek'], len(alanlar)))
        try:
            for k, d in enumerate(dz):
                surf.Thickness = T0 + d * mmLU
                TheSystem.UpdateStatus()
                mtf[k] = mtf_oku()
        finally:
            surf.Thickness = T0
            TheSystem.UpdateStatus()
        return dz, mtf

    def deltalar(dz, mtf):
        """Her egri icin sinir ve 0'a en yakin sinir gecisi [mm] (yoksa NaN)."""
        m0 = mtf[i0]
        sinir = m0 * (1 - A['mtfDusus'])
        delta = np.full(m0.shape, np.nan)
        for a in range(len(alanlar)):
            for j in range(2):
                dp = gecis(dz[i0:], mtf[i0:, a, j], sinir[a, j])             # + taraf
                dn = gecis(dz[i0::-1], mtf[i0::-1, a, j], sinir[a, j])       # - taraf
                adaylar = [x for x in (dp, dn) if x is not None]
                if adaylar:
                    delta[a, j] = min(adaylar, key=abs)
        return m0, sinir, delta

    # 1) Kaba tarama: hic egri sinira inmezse aralik genisletilir
    genis = None
    for R in A['taramaListesi']:
        dz, mtf = tara(R)
        m0, sinir, delta = deltalar(dz, mtf)
        if np.isfinite(delta).any():
            genis = dict(dz=dz, mtf=mtf, R=R)
            break
        yaz('  Hicbir egri sinira inmedi; tarama araligi genisletiliyor.')
    if genis is None:
        zc.hata_cik('En genis taramada (+/- %g mm) bile MTF %%%g dusmedi. taramaListesi\'ni genislet.'
                    % (A['taramaListesi'][-1], 100 * A['mtfDusus']))

    # 2) Ince tarama: delta ornek araliginin 3 katindan kucukse sonuc yalnizca 0 ile ilk ornek
    #    arasindaki dogrusal interpolasyondur; delta'nin 4 kati aralikta yeniden taranir.
    R = genis['R']
    for _ in range(3):
        dMin = float(np.nanmin(np.abs(delta)))
        if dMin >= 3 * (2 * R / N):
            break
        R = 4 * dMin
        yaz('  delta (%.2f um) ornek araligina gore kucuk; ince tarama yapiliyor.' % (1000 * dMin))
        dzI, mtfI = tara(R)
        m0I, sinirI, deltaI = deltalar(dzI, mtfI)
        if not np.isfinite(deltaI).any():
            break
        # ince taramada sinira inmeyen egriler icin kaba taramanin degeri kalir
        delta = np.where(np.isfinite(deltaI), deltaI, delta)
        m0, sinir = m0I, sinirI

    # Egrinin en yuksek oldugu konum (kaba tarama): 0'dan uzaksa egri 0'da egimlidir ve
    # bir yonde dogrusal duser (kucuk delta'nin olagan sebebi).
    tepe = genis['dz'][np.argmax(genis['mtf'], axis=0)]          # alan x T/S [mm]
    sonuc = dict(dz=genis['dz'], mtf=genis['mtf'], m0=m0, sinir=sinir, delta=delta, tepe=tepe,
                 tarama=genis['R'])

    if A['kontrol']:
        try:
            Tfft, Sfft = zc.mtf_tek_frekans(TheSystem, A['frek'], nAlan)
            fark = max(np.nanmax(np.abs(Tfft[0, [f - 1 for f in alanlar]] - sonuc['m0'][:, 0])),
                       np.nanmax(np.abs(Sfft[0, [f - 1 for f in alanlar]] - sonuc['m0'][:, 1])))
            yaz('Kontrol: 0\'daki MTF ile FFT MTF analizi arasindaki en buyuk fark = %.4f%s'
                % (fark, '' if fark < 0.02 else '  <-- BUYUK: Samp / frekans birimini kontrol et'))
        except Exception as hata:
            zc.uyari('FFT MTF kontrolu yapilamadi (%s).' % hata)

    absDelta = np.abs(delta)
    a, j = np.unravel_index(np.nanargmin(absDelta), absDelta.shape)
    deltaMm = float(absDelta[a, j])
    adimUm = 1000 * deltaMm / 2
    sonuc.update(alanlar=alanlar, deltaMm=deltaMm, adimUm=adimUm, adimYuvarlak=asagi_yuvarla(adimUm),
                 kritik='Alan %d %s (%s yonde)' % (alanlar[a], 'T' if j == 0 else 'S',
                                                    '+' if delta[a, j] > 0 else '-'))

    yaz('\n%-6s %-4s %9s %9s %12s %16s' % ('Alan', 'T/S', 'MTF(0)', 'Sinir', 'delta [um]', 'en iyi konum [um]'))
    for i, f in enumerate(alanlar):
        for jj, ts in enumerate('TS'):
            d = delta[i, jj]
            yaz('%-6d %-4s %9.4f %9.4f %12s %16.1f' % (f, ts, m0[i, jj], sinir[i, jj],
                                                       ('%+.2f' % (1000 * d)) if np.isfinite(d)
                                                       else '> %.0f' % (1000 * genis['R']),
                                                       1000 * tepe[i, jj]))
    yaz('\ndelta (en kucuk) = %.2f um  -> %s' % (1000 * deltaMm, sonuc['kritik']))
    yaz('ADIM = delta / 2 = %.2f um  (yuvarlanmis: %g um)' % (adimUm, sonuc['adimYuvarlak']))
    ornek = 2000 * genis['R'] / N
    egimli = [(alanlar[i], 'TS'[jj]) for i in range(len(alanlar)) for jj in range(2)
              if abs(1000 * tepe[i, jj]) > ornek * 1.5]
    if egimli:
        yaz('NOT: Su egrilerin en iyi konumu 0 degil (0\'da egimli): %s. Bu egriler bir yonde '
            'dogrusal duser ve delta\'yi kucultur.' % ', '.join('F%d %s' % e for e in egimli))
    return sonuc


def gecis(x, y, sinir):
    """x boyunca y'nin ilk kez sinirin altina indigi nokta (dogrusal interpolasyon). Yoksa None."""
    for k in range(1, len(x)):
        if y[k] < sinir <= y[k - 1]:
            return float(x[k - 1] + (sinir - y[k - 1]) * (x[k] - x[k - 1]) / (y[k] - y[k - 1]))
    return None


def asagi_yuvarla(um):
    """1-2-2.5-5 serisinde asagi yuvarlar (ornek 6 -> 5, 12 -> 10, 3.4 -> 2.5)."""
    if um <= 0 or not np.isfinite(um):
        return float('nan')
    us = 10 ** np.floor(np.log10(um))
    for c in (5, 2.5, 2, 1):
        if c * us <= um + 1e-12:
            return float(c * us)
    return float(us)


# =============================================================================
# B. STROK
# =============================================================================
def strok_bul(TheSystem, onDummy, T0, mmLU, ciktiKlasor, kopya, yaz):
    ZOSAPI = zc.ZOSAPI
    yaz('\n===== B. STROK (MONTE CARLO) =====')
    comp_ayarla(TheSystem, onDummy, yaz)
    TheSystem.Save()
    yaz('TDE operand sayisi: %d  (TUM sistemin toleranslari listede olmali, yalnizca afokal grubun degil)'
        % TheSystem.TDE.NumberOfOperands)

    # Eski MC dosyalari karismasin
    for ad_ in zc.mc_dosyalari(ciktiKlasor, B['mcOnek']):
        try:
            os.remove(os.path.join(ciktiKlasor, ad_))
        except OSError:
            pass

    tol = TheSystem.Tools.OpenTolerancing()
    try:
        tt = ZOSAPI.Tools.Tolerancing
        tol.SetupMode = tt.SetupModes.SkipSensitivity
        tol.Criterion = tt.Criterions.RMSWavefront
        tol.CriterionComp = tt.CriterionComps.OptimizeAll_DLS
        tol.NumberOfRuns = int(B['mcKosu'])
        tol.NumberToSave = int(B['kaydet'])
        try:
            tol.NumberOfCores = int(ayar['cekirdek'])
        except Exception:
            pass
        yaz('Tolerancing: Skip Sensitivity, RMS Wavefront, Optimize All (DLS), %d MC kosusu...' % B['mcKosu'])
        tol.RunAndWaitForCompletion()
    finally:
        tol.Close()

    mc = zc.mc_dosyalari(ciktiKlasor, B['mcOnek'])
    if not mc:
        zc.hata_cik('Kaydedilmis MC dosyasi bulunamadi (%s*.zmx): %s' % (B['mcOnek'], ciktiKlasor))
    yaz('%d MC dosyasi okunuyor...' % len(mc))
    dz = np.full(len(mc), np.nan)
    for k, ad_ in enumerate(mc):
        if not TheSystem.LoadFile(os.path.join(ciktiKlasor, ad_), False):
            zc.uyari('Acilamadi: %s' % ad_)
            continue
        # MC dosyasinda kompanzator = tek degisken kalinlik (coordinate break'ler yuzey numarasini kaydirir)
        kMC = zc.degisken_kalinlik_bul(TheSystem.LDE)
        if len(kMC) != 1:
            zc.uyari('%s: %d degisken kalinlik (%s); atlandi.' % (ad_, len(kMC), kMC))
            continue
        dz[k] = (TheSystem.LDE.GetSurfaceAt(kMC[0]).Thickness - T0) / mmLU
        if (k + 1) % 50 == 0 or k + 1 == len(mc):
            print('  %d / %d okundu' % (k + 1, len(mc)))
    TheSystem.LoadFile(kopya, False)

    gecerli = np.isfinite(dz)
    if not gecerli.any():
        zc.hata_cik('Hicbir MC dosyasinda kompanzator okunamadi.')
    d = dz[gecerli]
    tolHareket = float(max(abs(d.min()), abs(d.max())))
    dayanan = int(np.sum(np.abs(d) >= 0.999 * B['compSinir']))
    termal = float(max(abs(B['termalSoguk']), abs(B['termalSicak'])))
    strok = (tolHareket + termal) * (1 + B['pay'])

    yaz('\nCompensator Statistics (%d MC dosyasi):' % d.size)
    yaz('  Minimum = %+.4f mm   Maximum = %+.4f mm   Ortalama = %+.4f mm   Std = %.4f mm'
        % (d.min(), d.max(), d.mean(), zc.std1(d)))
    yaz('  Tolerans hareketi (|min|, |max| buyugu) = %.4f mm' % tolHareket)
    if dayanan:
        yaz('  !! %d kosuda kompanzator +/- %g mm sinirina dayandi: strok YETMIYOR, compSinir\'i buyut.'
            % (dayanan, B['compSinir']))
    yaz('  Termal hareket (soguk %+.4f, sicak %+.4f) = %.4f mm%s'
        % (B['termalSoguk'], B['termalSicak'], termal,
           '  <-- 0: termal analiz sonucunu B[termalSoguk/termalSicak]\'a gir' if termal == 0 else ''))
    yaz('  Gereken strok = (%.4f + %.4f) x %.2f = +/- %.4f mm' % (tolHareket, termal, 1 + B['pay'], strok))
    return dict(dz=dz, dosyalar=mc, tolHareket=tolHareket, termal=termal, strok=strok, dayanan=dayanan)


def comp_ayarla(TheSystem, onDummy, yaz):
    """TDE'de on dummy icin tek COMP satiri birakir, Min/Max = +/- compSinir."""
    ZOSAPI = zc.ZOSAPI
    TDE = TheSystem.TDE
    comp = [i for i in range(1, TDE.NumberOfOperands + 1) if zc.ad(TDE.GetOperandAt(i).Type).upper() == 'COMP']
    bizim = [i for i in comp if int(TDE.GetOperandAt(i).Param1) == onDummy
             and int(TDE.GetOperandAt(i).Param2) == 0]
    digerleri = [i for i in comp if i not in bizim[:1]]
    yaz('TDE COMP satirlari: %s  (on dummy icin: %s)' % (comp, bizim))
    if not B['compDuzelt']:
        if len(comp) != 1 or not bizim:
            zc.uyari('TDE\'de on dummy icin tek COMP satiri yok. compDuzelt=True yap ya da TDE\'yi elle duzelt.')
        return
    for i in sorted(digerleri, reverse=True):
        TDE.RemoveOperandAt(i)
    if digerleri:
        yaz('  Silinen diger COMP satirlari: %s' % digerleri)
    if bizim:
        op = TDE.GetOperandAt(bizim[0] - sum(1 for i in digerleri if i < bizim[0]))
    else:
        op = TDE.InsertNewOperandAt(1)
        op.ChangeType(ZOSAPI.Editors.TDE.ToleranceOperandType.COMP)
        op.Param1 = onDummy
        op.Param2 = 0
        yaz('  On dummy icin COMP satiri eklendi (satir 1).')
    try:
        op.Min = -B['compSinir']
        op.Max = B['compSinir']
        yaz('  COMP: Surf %d, Min %g, Max %g' % (onDummy, -B['compSinir'], B['compSinir']))
    except Exception as hata:
        zc.uyari('COMP Min/Max yazilamadi (%s); TDE\'de elle kontrol et.' % hata)


# =============================================================================
# KOMPANZATOR YUZEYLERI
# =============================================================================
def on_dummy_bul(TheSystem):
    if A['onDummy']:
        return int(A['onDummy'])
    try:
        TDE = TheSystem.TDE
        c = [int(TDE.GetOperandAt(i).Param1) for i in range(1, TDE.NumberOfOperands + 1)
             if zc.ad(TDE.GetOperandAt(i).Type).upper() == 'COMP' and int(TDE.GetOperandAt(i).Param2) == 0]
        if len(set(c)) == 1:
            return c[0]
    except Exception:
        pass
    d = zc.degisken_kalinlik_bul(TheSystem.LDE)
    if len(d) == 1:
        return d[0]
    zc.hata_cik('On dummy otomatik bulunamadi (TDE COMP: tek kalinlik kompanzatoru yok, degisken kalinlik: %s). '
                'A[onDummy]\'a yuzey numarasini yaz.' % d)


def arka_dummy_bul(TheSystem, onDummy):
    """Kalinligi on dummy'den -1 olcekli pickup olan yuzey (yoksa None)."""
    LDE = TheSystem.LDE
    for i in zc.pickup_bul(LDE):
        try:
            sd = LDE.GetSurfaceAt(i).ThicknessCell.GetSolveData()
            sub = None
            for attr in ('_S_SurfacePickup', 'S_SurfacePickup_', 'S_SurfacePickup'):
                sub = getattr(sd, attr, None)
                if sub is not None:
                    break
            kaynak = int(sub.Surface)
            olcek = float(sub.ScaleFactor)
        except Exception:
            continue
        if kaynak == onDummy and abs(olcek + 1) < 1e-9:
            return i
    return None


# =============================================================================
# RAPOR
# =============================================================================
def raporla(sA, sB, ciktiKlasor, nominal, log):
    import matplotlib.pyplot as plt
    sayfalarXl = []
    cizimler = []

    if sA is not None:
        alanlar, dz, mtf = sA['alanlar'], sA['dz'], sA['mtf']
        tablo = {'dz_mm': dz}
        for i, f in enumerate(alanlar):
            tablo['F%d_T' % f] = mtf[:, i, 0]
            tablo['F%d_S' % f] = mtf[:, i, 1]
        sayfalarXl.append(('A_Tarama', pd.DataFrame(tablo)))
        sayfalarXl.append(('A_Delta', pd.DataFrame({
            'Alan': np.repeat(alanlar, 2), 'TS': ['T', 'S'] * len(alanlar),
            'MTF0': sA['m0'].ravel(), 'Sinir': sA['sinir'].ravel(),
            'delta_um': 1000 * sA['delta'].ravel(), 'en_iyi_konum_um': 1000 * sA['tepe'].ravel()})))
        renk = zc.lines(len(alanlar))

        def cizA(ax, j):
            for i, f in enumerate(alanlar):
                ax.plot(1000 * dz, mtf[:, i, j], '-' if j == 0 else '--', color=renk[i], lw=1, label='F%d' % f)
            zc.xline(ax, -1000 * sA['deltaMm'], 'k:')
            zc.xline(ax, 1000 * sA['deltaMm'], 'k:', etiket='+/- delta')
            ax.set_xlabel('On dummy kaymasi [um]')
            ax.set_ylabel('MTF @ %g' % A['frek'])
            ax.set_title('%s  (delta = %.1f um, adim = %.1f um)'
                         % ('Tanjansiyel (MTFT)' if j == 0 else 'Sajital (MTFS)', 1000 * sA['deltaMm'], sA['adimUm']))
            ax.grid(True, alpha=0.3)
        cizimler += [lambda ax: cizA(ax, 0), lambda ax: cizA(ax, 1)]

        fig, axs = plt.subplots(1, 2, figsize=(12, 4.5))
        for j in range(2):
            cizA(axs[j], j)
        axs[1].legend(fontsize=7, ncol=2)
        zc.resim_kaydet(fig, os.path.join(ciktiKlasor, 'kompanzator_A_MTF.png'))
        plt.close(fig)

    if sB is not None:
        sayfalarXl.append(('B_MC', pd.DataFrame({'Dosya': sB['dosyalar'], 'dz_mm': sB['dz']})))
        d = sB['dz'][np.isfinite(sB['dz'])]

        def cizB(ax):
            zc.histogram(ax, d, n_bin=30, edgecolor='white')
            zc.xline(ax, -sB['tolHareket'], 'r--')
            zc.xline(ax, sB['tolHareket'], 'r--', etiket='tolerans hareketi')
            zc.xline(ax, -sB['strok'], 'k-')
            zc.xline(ax, sB['strok'], 'k-', etiket='gereken strok')
            ax.set_xlabel('Kompanzator hareketi [mm]')
            ax.set_ylabel('MC kosu sayisi')
            ax.set_title('Monte Carlo kompanzator hareketi (%d kosu)' % d.size)
            ax.grid(True, alpha=0.3)
        cizimler.append(cizB)
        fig, ax = plt.subplots(figsize=(8, 4.5))
        cizB(ax)
        zc.resim_kaydet(fig, os.path.join(ciktiKlasor, 'kompanzator_B_hareket.png'))
        plt.close(fig)

    # ----- C. Mekanikciye not -----
    not_ = ['MEKANIK KOMPANZATOR ISTERLERI', '']
    if sB is not None:
        not_.append('Hareket araligi : +/- %.3f mm' % sB['strok'])
    if sA is not None:
        not_ += ['Adim            : <= %g um   (delta/2 = %.2f um)' % (sA['adimYuvarlak'], sA['adimUm']),
                 'Bosluk dahil toplam konum hatasi : <= +/- %g um' % sA['adimYuvarlak']]
    if sA is not None and sB is not None:
        toplam = 2 * sB['strok']
        not_.append('Adim sayisi     = %.3f mm / %g um = %d'
                    % (toplam, sA['adimYuvarlak'], int(np.ceil(1000 * toplam / sA['adimYuvarlak']))))
    not_ += ['', 'Toplam konum hatasi delta\'nin yarisinda tutuldu; kalani sicaklik ve titresim',
             'gibi etkilere birakildi. delta: MTF\'in %%%g dustugu kompanzator kaymasi.' % (100 * A['mtfDusus'])]
    with open(os.path.join(ciktiKlasor, 'kompanzator_mekanikci.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(not_) + '\n')
    print('\n' + '\n'.join(not_))

    ozet = [('Nominal dosya', nominal)]
    if sA is not None:
        ozet += [('delta_um', 1000 * sA['deltaMm']), ('Kritik egri', sA['kritik']),
                 ('Adim_um (delta/2)', sA['adimUm']), ('Adim_um (yuvarlanmis)', sA['adimYuvarlak'])]
    if sB is not None:
        ozet += [('Tolerans hareketi_mm', sB['tolHareket']), ('Termal_mm', sB['termal']),
                 ('Pay', B['pay']), ('Gereken strok_mm (+/-)', sB['strok']),
                 ('Sinira dayanan kosu', sB['dayanan'])]
    sayfalarXl.insert(0, ('Ozet', pd.DataFrame(ozet, columns=['Parametre', 'Deger'])))
    xl = zc.sil_veya_yeni_ad(os.path.join(ciktiKlasor, 'kompanzator_sonuc.xlsx'))
    zc.excel_yaz(xl, sayfalarXl)

    yontem = [
        'A. ADIM: Kopyada Remove All Variables yapildi; arka dummy on dummy\'den -1 pickup '
        'oldugu icin on dummy kalinligi degisince grup kayar. On dummy kalinligi taranarak her '
        'adimda MTFT ve MTFS operandlari (Samp %d, Wave 0, Freq %g) tum alanlarda okundu. '
        'Her egride sinir = 0\'daki MTF x %.2f; egrinin sinirin altina indigi, 0\'a en yakin nokta '
        'o egrinin delta\'sidir. delta = en kucuk deger, adim = delta / 2.'
        % (A['samp'], A['frek'], 1 - A['mtfDusus']),
        '',
        'B. STROK: TDE\'de on dummy icin tek COMP (Min/Max +/- %g mm). Tolerancing: Skip Sensitivity, '
        'RMS Wavefront, Optimize All (DLS), %d Monte Carlo kosusu. Kaydedilen MC dosyalarinda '
        'kompanzator hareketi okundu; |min| ve |max| buyugu tolerans hareketidir. '
        'Gereken strok = (tolerans + termal) x (1 + %.2f).' % (B['compSinir'], B['mcKosu'], B['pay']),
    ]
    sayfalar = [zc.text_page('KOMPANZATOR ADIM VE STROK RAPORU', not_ + [''] + log, 'Courier New', 8),
                zc.text_page('YONTEM', yontem, 'Arial', 10)] + zc.grafik_sayfalari(cizimler)
    zc.pdf_yaz(sayfalar, os.path.join(ciktiKlasor, 'kompanzator_rapor.pdf'),
               'Kompanzator Adim ve Strok  |  %s  |  %s' % (nominal, zc.simdi()))
    print('Ciktilar: %s' % ciktiKlasor)


if __name__ == '__main__':
    main()
