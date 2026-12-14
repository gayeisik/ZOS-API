"""AFOKAL TOLERANS ANALIZI (ZOS-API, Python)

"Afokal grubun bozulmasini kompanzatorle tolere edebilir miyim?" sorusunu
iki parcada cevaplar. Tum sonuclar KOMPANZATOR HAREKETI [mm] cinsindendir.

 PARCA 1 - KAPASITE (Dosya B, paraxial yuzeyli dosya)
   Kolime bosluktaki Paraxial yuzeyin gucu adim adim degistirilerek yapay
   afokallik hatasi verilir, her adimda kompanzator optimize edilir ve
   kompanzatorun hareketi (dz) ile Nyquist/2'deki MTF okunur.
   Cikti: kabul penceresi [mm] = kompanzatorun, hem strok hem MTF kosulunu
   saglayarak duzeltebildigi hareket araligi. MTF kosulu: Nyquist/2'deki
   (mtfFrek) MTF, hatasiz durumdaki degerin %5'inden (mtfDusus)
   fazla dusmemeli. Nyquist'te MTF cok dusuk oldugu icin olcut olarak
   kullanilmaz.

 PARCA 2 - IHTIYAC (Dosya A'nin Monte Carlo dosyalari)
   Zemax'te sadece afokal grubun ic toleranslariyla kosulan Monte Carlo'nun
   kaydettigi MC_T*.zmx dosyalari tek tek acilir ve kompanzatorun ne kadar
   hareket ettigi okunur (dz = MC degeri - nominal deger) [mm].
   Kompanzator her MC dosyasinda ayri bulunur (tek DEGISKEN kalinlik):
   toleranslama MC dosyalarina coordinate break ekledigi icin yuzey
   numaralari nominal dosyadan farklidir.

 KARAR: MC dosyalarindaki kompanzator hareketleri kabul penceresinin icinde mi?

DOSYALAR: Kod calisinca bir klasor sectirir ve dosyalari oradan kendisi bulur:
   - MC dosyalari : adi A['mcOnek'] ("MC_T") ile baslayan .zmx dosyalari
   - Dosya B      : adi "MC_" ile baslamayan ve Paraxial yuzey iceren .zmx
   - Dosya A      : adi "MC_" ile baslamayan ve Paraxial yuzey icermeyen .zmx
                    (MC'nin kosuldugu nominal dosya)
   Ayni turden birden fazla dosya varsa listeden sectirilir.
   Ciktilar secilen klasorde "AFOKAL TOLERANS ANALIZI" klasorune yazilir.

0 birakilan yuzey numaralari otomatik bulunur ve ekrana yazdirilir.

CIKTI: CSV tablolari, grafik resimleri (PNG) ve A4 sayfalardan olusan PDF rapor
   (<cikti>_rapor.pdf): ozet ve sonuclar, analiz yontemi, sonuclarin yorumu, grafikler.

MATLAB surumu: Afokal_Tolerans_Analizi.m (matlab branch'i)
"""

import os

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.io import loadmat, savemat

import zos_common as zc

# ===================== KULLANICI AYARLARI =====================
# ---------- Genel ----------
ayar = dict(
    ters=True,        # True: ters tasarim (Afocal Image Space, MTF cycles/mrad)
    efl=239.5,        # [mm] tum sistemin EFL'si (sadece ters=True icin)
    pikselUm=15,      # dedektor piksel araligi [um]
    strok=0.50,       # [mm] kompanzatorun toplam mekanik stroku, +/-
    termal=0.00,      # [mm] bu stroktan termal duzeltme icin ayrilan pay, +/-
    mtfDusus=0.05,    # Parca 1'de kabul edilen goreli MTF dususu (0.05 = %5)
    mtfFrek=0.5,      # MTF dususune bakilan frekans, Nyquist'in kati (0.5 = Nyquist/2)
    cekirdek=8,       # optimizasyon cekirdek sayisi
    cikti='afokal_tolerans_sonuc',   # cikti dosyalarinin on adi
)

# ---------- PARCA 1: Dosya B (paraxial tarama) ----------
B = dict(
    calistir=True,    # True : tarama yap, pencereyi BU tasarimdan hesapla (yeni tasarimda hep True)
                      # False: tarama yapma, onceki kosunun kaydettigi sonucu kullan
    paraxSurf=0,      # 0 = otomatik (dosyadaki tek Paraxial yuzey)
    kompOnSurf=0,     # 0 = otomatik (dosyadaki tek DEGISKEN kalinlik = on dummy)
    guc=np.linspace(-0.5, 0.5, 21),   # Paraxial yuzeye verilecek guc adimlari [1/m]
                      # (sadece tarama girdisi: f_paraxial = 1000/guc mm. Sonuclar mm cinsindendir.
                      #  Pencere tarama sinirina dayanirsa araligi genislet.)
    # calistir = False iken: Parca 1 her kosuda sonucunu cikti klasorundeki <cikti>_parca1.mat
    # dosyasina kaydeder, kod onu okur. Elle vermek istersen (None = .mat dosyasindan oku):
    pencere=None,     # [mm] kompanzator hareketi penceresi, ornek [-0.20, 0.20]
    pencereAlt=False, # True: pencere tarama sinirina dayanmisti
)

# ---------- PARCA 2: Dosya A (Monte Carlo dosyalari) ----------
A = dict(
    calistir=True,
    mcOnek='MC_T',    # Zemax'in kaydettigi MC dosyalarinin on eki
    kompOnSurf=0,     # NOMINAL dosyadaki kompanzator yuzeyi; 0 = otomatik (TDE'deki COMP operandi)
)
# MC dosyalarinda kompanzator HER DOSYADA ayri bulunur (tek DEGISKEN kalinlik): toleranslama
# MC dosyalarina coordinate break ekledigi icin yuzey numaralari nominal dosyadan farklidir.


def main():
    zc.stil_ayarla()

    izinStrok = ayar['strok'] - ayar['termal']   # toleranslara kalan strok
    if izinStrok <= 0:
        zc.hata_cik('termal, strok\'tan kucuk olmali.')

    # ===================== KLASOR SECIMI =====================
    klasor = zc.uigetdir('Zemax klasorunu sec (Dosya A, Dosya B ve MC dosyalari)')
    if klasor is None:
        return

    ciktiKlasor = zc.klasor_olustur(os.path.join(klasor, 'AFOKAL TOLERANS ANALIZI'))
    cikti = os.path.join(ciktiKlasor, ayar['cikti'])

    # Adi "MC_" ile baslamayan .zmx dosyalari: Dosya A / Dosya B adaylari
    adaylar = zc.nominal_adaylari(klasor)
    if not adaylar:
        zc.hata_cik('Klasorde adi "MC_" ile baslamayan .zmx dosyasi yok: %s' % klasor)

    if A['calistir']:
        mc = zc.mc_dosyalari(klasor, A['mcOnek'])
        if not mc:
            zc.hata_cik('"%s" ile baslayan MC dosyasi bulunamadi: %s' % (A['mcOnek'], klasor))

    # ===================== BAGLANTI =====================
    TheApplication = zc.baglan()
    TheSystem = TheApplication.PrimarySystem
    ZOSAPI = zc.ZOSAPI

    # Adaylari sinifla: Paraxial yuzey iceren = Dosya B, icermeyen = Dosya A
    acilan, paraxVar = [], []
    for ad_ in adaylar:
        if not TheSystem.LoadFile(os.path.join(klasor, ad_), False):
            zc.uyari('Acilamadi, atlandi: %s' % ad_)
            continue
        acilan.append(ad_)
        paraxVar.append(len(zc.paraxial_bul(TheSystem.LDE)) > 0)

    dosyaB = dosyaA = ''
    if B['calistir']:
        dosyaB = zc.dosya_sec([a for a, p in zip(acilan, paraxVar) if p], 'Dosya B (Paraxial yuzeyli dosya)',
                              'Klasorde Paraxial yuzey iceren, adi "MC_" ile baslamayan .zmx dosyasi yok (Dosya B).')
        print('Dosya B: %s' % dosyaB)
    if A['calistir']:
        dosyaA = zc.dosya_sec([a for a, p in zip(acilan, paraxVar) if not p], 'Dosya A (MC\'nin kosuldugu nominal dosya)',
                              'Klasorde Paraxial yuzey icermeyen, adi "MC_" ile baslamayan .zmx dosyasi yok (Dosya A).')
        print('Dosya A: %s' % dosyaA)

    cizimler = []       # PDF rapora girecek grafikler (her biri bir ekseni cizen fonksiyon)
    sonucLog = []       # PDF rapora girecek sonuc metni
    sinirMetin = '-'    # kabul penceresini sinirlayan kosul

    # ===================== PARCA 1: KAPASITE =====================
    if B['calistir']:
        print('\n========== PARCA 1: PARAXIAL TARAMA (Dosya B) ==========')
        if not TheSystem.LoadFile(os.path.join(klasor, dosyaB), False):
            zc.hata_cik('Dosya B acilamadi: %s' % dosyaB)
        LDE = TheSystem.LDE

        # --- Yuzey numaralari ---
        pS = B['paraxSurf']
        if pS == 0:
            bul = zc.paraxial_bul(LDE)
            if len(bul) != 1:
                zc.hata_cik('Dosya B\'de %d Paraxial yuzey bulundu (%s). B paraxSurf\'i elle gir.' % (len(bul), bul))
            pS = bul[0]
        elif not zc.paraxial_mi(LDE.GetSurfaceAt(pS)):
            zc.hata_cik('Dosya B yuzey %d Paraxial degil. Paraxial yuzeyler: %s' % (pS, zc.paraxial_bul(LDE)))
        kS = B['kompOnSurf']
        if kS == 0:
            bul = zc.degisken_kalinlik_bul(LDE)
            if len(bul) != 1:
                zc.hata_cik('Dosya B\'de %d degisken kalinlik var (%s). Sadece kompanzatorun on dummy\'si degisken '
                            'olmali, ya da B kompOnSurf\'i elle gir.' % (len(bul), bul))
            kS = bul[0]
        print('Dosya B: Paraxial yuzey = %d | Kompanzator (on dummy) = %d' % (pS, kS))
        if not zc.pickup_bul(LDE):
            zc.uyari('Dosya B\'de pickup solve\'li kalinlik bulunamadi. Kompanzatorun arka dummy\'si pickup -1 olmali.')

        # --- Hazirlik ---
        sP = LDE.GetSurfaceAt(pS)
        sK = LDE.GetSurfaceAt(kS)
        parCell = sP.GetSurfaceCell(ZOSAPI.Editors.LDE.SurfaceColumn.Par1)   # Focal Length
        T0 = sK.Thickness
        TheSystem.Tools.RemoveAllVariables()
        sK.ThicknessCell.MakeSolveVariable()

        fNyq, birim = nyquist()
        fOlc = ayar['mtfFrek'] * fNyq     # MTF kosulunun bakildigi frekans
        nAlan = TheSystem.SystemData.Fields.NumberOfFields
        guc = np.unique(np.r_[np.ravel(B['guc']), 0.0])   # [1/m], 0 = hatasiz durum
        n = guc.size
        i0 = int(np.flatnonzero(guc == 0)[0])
        with np.errstate(divide='ignore'):
            fPar = 1000 / guc
        fPar[i0] = 1e10                    # Paraxial yuzeyin odak uzakligi [mm]
        dzB = np.full(n, np.nan)
        mtfT = np.full((n, nAlan), np.nan)
        mtfS = np.full((n, nAlan), np.nan)
        print('Nyquist: %.3f %s | MTF kosulu: %.3f %s (%g x Nyquist) | Alan: %d | Nokta: %d\n'
              % (fNyq, birim, fOlc, birim, ayar['mtfFrek'], nAlan, n))

        # --- Tarama ---
        for k in range(n):
            parCell.DoubleValue = float(fPar[k])
            sK.Thickness = T0                 # her adimda nominalden basla
            zc.optimize_et(TheSystem, ayar['cekirdek'])
            dzB[k] = sK.Thickness - T0
            T, S = zc.mtf_tek_frekans(TheSystem, fOlc, nAlan)
            mtfT[k], mtfS[k] = T[0], S[0]
            print('adim %2d / %d | f_paraxial = %+12.1f mm | dz = %+8.4f mm | MTF_T(alan1) = %.3f'
                  % (k + 1, n, fPar[k], dzB[k], mtfT[k, 0]))

        # --- Pencere (kompanzator hareketi cinsinden) ---
        dzB = dzB - dzB[i0]
        nT = mtfT / mtfT[i0]
        nS = mtfS / mtfS[i0]
        okMTF = np.all(nT >= 1 - ayar['mtfDusus'], axis=1) & np.all(nS >= 1 - ayar['mtfDusus'], axis=1)
        okStrok = np.abs(dzB) <= izinStrok
        ok = okMTF & okStrok
        lo = i0
        while lo > 0 and ok[lo - 1]:
            lo -= 1
        hi = i0
        while hi < n - 1 and ok[hi + 1]:
            hi += 1

        pencere = [float(dzB[lo:hi + 1].min()), float(dzB[lo:hi + 1].max())]   # [mm]
        pencereAlt = bool(lo == 0 or hi == n - 1)

        metin = 'Kabul penceresi (kompanzator hareketi): %+.4f ... %+.4f mm' % tuple(pencere)
        if pencereAlt:
            metin += '  (tarama sinirina dayandi: gercek pencere DAHA GENIS)'
        print('\n' + metin)
        if pencereAlt:
            sinirMetin = 'tarama sınırı (gerçek pencere daha geniş)'
        elif lo > 0 or hi < n - 1:
            sinirMetin = ' + '.join(s for s, v in (('strok', np.any(~okStrok)), ('MTF', np.any(~okMTF))) if v)
        print('Pencereyi sinirlayan: %s' % sinirMetin)

        T1 = pd.DataFrame({'dz_komp_mm': dzB, 'f_paraxial_mm': fPar, 'Strok_OK': okStrok, 'MTF_OK': okMTF})
        for a in range(nAlan):
            T1['MTFn_T_alan%d' % (a + 1)] = nT[:, a]
            T1['MTFn_S_alan%d' % (a + 1)] = nS[:, a]
        T1.sort_values('dz_komp_mm', kind='stable').to_csv(cikti + '_parca1.csv', index=False)
        savemat(cikti + '_parca1.mat', {'pencere': np.array(pencere), 'pencereAlt': pencereAlt,
                                        'kaynakDosya': dosyaB})

        sira = np.argsort(dzB, kind='stable')
        dzSirali = dzB[sira]
        renk = zc.lines(nAlan)

        def ciz_parca1(ax):
            for a in range(nAlan):
                ax.plot(dzSirali, nT[sira, a], '-o', color=renk[a], label='Alan %d T' % (a + 1))
                ax.plot(dzSirali, nS[sira, a], '--s', color=renk[a], label='Alan %d S' % (a + 1))
            ax.grid(True, alpha=0.3)
            zc.yline(ax, 1 - ayar['mtfDusus'], 'r--', 'MTF esigi')
            zc.xline(ax, izinStrok, 'r--', 'strok')
            zc.xline(ax, -izinStrok, 'r--')
            zc.xline(ax, pencere[0], 'g-', lw=2)
            zc.xline(ax, pencere[1], 'g-', 'kabul penceresi', lw=2)
            ax.set_xlabel(r'Kompanzator hareketi $\Delta z_{komp}$ [mm]')
            ax.set_ylabel(r'MTF / MTF$_{nominal}$')
            ax.set_title('Kapasite: kompanzasyon sonrasi MTF @ %.3f %s (%g x Nyquist)'
                         % (fOlc, birim, ayar['mtfFrek']), fontsize=10)

        fig, ax = plt.subplots(num='Parca 1 - Normalize MTF', figsize=(10, 5))
        ciz_parca1(ax)
        ax.legend(loc='center left', bbox_to_anchor=(1.02, 0.5), fontsize=8)
        zc.resim_kaydet(fig, cikti + '_parca1_MTF.png')
        cizimler.append(ciz_parca1)
    else:
        if B['pencere'] is not None:
            pencere = sorted(B['pencere'])
            pencereAlt = B['pencereAlt']
        else:
            matDosya = cikti + '_parca1.mat'
            if not os.path.isfile(matDosya):
                zc.hata_cik('Parca 1 atlandi ama %s yok. Bu tasarim icin once B calistir = True ile calistir '
                            '(ya da B pencere\'yi elle doldur).' % matDosya)
            k1 = loadmat(matDosya)
            if 'egim' in k1:
                zc.hata_cik('%s eski surumle (diyoptri cinsinden) kaydedilmis. '
                            'B calistir = True ile Parca 1\'i tekrar calistir.' % matDosya)
            pencere = [float(v) for v in np.ravel(k1['pencere'])]
            pencereAlt = bool(np.ravel(k1['pencereAlt'])[0])
            print('\nParca 1 sonucu okundu: %s (kaynak: %s)' % (matDosya, _mat_metin(k1.get('kaynakDosya'))))
        print('\nParca 1 atlandi. Kabul penceresi = [%+.4f %+.4f] mm' % tuple(pencere))

    # ===================== PARCA 2: IHTIYAC =====================
    if not A['calistir']:
        print('\nParca 2 atlandi.')
        zc.kapat(TheApplication)
        plt.show()
        return
    print('\n========== PARCA 2: MONTE CARLO DOSYALARI (Dosya A) ==========')
    if not TheSystem.LoadFile(os.path.join(klasor, dosyaA), False):
        zc.hata_cik('Dosya A acilamadi: %s' % dosyaA)

    kA = A['kompOnSurf']
    if kA == 0:
        bul = compBul(TheSystem)
        if len(bul) != 1:
            zc.hata_cik('Dosya A\'da (nominal) kompanzator otomatik bulunamadi: %d aday (%s). '
                        'A kompOnSurf\'a NOMINAL dosyadaki kompanzator yuzey numarasini elle gir.' % (len(bul), bul))
        kA = bul[0]
    Tnom = TheSystem.LDE.GetSurfaceAt(kA).Thickness
    print('Dosya A (nominal): Kompanzator (on dummy) = %d | nominal kalinlik = %.4f mm' % (kA, Tnom))

    nMC = len(mc)
    print('%d MC dosyasi bulundu: %s\n' % (nMC, klasor))

    dzA = np.full(nMC, np.nan)
    kMCilk = None   # MC dosyalarinda bulunan kompanzator yuzeyi (ilk gecerli dosya)
    for k, ad_ in enumerate(mc):
        if not TheSystem.LoadFile(os.path.join(klasor, ad_), False):
            zc.uyari('Acilamadi: %s' % ad_)
            continue
        # MC dosyasinda kompanzator = tek degisken kalinlik (yuzey numarasi nominalden farkli)
        kMC = zc.degisken_kalinlik_bul(TheSystem.LDE)
        if len(kMC) != 1:
            zc.uyari('%s: %d degisken kalinlik bulundu (%s), tek kompanzator bekleniyordu; atlandi.'
                     % (ad_, len(kMC), kMC))
            continue
        if kMCilk is None:
            kMCilk = kMC[0]
        dzA[k] = TheSystem.LDE.GetSurfaceAt(kMC[0]).Thickness - Tnom
        if (k + 1) % 50 == 0 or k + 1 == nMC:
            print('  %d / %d okundu' % (k + 1, nMC))
    zc.kapat(TheApplication)
    print('MC dosyalarinda kompanzator yuzeyi (tek degisken kalinlik) = %s' % kMCilk)

    gecerli = ~np.isnan(dzA)
    if not gecerli.any():
        zc.hata_cik('Hicbir MC dosyasinda tek degisken kalinlik (kompanzator) bulunamadi.')
    dzA = dzA[gecerli]
    mcAd = [m for m, g in zip(mc, gecerli) if g]
    icinde = (dzA >= pencere[0]) & (dzA <= pencere[1])   # Parca 1 ile ayni isaret kurali
    absDz = np.abs(dzA)

    st = dict(ort=dzA.mean(), sigma=zc.std1(dzA), p95=zc.yuzdelik(absDz, 95), max=absDz.max(),
              icinde=icinde.mean() * 100)

    def logYaz(fmt, *args):
        """Metni ekrana yazar ve PDF raporu icin saklar"""
        m = fmt % args
        print(m, end='')
        sonucLog.append(m)

    logYaz('\n===== KOMPANZATOR HAREKETI (%d MC kosusu) =====\n', dzA.size)
    logYaz('Kabul penceresi   : %+.4f ... %+.4f mm\n', pencere[0], pencere[1])
    logYaz('Ortalama          : %+.4f mm\n', st['ort'])
    logYaz('Std sapma (1s)    : %.4f mm\n', st['sigma'])
    logYaz('%%95 |dz|          : %.4f mm\n', st['p95'])
    logYaz('En buyuk |dz|     : %.4f mm (+ termal %.2f = %.4f / strok %.2f)\n',
           st['max'], ayar['termal'], st['max'] + ayar['termal'], ayar['strok'])
    logYaz('Pencere icinde kalan kosu orani: %%%.1f\n', st['icinde'])

    # ===================== KARAR =====================
    logYaz('\n===== KARAR =====\n')
    strokOK = st['max'] + ayar['termal'] <= ayar['strok']
    if st['icinde'] == 100 and strokOK:
        logYaz('EVET: Tum MC kosularinda kompanzator hareketi kabul penceresinin icinde.\n')
    elif st['icinde'] >= 95 and strokOK:
        logYaz('BUYUK OLCUDE EVET: Kosularin %%%.1f\'i pencere icinde. Disaridakileri kontrol et.\n', st['icinde'])
    elif pencereAlt:
        logYaz('BELIRSIZ: Bazi kosular bilinen pencerenin disinda ama pencere tarama sinirina dayanmisti.\n'
               'Parca 1\'de B guc araligini genisletip tekrar calistir.\n')
    else:
        logYaz('HAYIR: Gereken kompanzator hareketi kompanzatorun kapasitesini asiyor (pencere icinde %%%.1f).\n'
               'Sensitivity raporunda en buyuk kompanzator degerini veren toleranslari sikilastir ya da stroku artir.\n',
               st['icinde'])
    if not strokOK:
        logYaz('UYARI: Kompanzator hareketi + termal pay stroku asiyor.\n')

    pd.DataFrame({'Dosya': mcAd, 'dz_komp_mm': dzA, 'Pencere_Icinde': icinde}).to_csv(cikti + '_parca2.csv', index=False)
    print('\nCiktilar yazildi: %s' % ciktiKlasor)

    # ===================== GRAFIKLER (PARCA 2) =====================
    nBin = max(10, int(round(np.sqrt(dzA.size))))

    def ciz_dagilim(ax):
        zc.histogram(ax, dzA, n_bin=nBin)
        ax.grid(True, alpha=0.3)
        zc.xline(ax, pencere[0], 'g-', lw=2)
        zc.xline(ax, pencere[1], 'g-', 'kabul penceresi', lw=2)
        zc.xline(ax, -st['p95'], 'm--')
        zc.xline(ax, st['p95'], 'm--', '%95')
        ax.set_xlabel(r'Kompanzator hareketi $\Delta z_{komp}$ [mm]')
        ax.set_ylabel('Kosu sayisi')
        ax.set_title('Ihtiyac vs kapasite: %%%.1f pencere icinde' % st['icinde'], fontsize=10)

    def ciz_hareket(ax):
        ax.plot(np.arange(1, dzA.size + 1), dzA, '.', markersize=6)
        ax.grid(True, alpha=0.3)
        zc.yline(ax, izinStrok, 'r--', 'strok (termal dusulmus)')
        zc.yline(ax, -izinStrok, 'r--')
        zc.yline(ax, pencere[0], 'g-', lw=1.5)
        zc.yline(ax, pencere[1], 'g-', 'kabul penceresi', lw=1.5)
        ax.set_xlabel('MC kosusu')
        ax.set_ylabel(r'$\Delta z_{komp}$ [mm]')
        ax.set_title('Her MC kosusunda kompanzator hareketi', fontsize=10)

    for ciz, ad_, png in ((ciz_dagilim, 'Parca 2 - Kompanzator hareketi dagilimi', '_parca2_dagilim.png'),
                          (ciz_hareket, 'Parca 2 - Kompanzator hareketi', '_parca2_hareket.png')):
        fig, ax = plt.subplots(num=ad_)
        ciz(ax)
        zc.resim_kaydet(fig, cikti + png)
        cizimler.append(ciz)

    # ===================== PDF RAPOR =====================
    try:
        fNyqR, birimR = nyquist()
        dosyaBMetin = dosyaB if dosyaB else '(Parça 1 bu koşuda çalışmadı; kayıtlı pencere kullanıldı)'

        ozet = [
            'Tarih:                 %s' % zc.simdi(),
            'Klasör:                %s' % klasor,
            'Dosya A (nominal):     %s' % dosyaA,
            'Dosya B (paraxial):    %s' % dosyaBMetin,
            'MC dosyaları:          %s*  (geçerli: %d / %d)' % (A['mcOnek'], dzA.size, nMC),
            '',
            'AYARLAR',
            'Kompanzatör stroku:    ±%.3f mm  (termal pay ±%.3f mm, toleranslara kalan ±%.3f mm)'
            % (ayar['strok'], ayar['termal'], izinStrok),
            'Piksel aralığı:        %g µm   Nyquist: %.3f %s' % (ayar['pikselUm'], fNyqR, birimR),
            'MTF koşulu:            %g x Nyquist frekansında, hatasız değerin en fazla %%%g altı'
            % (ayar['mtfFrek'], 100 * ayar['mtfDusus']),
            '',
            'PARÇA 1 SONUCU',
            'Kabul penceresi:       %+.4f ... %+.4f mm (kompanzatör hareketi)' % tuple(pencere),
            'Pencereyi sınırlayan:  %s' % sinirMetin,
            '',
            'PARÇA 2 SONUCU VE KARAR (program çıktısı)',
        ]
        ozet += ''.join(sonucLog).strip().splitlines()
        ozetSayfa = zc.text_page('AFOKAL TOLERANS ANALİZİ RAPORU', ozet, 'Courier New', 8.5)

        yontem = [
            'AMAÇ',
            'Bu analiz şu soruya cevap arar: Afokal grubun (extender) toleranslardan kaynaklanan bozulmasını '
            'objektifteki odak kompanzatörü düzeltmeye yetiyor mu? Soru iki parçada ele alınır: kompanzatörün '
            'ne kadarını düzeltebildiği (kapasite) ve toleransların ne kadar düzeltme gerektirdiği (ihtiyaç). '
            'Tüm sonuçlar kompanzatör hareketi (mm) cinsindendir.',
            '',
            'DOSYALAR',
            '•  Dosya B: Tasarımın, kolime boşluğa (extender ile objektif arasına) bir Paraxial yüzey eklenmiş kopyası.',
            '•  Dosya A: Monte Carlo analizinin koşulduğu nominal dosya.',
            '•  MC dosyaları: Zemax\'in Monte Carlo sırasında kaydettiği, kompanzatörü optimize edilmiş dosyalar.',
            '',
            'PARÇA 1 – KAPASİTE (Dosya B)',
            'Paraxial yüzeyin gücü adım adım değiştirilir. Bu, extender\'ın çıkışının kolime olmaktan çıkmasını, '
            'yani afokalliğin bozulmasını taklit eder; yalnızca odak hatası üretir, başka aberasyon katmaz. '
            'Her adımda kompanzatör yeniden optimize edilir ve iki değer okunur: kompanzatörün ne kadar hareket '
            'ettiği ve MTF.',
            'Her adım iki koşula göre değerlendirilir: (1) Hareket, stroktan termal pay düşüldükten sonra '
            'kalan ±%.3f mm\'yi aşmamalı. (2) %g x Nyquist frekansındaki MTF, tüm fieldlerde ve iki yönde (T, S), '
            'hatasız durumdaki değerin en fazla %%%g altına düşmeli. Hatasız durumdan başlayıp iki koşul da '
            'sağlandığı sürece iki yöne genişleyen kompanzatör hareketi aralığı "kabul penceresi"dir.'
            % (izinStrok, ayar['mtfFrek'], 100 * ayar['mtfDusus']),
            '',
            'PARÇA 2 – İHTİYAÇ (Dosya A ve MC dosyaları)',
            'Dosya A\'dan kompanzatörün nominal kalınlığı okunur. Her MC dosyası açılır ve kompanzatörün o '
            'dosyadaki değeri okunur; hareket = MC değeri − nominal değerdir. Toleranslama MC dosyalarına yeni '
            'yüzeyler (coordinate break) eklediği için yüzey numaraları nominal dosyadan farklıdır; bu yüzden '
            'kompanzatör her MC dosyasında kalınlığı variable olan tek yüzey olarak ayrı bulunur. Bu parçada '
            'optimizasyon ve MTF hesabı yapılmaz.',
            '',
            'KARAR',
            'MC dosyalarındaki kompanzatör hareketleri kabul penceresiyle karşılaştırılır. Hepsi pencere içindeyse '
            've strok yetiyorsa sonuç EVET; en az %95\'i içindeyse BÜYÜK ÖLÇÜDE EVET; pencere tarama sınırına '
            'dayanmışsa BELİRSİZ; aksi halde HAYIR\'dır.',
        ]
        yontemSayfa = zc.text_page('1. ANALİZ YÖNTEMİ', yontem, 'Arial', 10)

        yorum = [
            'KABUL PENCERESİ NASIL OKUNUR?',
            'Pencere, kompanzatörün MTF\'i bozmadan ve stroku aşmadan düzeltebildiği hareket aralığıdır. '
            'Bu analizde pencere %+.4f ... %+.4f mm; pencereyi sınırlayan: %s.' % (pencere[0], pencere[1], sinirMetin),
            '•  Sınırlayan "strok" ise kompanzatör optik olarak daha fazlasını düzeltebiliyor, ama mekanik hareket '
            'yetmiyor demektir. Stroku artırmak pencereyi genişletir.',
            '•  Sınırlayan "MTF" ise kompanzatör lensi çok hareket ettiğinde sistemin aberasyon dengesi bozuluyor '
            'demektir. Bu durumda stroku artırmak işe yaramaz.',
            '•  "Tarama sınırı" yazıyorsa pencere taranan aralığın ucuna dayanmıştır; gerçek pencere daha geniştir. '
            'B guc aralığı genişletilip analiz tekrarlanmalıdır.',
            '',
            'KOMPANZATÖR HAREKETİ İSTATİSTİKLERİ',
            'Bu analizde %d MC dosyasında en büyük hareket %.4f mm, dosyaların %%95\'inin altında kaldığı '
            'hareket %.4f mm, ortalama %+.4f mm, standart sapma %.4f mm\'dir. Dosyaların %%%.1f\'i pencere içindedir.'
            % (dzA.size, st['max'], st['p95'], st['ort'], st['sigma'], st['icinde']),
            '•  Ortalama sıfırdan belirgin uzaksa nominal dosyadaki kompanzatör tam optimumda değildir; tüm '
            'hareketlerde sabit bir kayma vardır.',
            '•  En büyük hareket + termal pay stroku aşıyorsa rapor ayrıca uyarı verir.',
            '',
            'KARARIN ANLAMI VE SINIRLARI',
            'EVET kararı şunu söyler: toleransların gerektirdiği kompanzatör hareketi stroka sığıyor ve kompanzatör '
            'o kadar hareket ettiğinde kendi başına MTF\'i bozmuyor. Bu GEREKLİ bir koşuldur, YETERLİ değildir:',
            '•  Parça 1 yalnızca saf odak hatasını sınar. Toleransların ürettiği koma, astigmatizma ve küresel '
            'aberasyonu kompanzatör düzeltemez; bunlar bu analizde görünmez. Kompanzasyon sonrası gerçek performans '
            'için MC dosyalarının MTF yield analizine (MTF_Yield_Analysis veya bu kodun V2 sürümü) bakılmalıdır.',
            '•  Sonuç, Monte Carlo\'ya hangi toleransların konduğuna bağlıdır. Yalnızca extender\'ın etkisini görmek '
            'için MC yalnızca extender toleranslarıyla koşulmuş olmalıdır; tüm sistem toleranslarıyla koşulduysa '
            'kompanzatör hareketi objektifin hatalarını da içerir.',
            '',
            'GRAFİKLER NASIL OKUNUR?',
            '•  Kapasite grafiği (Parça 1): Yatay eksen kompanzatör hareketi, dikey eksen hatasız duruma göre '
            'normalize MTF\'tir (1 = değişim yok). Her renk bir field; düz çizgi T, kesikli çizgi S. Kırmızı yatay '
            'çizgi MTF eşiği, kırmızı dikey çizgiler strok, yeşil dikey çizgiler kabul penceresidir. Eğriler 1\'e '
            'yakın ve yataysa kompanzatör odak hatasını temiz düzeltiyor demektir.',
            '•  Hareket dağılımı (Parça 2): MC dosyalarındaki kompanzatör hareketlerinin histogramı. Dağılımın '
            'tamamı yeşil çizgilerin (pencere) arasındaysa ihtiyaç kapasitenin içindedir. Mor kesikli çizgiler '
            '%95 sınırını gösterir.',
            '•  Her MC koşusunda hareket (Parça 2): Her nokta bir MC dosyasıdır. Kırmızı çizgilerin (strok) dışına '
            'çıkan noktalar kompanzatörün mekanik olarak yetişemediği durumlardır.',
        ]
        yorumSayfa = zc.text_page('2. SONUÇLARIN YORUMU', yorum, 'Arial', 10)

        sayfalar = [ozetSayfa, yontemSayfa, yorumSayfa] + zc.grafik_sayfalari(cizimler)
        zc.pdf_yaz(sayfalar, cikti + '_rapor.pdf', 'Afokal Tolerans Analizi  |  %s' % dosyaA)
    except Exception as raporHata:
        zc.uyari('PDF rapor olusturulamadi (analiz sonuclari ve grafikler yazildi): %s' % raporHata)

    plt.show()


# ===================== YARDIMCI FONKSIYONLAR =====================
def nyquist():
    if ayar['ters']:
        return ayar['efl'] / (2 * ayar['pikselUm']), 'cycles/mrad'
    return 1000 / (2 * ayar['pikselUm']), 'lp/mm'


def compBul(TheSystem):
    """TDE'deki COMP operandlarindan kalinlik kompanzatorlerini bulur (kod = 0).
    Bu numara sadece NOMINAL dosya icin gecerlidir; MC dosyalarinda kompanzator
    her dosyada tek degisken kalinlik olarak ayri bulunur."""
    n = []
    try:
        TDE = TheSystem.TDE
        for i in range(1, TDE.NumberOfOperands + 1):
            op = TDE.GetOperandAt(i)
            if zc.ad(op.Type).upper() == 'COMP' and float(op.Param2) == 0:
                n.append(int(op.Param1))
    except Exception as hata:
        zc.uyari('COMP otomatik okunamadi (%s).' % hata)
        n = []
    # Yedek: COMP okunamadiysa nominal dosyadaki tek degisken kalinlik
    if not n:
        d = zc.degisken_kalinlik_bul(TheSystem.LDE)
        if len(d) == 1:
            n = d
            print('COMP operandi okunamadi; nominal dosyadaki tek degisken kalinlik kullanildi (yuzey %d).' % d[0])
    return n


def _mat_metin(v):
    try:
        return zc.mat_metin_listesi(v)[0]
    except Exception:
        return '?'


if __name__ == '__main__':
    main()
