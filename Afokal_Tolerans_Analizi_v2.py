"""AFOKAL TOLERANS ANALIZI - V2 (ZOS-API, Python)

"Afokal grubun (extender) bozulmasini objektifteki kompanzatorle tolere
edebilir miyim?" sorusunu uc ayri kontrolle cevaplar. Kompanzatorle ilgili
tum sonuclar KOMPANZATOR HAREKETI [mm] cinsindendir.

 PARCA 1 - KAPASITE (Dosya B, paraxial yuzeyli dosya)
   Kolime bosluktaki Paraxial yuzeyin gucu adim adim degistirilerek yapay
   afokallik hatasi (saf odak hatasi) verilir. Her adimda kompanzator
   optimize edilir; kompanzatorun hareketi (dz) ve MTF okunur.
   Cikti: kabul penceresi [mm] = kompanzatorun, hem strok hem MTF kosulunu
   saglayarak duzeltebildigi hareket araligi.

 PARCA 2 - IHTIYAC VE SONUC (Dosya A'nin Monte Carlo dosyalari)
   Her MC_T*.zmx dosyasi acilir ve iki sey okunur:
     - kompanzatorun hareketi: dz = MC degeri - nominal deger [mm]
     - dosyanin GERCEK MTF'i (kompanzasyon sonrasi kalan performans)
   Kompanzator her MC dosyasinda ayri bulunur (tek DEGISKEN kalinlik):
   toleranslama MC dosyalarina coordinate break ekledigi icin yuzey
   numaralari nominal dosyadan farklidir.

 KARAR - uc kontrol:
   1) STROK    : gereken hareket + termal pay stroka sigiyor mu?
   2) KAPASITE : gereken hareket Parca 1 penceresinin icinde mi? (kompanzator
                 o kadar hareket ettiginde kendi basina MTF'i bozmuyor mu?)
   3) MTF      : MC dosyalarinin kompanzasyon sonrasi MTF'i sarti sagliyor mu?
   1 ve 2 gerekli kosullardir; asil sonucu 3 verir. Kompanzator sadece odak
   hatasini duzeltir; toleranslarin urettigi koma/astigmatizma 3'te gorunur.

 V1'DEN FARKLARI
   - MTF'e tek frekans yerine birden fazla frekansta bakilir (varsayilan
     Nyquist/2 ve Nyquist). Nyquist'te MTF dusuk oldugu icin tek basina
     guvenilir bir olcut degildir.
   - Parca 1 MTF kosuluna sadece Nyquist/2'de bakilir (B kosulFrek);
     Nyquist sadece raporlanir. Izin verilen dusus = max(goreli dusus x
     nominal MTF, mutlak alt sinir). Mutlak alt sinir, dusuk MTF'te hesap
     gurultusunun pencereyi belirlemesini onler.
   - Parca 2'de MC dosyalarinin gercek MTF'i hesaplanir ve karara girer.
   - Karar uc kontrolu ayri ayri raporlar.

ONEMLI: Sonuc, Monte Carlo'ya hangi toleranslari koyduguna baglidir. Sadece
   extender'in etkisini gormek icin MC sadece extender toleranslariyla
   kosulmus olmalidir; tum sistem toleranslariyla kosulduysa kompanzator
   hareketi ve MTF objektifin hatalarini da icerir.

DOSYALAR: Kod calisinca bir klasor sectirir ve dosyalari oradan kendisi bulur:
   - MC dosyalari : adi A['mcOnek'] ("MC_T") ile baslayan .zmx dosyalari
   - Dosya B      : adi "MC_" ile baslamayan ve Paraxial yuzey iceren .zmx
   - Dosya A      : adi "MC_" ile baslamayan ve Paraxial yuzey icermeyen .zmx
                    (MC'nin kosuldugu nominal dosya)
   Ayni turden birden fazla dosya varsa listeden sectirilir.
   Ciktilar secilen klasorde "AFOKAL TOLERANS ANALIZI V2" klasorune yazilir.

DOSYA B HAZIRLIGI: Kolime bosluga Paraxial yuzey eklenmis (f = 1e10 mm).
   Kompanzatorun on kalinligi degisken, arka kalinligi pickup -1. Baska
   degisken yok. Merit function hazir (optimizasyon onunla yapilir).

CIKTI: CSV tablolari, grafik resimleri (PNG) ve A4 sayfalardan olusan PDF rapor
   (<cikti>_rapor.pdf): ozet ve sonuclar, analiz yontemi, sonuclarin yorumu, grafikler.

MATLAB surumu: Afokal_Tolerans_Analizi_v2.m (matlab branch'i)
"""

import os
import time

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.io import loadmat, savemat

import zos_common as zc

# ===================== KULLANICI AYARLARI =====================
# ---------- Genel ----------
ayar = dict(
    ters=True,          # True: ters tasarim (Afocal Image Space, MTF cycles/mrad)
    efl=239.5,          # [mm] tum sistemin EFL'si (sadece ters=True icin)
    pikselUm=15,        # dedektor piksel araligi [um]
    strok=0.50,         # [mm] kompanzatorun toplam mekanik stroku, +/-
    termal=0.00,        # [mm] bu stroktan termal duzeltme icin ayrilan pay, +/-
    mtfFrek=[0.5, 1.0], # MTF'e bakilacak frekanslar (Nyquist'in kati)
    cekirdek=8,         # optimizasyon cekirdek sayisi
    cikti='afokal_tolerans_v2',   # cikti dosyalarinin on adi
)

# ---------- PARCA 1: Dosya B (paraxial tarama) ----------
B = dict(
    calistir=True,      # True : tarama yap, pencereyi BU tasarimdan hesapla
                        # False: tarama yapma, onceki kosunun kaydettigi sonucu kullan
    paraxSurf=0,        # 0 = otomatik (dosyadaki tek Paraxial yuzey)
    kompOnSurf=0,       # 0 = otomatik (dosyadaki tek DEGISKEN kalinlik = on dummy)
    guc=np.linspace(-0.5, 0.5, 21),   # Paraxial yuzeye verilecek guc adimlari [1/m]
                        # (sadece tarama girdisi: f_paraxial = 1000/guc mm. Sonuclar mm cinsindendir.
                        #  Pencere tarama sinirina dayanirsa araligi genislet.)
    kosulFrek=[0.5],    # MTF dusus kosulunun bakildigi frekans(lar), Nyquist'in kati (0.5 = Nyquist/2).
                        # ayar mtfFrek icinde olmali. Diger frekanslar sadece raporlanir.
    mtfDusus=0.05,      # kabul edilen GORELI MTF dususu (0.05 = nominal MTF'in %5'i)
    mtfDususMin=0.01,   # kabul edilen en kucuk MUTLAK MTF dususu (gurultuye karsi alt sinir)
    # calistir = False iken: Parca 1 her kosuda sonucunu cikti klasorundeki <cikti>_parca1.mat
    # dosyasina kaydeder, kod onu okur. Elle vermek istersen (None = .mat dosyasindan oku):
    pencere=None,       # [mm] kompanzator hareketi penceresi, ornek [-0.20, 0.20]
    pencereAlt=False,   # True: pencere tarama sinirina dayanmisti
)

# ---------- PARCA 2: Dosya A (Monte Carlo dosyalari) ----------
A = dict(
    calistir=True,
    mcOnek='MC_T',      # Zemax'in kaydettigi MC dosyalarinin on eki
    kompOnSurf=0,       # NOMINAL dosyadaki kompanzator yuzeyi; 0 = otomatik (TDE'deki COMP operandi)
    mtfHesapla=True,    # True: her MC dosyasinin MTF'ini hesapla (kontrol 3). False: sadece hareket (hizli)
    mtfSart=None,       # her frekans icin en dusuk kabul edilen MTF (en kotu alan, T/S),
                        # ayar mtfFrek ile ayni sirada, ornek [0.30, 0.10]. None = sart yok, sadece raporla
    verimHedef=90,      # [%] sartlari saglamasi istenen MC dosyasi orani
)


def main():
    zc.stil_ayarla()

    izinStrok = ayar['strok'] - ayar['termal']   # toleranslara kalan strok
    if izinStrok <= 0:
        zc.hata_cik('termal, strok\'tan kucuk olmali.')
    mtfFrek = list(ayar['mtfFrek'])
    nFrek = len(mtfFrek)
    kosulVar = np.array([any(abs(f - k) <= 1e-9 * max(1, abs(f), abs(k)) for k in B['kosulFrek'])
                         for f in mtfFrek])        # kosula giren frekanslar
    if not kosulVar.any() or kosulVar.sum() != len(set(B['kosulFrek'])):
        zc.hata_cik('B kosulFrek icindeki her frekans ayar mtfFrek icinde de olmali.')
    mtfSart = A['mtfSart']
    if mtfSart is not None and len(mtfSart) != nFrek:
        zc.hata_cik('A mtfSart, ayar mtfFrek ile ayni sayida deger icermeli (%d).' % nFrek)

    # ===================== KLASOR SECIMI =====================
    klasor = zc.uigetdir('Zemax klasorunu sec (Dosya A, Dosya B ve MC dosyalari)')
    if klasor is None:
        return

    ciktiKlasor = zc.klasor_olustur(os.path.join(klasor, 'AFOKAL TOLERANS ANALIZI V2'))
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

    fNyq, birim = nyquist()
    frek = np.array(mtfFrek) * fNyq                    # MTF'e bakilan frekanslar
    frekAd = ['%.2g x Nyquist' % f for f in mtfFrek]  # grafik ve tablo etiketleri
    print('Nyquist: %.3f %s | MTF frekanslari: %s' % (fNyq, birim, ', '.join(frekAd)))

    cizimler = []       # PDF rapora girecek grafikler
    sonucLog = []       # PDF rapora girecek sonuc metni
    sinirMetin = '-'    # kabul penceresini sinirlayan kosul

    def logYaz(fmt, *args):
        """Metni ekrana yazar ve PDF raporu icin saklar"""
        m = fmt % args
        print(m, end='')
        sonucLog.append(m)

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

        nAlan = TheSystem.SystemData.Fields.NumberOfFields
        guc = np.unique(np.r_[np.ravel(B['guc']), 0.0])   # [1/m], 0 = hatasiz durum
        n = guc.size
        i0 = int(np.flatnonzero(guc == 0)[0])
        with np.errstate(divide='ignore'):
            fPar = 1000 / guc
        fPar[i0] = 1e10                    # Paraxial yuzeyin odak uzakligi [mm]
        dzB = np.full(n, np.nan)
        mtfT = np.full((n, nFrek, nAlan), np.nan)
        mtfS = np.full((n, nFrek, nAlan), np.nan)
        print('Alan: %d | Tarama noktasi: %d\n' % (nAlan, n))

        # --- Tarama ---
        for k in range(n):
            parCell.DoubleValue = float(fPar[k])
            sK.Thickness = T0                 # her adimda nominalden basla
            zc.optimize_et(TheSystem, ayar['cekirdek'])
            dzB[k] = sK.Thickness - T0
            mT, mS = zc.mtf_tek_frekans(TheSystem, frek, nAlan)
            mtfT[k], mtfS[k] = mT, mS
            enKotu = np.minimum(mT.min(axis=1), mS.min(axis=1))
            print('adim %2d / %d | f_paraxial = %+12.1f mm | dz = %+8.4f mm | en kotu MTF: %s'
                  % (k + 1, n, fPar[k], dzB[k], ' / '.join('%.3f' % v for v in enKotu)))

        # --- Pencere (kompanzator hareketi cinsinden) ---
        dzB = dzB - dzB[i0]
        nomT = mtfT[i0]                     # nFrek x nAlan
        nomS = mtfS[i0]
        # Izin verilen dusus: goreli dusus, ama en az mutlak alt sinir kadar
        izinT = np.maximum(B['mtfDusus'] * nomT, B['mtfDususMin'])
        izinS = np.maximum(B['mtfDusus'] * nomS, B['mtfDususMin'])

        okMTF = np.zeros(n, bool)
        mtfMin = np.full((n, nFrek), np.nan)   # en kotu alan ve yon (T/S)
        for k in range(n):
            vT, vS = mtfT[k], mtfS[k]
            # Kosul sadece B kosulFrek frekanslarinda aranir (varsayilan Nyquist/2)
            dT = nomT[kosulVar] - vT[kosulVar]
            dS = nomS[kosulVar] - vS[kosulVar]
            okMTF[k] = bool(np.all(dT <= izinT[kosulVar]) and np.all(dS <= izinS[kosulVar]))
            mtfMin[k] = np.minimum(vT.min(axis=1), vS.min(axis=1))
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
        for q in range(nFrek):
            T1['MTFmin_%s' % frekEtiket(mtfFrek[q])] = mtfMin[:, q]
        for q in range(nFrek):
            for a in range(nAlan):
                T1['MTF_T_alan%d_%s' % (a + 1, frekEtiket(mtfFrek[q]))] = mtfT[:, q, a]
                T1['MTF_S_alan%d_%s' % (a + 1, frekEtiket(mtfFrek[q]))] = mtfS[:, q, a]
        T1.sort_values('dz_komp_mm', kind='stable').to_csv(cikti + '_parca1.csv', index=False)
        savemat(cikti + '_parca1.mat', {'pencere': np.array(pencere), 'pencereAlt': pencereAlt,
                                        'kaynakDosya': dosyaB, 'surum': 2})

        sira = np.argsort(dzB, kind='stable')
        dzSirali = dzB[sira]
        renk = zc.lines(nFrek)

        def ciz_parca1(ax):
            for q in range(nFrek):
                ax.plot(dzSirali, mtfMin[sira, q], '-o', color=renk[q], lw=1.5, label=frekAd[q])
            ax.grid(True, alpha=0.3)
            zc.xline(ax, izinStrok, 'r--', 'strok')
            zc.xline(ax, -izinStrok, 'r--')
            zc.xline(ax, pencere[0], 'g-', lw=2)
            zc.xline(ax, pencere[1], 'g-', 'kabul penceresi', lw=2)
            ax.set_xlabel(r'Kompanzator hareketi $\Delta z_{komp}$ [mm]')
            ax.set_ylabel('MTF (en kotu alan, T/S)')
            ax.set_title('Kapasite: saf odak hatasi kompanze edildikten sonra kalan MTF', fontsize=10)

        fig, ax = plt.subplots(num='Parca 1 - Kompanzasyon sonrasi MTF')
        ciz_parca1(ax)
        ax.legend(loc='best')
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
            pencere = [float(v) for v in np.ravel(k1['pencere'])]
            pencereAlt = bool(np.ravel(k1['pencereAlt'])[0])
            try:
                kaynak = zc.mat_metin_listesi(k1['kaynakDosya'])[0]
            except Exception:
                kaynak = '?'
            print('\nParca 1 sonucu okundu: %s (kaynak: %s)' % (matDosya, kaynak))
        print('\nParca 1 atlandi. Kabul penceresi = [%+.4f %+.4f] mm' % tuple(pencere))

    # ===================== PARCA 2: IHTIYAC VE SONUC =====================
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
    nAlanA = TheSystem.SystemData.Fields.NumberOfFields
    print('Dosya A (nominal): Kompanzator (on dummy) = %d | nominal kalinlik = %.4f mm' % (kA, Tnom))

    # Nominal dosyanin MTF'i (karsilastirma icin)
    nomMin = np.full(nFrek, np.nan)
    if A['mtfHesapla']:
        mT, mS = zc.mtf_tek_frekans(TheSystem, frek, nAlanA)
        nomMin = np.minimum(mT.min(axis=1), mS.min(axis=1))
        print('Nominal MTF (en kotu alan, T/S): %s'
              % ' | '.join('%s = %.3f' % (a, v) for a, v in zip(frekAd, nomMin)))

    nMC = len(mc)
    print('%d MC dosyasi bulundu: %s\n' % (nMC, klasor))

    dzA = np.full(nMC, np.nan)
    mcMin = np.full((nMC, nFrek), np.nan)   # her MC dosyasinin MTF'i (en kotu alan, T/S)
    kMCilk = None                           # MC dosyalarinda bulunan kompanzator yuzeyi (ilk gecerli dosya)
    tBas = time.time()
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

        if A['mtfHesapla']:
            mT, mS = zc.mtf_tek_frekans(TheSystem, frek, nAlanA)
            mcMin[k] = np.minimum(mT.min(axis=1), mS.min(axis=1))
        if (k + 1) % 25 == 0 or k + 1 == nMC:
            print('  %d / %d tamamlandi (%.0f s)' % (k + 1, nMC, time.time() - tBas))
    zc.kapat(TheApplication)
    print('MC dosyalarinda kompanzator yuzeyi (tek degisken kalinlik) = %s' % kMCilk)

    gecerli = ~np.isnan(dzA)
    if A['mtfHesapla']:
        gecerli &= np.all(~np.isnan(mcMin), axis=1)
    if not gecerli.any():
        zc.hata_cik('Hicbir MC dosyasindan gecerli sonuc alinamadi.')
    dzA = dzA[gecerli]
    mcMin = mcMin[gecerli]
    mcAd = [m for m, g in zip(mc, gecerli) if g]
    nGec = dzA.size

    # --- Dosya bazinda uc kontrol ---
    okStrokA = np.abs(dzA) + ayar['termal'] <= ayar['strok']
    okPencere = (dzA >= pencere[0]) & (dzA <= pencere[1])   # Parca 1 ile ayni isaret kurali
    sartVar = A['mtfHesapla'] and mtfSart is not None
    okMtfA = np.all(mcMin >= np.array(mtfSart)[None, :], axis=1) if sartVar else np.ones(nGec, bool)

    st = dict(dzOrt=dzA.mean(), dzSigma=zc.std1(dzA), dzP95=zc.yuzdelik(np.abs(dzA), 95),
              dzMax=np.abs(dzA).max(), strok=okStrokA.mean() * 100, pencere=okPencere.mean() * 100,
              mtf=okMtfA.mean() * 100, hepsi=(okStrokA & okPencere & okMtfA).mean() * 100)

    logYaz('\n===== KOMPANZATOR HAREKETI (%d MC kosusu) =====\n', nGec)
    logYaz('Ortalama          : %+.4f mm\n', st['dzOrt'])
    logYaz('Std sapma (1s)    : %.4f mm\n', st['dzSigma'])
    logYaz('%%95 |dz|          : %.4f mm\n', st['dzP95'])
    logYaz('En buyuk |dz|     : %.4f mm (+ termal %.2f = %.4f / strok %.2f)\n',
           st['dzMax'], ayar['termal'], st['dzMax'] + ayar['termal'], ayar['strok'])
    logYaz('Kabul penceresi   : %+.4f ... %+.4f mm\n', pencere[0], pencere[1])

    if A['mtfHesapla']:
        logYaz('\n===== KOMPANZASYON SONRASI MTF (en kotu alan, T/S) =====\n')
        logYaz('%-18s %10s %10s %10s %10s %10s\n', 'Frekans', 'Nominal', 'Ortalama', '%90 verim', 'En kotu', 'Sart')
        for q in range(nFrek):
            sartMetin = '%.3f' % mtfSart[q] if sartVar else '-'
            logYaz('%-18s %10.3f %10.3f %10.3f %10.3f %10s\n', frekAd[q], nomMin[q],
                   mcMin[:, q].mean(), zc.verim_degeri(mcMin[:, q], 90), mcMin[:, q].min(), sartMetin)
        logYaz('(%%90 verim: dosyalarin en az %%90\'inin sagladigi MTF)\n')

    # ===================== KARAR =====================
    logYaz('\n===== KARAR (hedef: dosyalarin en az %%%g\'i) =====\n', A['verimHedef'])
    k1ok = st['strok'] >= A['verimHedef']
    k2ok = st['pencere'] >= A['verimHedef']
    logYaz('1) STROK    : dosyalarin %%%.1f\'inde hareket + termal pay stroka sigiyor            -> %s\n',
           st['strok'], evetHayir(k1ok))
    logYaz('2) KAPASITE : dosyalarin %%%.1f\'inde hareket Parca 1 penceresinin icinde           -> %s\n',
           st['pencere'], evetHayir(k2ok))
    if pencereAlt and not k2ok:
        logYaz('              (pencere tarama sinirina dayanmisti: B guc araligini genisletip tekrar dene)\n')
    if sartVar:
        k3ok = st['mtf'] >= A['verimHedef']
        logYaz('3) MTF      : dosyalarin %%%.1f\'inde kompanzasyon sonrasi MTF sarti sagliyor         -> %s\n',
               st['mtf'], evetHayir(k3ok))
        logYaz('   Uc kontrolu birden saglayan dosya orani: %%%.1f\n', st['hepsi'])
        logYaz('\nSONUC: ')
        if k1ok and k2ok and k3ok:
            logYaz('EVET. Kompanzator hareketi yeterli ve kompanzasyon sonrasi MTF sarti sagliyor.\n')
        elif k1ok and k2ok:
            logYaz('KISMEN. Kompanzator odak hatasini duzeltmeye yetiyor, ama kompanzasyon sonrasi MTF sarti\n'
                   '       saglamiyor. Kayip, kompanzatorun duzeltemedigi aberasyonlardan (koma, astigmatizma,\n'
                   '       kuresel) geliyor: toleranslari sikilastir ya da baska bir ayar (yanal ayar, clocking) dusun.\n')
        else:
            logYaz('HAYIR. Gereken kompanzator hareketi stroku ya da kompanzatorun kapasitesini asiyor:\n'
                   '       en buyuk kompanzator hareketini veren toleranslari sikilastir ya da stroku artir.\n')
    else:
        logYaz('3) MTF      : sart girilmedi (A mtfSart bos)')
        if A['mtfHesapla']:
            logYaz('; yukaridaki MTF tablosunu kendi sartinla karsilastir.\n')
        else:
            logYaz(' ve MTF hesaplanmadi (A mtfHesapla = False).\n')
        logYaz('\nSONUC: ')
        if k1ok and k2ok:
            logYaz('Kompanzator hareketi yeterli (kontrol 1 ve 2). Bu GEREKLI kosuldur, YETERLI degildir:\n'
                   '       kompanzasyonun basarili oldugunu soylemek icin MTF sartina (kontrol 3) bakilmali.\n')
        else:
            logYaz('HAYIR. Gereken kompanzator hareketi stroku ya da kompanzatorun kapasitesini asiyor:\n'
                   '       en buyuk kompanzator hareketini veren toleranslari sikilastir ya da stroku artir.\n')

    T2 = pd.DataFrame({'Dosya': mcAd, 'dz_komp_mm': dzA, 'Strok_OK': okStrokA, 'Pencere_Icinde': okPencere})
    if A['mtfHesapla']:
        for q in range(nFrek):
            T2['MTFmin_%s' % frekEtiket(mtfFrek[q])] = mcMin[:, q]
        if sartVar:
            T2['MTF_OK'] = okMtfA
    T2.to_csv(cikti + '_parca2.csv', index=False)
    print('\nCiktilar yazildi: %s' % ciktiKlasor)

    # ===================== GRAFIKLER (PARCA 2) =====================
    nBin = max(10, int(round(np.sqrt(nGec))))

    def ciz_hareket_dagilim(ax):
        zc.histogram(ax, dzA, n_bin=nBin)
        ax.grid(True, alpha=0.3)
        zc.xline(ax, pencere[0], 'g-', lw=2)
        zc.xline(ax, pencere[1], 'g-', 'kabul penceresi', lw=2)
        zc.xline(ax, -izinStrok, 'r--')
        zc.xline(ax, izinStrok, 'r--', 'strok (termal dusulmus)')
        ax.set_xlabel(r'Kompanzator hareketi $\Delta z_{komp}$ [mm]')
        ax.set_ylabel('Kosu sayisi')
        ax.set_title('Ihtiyac vs kapasite: %%%.1f pencere icinde' % st['pencere'], fontsize=10)

    fig, ax = plt.subplots(num='Parca 2 - Kompanzator hareketi dagilimi')
    ciz_hareket_dagilim(ax)
    zc.resim_kaydet(fig, cikti + '_parca2_hareket_dagilim.png')
    cizimler.append(ciz_hareket_dagilim)

    if A['mtfHesapla']:
        def ciz_mtf_dagilim(q):
            def ciz(ax):
                zc.histogram(ax, mcMin[:, q], n_bin=nBin)
                ax.grid(True, alpha=0.3)
                zc.xline(ax, nomMin[q], 'k-', 'nominal', lw=1.5)
                if sartVar:
                    zc.xline(ax, mtfSart[q], 'r--', 'sart', lw=1.5)
                ax.set_xlabel('MTF (en kotu alan, T/S)')
                ax.set_ylabel('Kosu sayisi')
                ax.set_title('Kompanzasyon sonrasi MTF dagilimi - %s' % frekAd[q], fontsize=10)
            return ciz

        # MTF kaybi kompanzator hareketiyle birlikte mi artiyor?
        # Evetse kayip odak turundendir; dagilim rastgeleyse baska aberasyonlardan gelir.
        def ciz_mtf_hareket(q):
            def ciz(ax):
                ax.plot(dzA, mcMin[:, q], '.', markersize=6)
                ax.grid(True, alpha=0.3)
                zc.yline(ax, nomMin[q], 'k-', 'nominal')
                if sartVar:
                    zc.yline(ax, mtfSart[q], 'r--', 'sart')
                zc.xline(ax, pencere[0], 'g-')
                zc.xline(ax, pencere[1], 'g-', 'pencere')
                ax.set_xlabel(r'Kompanzator hareketi $\Delta z_{komp}$ [mm]')
                ax.set_ylabel('MTF (en kotu alan, T/S)')
                ax.set_title('MTF ve kompanzator hareketi - %s' % frekAd[q], fontsize=10)
            return ciz

        for uret, ad_, png in ((ciz_mtf_dagilim, 'Parca 2 - Kompanzasyon sonrasi MTF dagilimi', '_parca2_MTF_dagilim.png'),
                               (ciz_mtf_hareket, 'Parca 2 - MTF ve kompanzator hareketi', '_parca2_MTF_hareket.png')):
            fig, axs = plt.subplots(1, nFrek, num=ad_, figsize=(4.5 * nFrek, 4.2), squeeze=False)
            for q in range(nFrek):
                c = uret(q)
                c(axs[0, q])
                cizimler.append(c)
            fig.tight_layout()
            zc.resim_kaydet(fig, cikti + png)

    # ===================== PDF RAPOR =====================
    try:
        dosyaBMetin = dosyaB if dosyaB else '(Parça 1 bu koşuda çalışmadı; kayıtlı pencere kullanıldı)'
        if sartVar:
            sartMetinR = ',  '.join('%s: %.3f' % (a, v) for a, v in zip(frekAd, mtfSart))
        else:
            sartMetinR = 'girilmedi (A mtfSart boş)'
        kosulAd = ', '.join('%g x Nyquist' % f for f in B['kosulFrek'])

        ozet = [
            'Tarih:                 %s' % zc.simdi(),
            'Klasör:                %s' % klasor,
            'Dosya A (nominal):     %s' % dosyaA,
            'Dosya B (paraxial):    %s' % dosyaBMetin,
            'MC dosyaları:          %s*  (geçerli: %d / %d)' % (A['mcOnek'], nGec, nMC),
            '',
            'AYARLAR',
            'Kompanzatör stroku:    ±%.3f mm  (termal pay ±%.3f mm, toleranslara kalan ±%.3f mm)'
            % (ayar['strok'], ayar['termal'], izinStrok),
            'Piksel aralığı:        %g µm   Nyquist: %.3f %s' % (ayar['pikselUm'], fNyq, birim),
            'MTF frekansları:       %s' % ', '.join(frekAd),
            'Parça 1 MTF koşulu:    %s frekansında düşüş en fazla max(%%%g, %.3f mutlak)'
            % (kosulAd, 100 * B['mtfDusus'], B['mtfDususMin']),
            'Parça 2 MTF şartı:     %s' % sartMetinR,
            'Verim hedefi:          dosyaların en az %%%g\'i' % A['verimHedef'],
            '',
            'PARÇA 1 SONUCU',
            'Kabul penceresi:       %+.4f ... %+.4f mm (kompanzatör hareketi)' % tuple(pencere),
            'Pencereyi sınırlayan:  %s' % sinirMetin,
            '',
            'PARÇA 2 SONUCU VE KARAR (program çıktısı)',
        ]
        ozet += ''.join(sonucLog).strip().splitlines()
        ozetSayfa = zc.text_page('AFOKAL TOLERANS ANALİZİ RAPORU – V2', ozet, 'Courier New', 8)

        yontem = [
            'AMAÇ',
            'Bu analiz şu soruya cevap arar: Afokal grubun (extender) toleranslardan kaynaklanan bozulmasını '
            'objektifteki odak kompanzatörü düzeltmeye yetiyor mu? Cevap üç ayrı kontrolle verilir: strok, '
            'kompanzatörün kapasitesi ve kompanzasyon sonrası kalan MTF. Kompanzatörle ilgili tüm sonuçlar '
            'kompanzatör hareketi (mm) cinsindendir.',
            '',
            'DOSYALAR',
            '•  Dosya B: Tasarımın, kolime boşluğa (extender ile objektif arasına) bir Paraxial yüzey eklenmiş kopyası.',
            '•  Dosya A: Monte Carlo analizinin koşulduğu nominal dosya.',
            '•  MC dosyaları: Zemax\'in Monte Carlo sırasında kaydettiği, kompanzatörü optimize edilmiş dosyalar.',
            '',
            'PARÇA 1 – KAPASİTE (Dosya B)',
            'Paraxial yüzeyin gücü adım adım değiştirilir. Bu, extender\'ın çıkışının kolime olmaktan çıkmasını, '
            'yani afokalliğin bozulmasını taklit eder; yalnızca odak hatası üretir, başka aberasyon katmaz. '
            'Her adımda kompanzatör yeniden optimize edilir; kompanzatörün hareketi ve MTF okunur.',
            'Her adım iki koşula göre değerlendirilir: (1) Hareket, stroktan termal pay düşüldükten sonra '
            'kalan ±%.3f mm\'yi aşmamalı. (2) %s frekansındaki MTF, tüm fieldlerde ve iki yönde (T, S), hatasız '
            'durumdaki değerden en fazla "izin verilen düşüş" kadar düşmeli. İzin verilen düşüş = hatasız MTF\'in '
            '%%%g\'i, ama en az %.3f (mutlak). Mutlak alt sınır, MTF\'in düşük olduğu yerlerde hesap gürültüsünün '
            'pencereyi belirlemesini önler. Nyquist\'teki MTF çok düşük olduğu için koşula girmez, yalnızca '
            'raporlanır. İki koşulu da sağlayan kompanzatör hareketi aralığı "kabul penceresi"dir.'
            % (izinStrok, kosulAd, 100 * B['mtfDusus'], B['mtfDususMin']),
            '',
            'PARÇA 2 – İHTİYAÇ VE SONUÇ (Dosya A ve MC dosyaları)',
            'Dosya A\'dan kompanzatörün nominal kalınlığı ve nominal MTF okunur. Her MC dosyası açılır; iki şey '
            'alınır: kompanzatörün hareketi (MC değeri − nominal değer) ve dosyanın gerçek MTF\'i. MC dosyaları '
            'kompanzatörü optimize edilmiş halde kayıtlı olduğu için bu MTF, kompanzasyondan sonra kalan '
            'performanstır. Her dosya için MTF değeri, en kötü field ve yöndeki (T veya S) değerdir.',
            'Toleranslama MC dosyalarına yeni yüzeyler (coordinate break) eklediği için yüzey numaraları nominal '
            'dosyadan farklıdır; kompanzatör her MC dosyasında kalınlığı variable olan tek yüzey olarak ayrı bulunur.',
            '',
            'KARAR – ÜÇ KONTROL',
            '1)  STROK: Gereken hareket + termal pay stroka sığıyor mu?',
            '2)  KAPASİTE: Gereken hareket Parça 1 penceresinin içinde mi? Yani kompanzatör o kadar hareket '
            'ettiğinde kendi başına MTF\'i bozmuyor mu?',
            '3)  MTF: MC dosyalarının kompanzasyon sonrası MTF\'i girilen şartı sağlıyor mu?',
            'Her kontrol, şartı sağlayan dosya oranı verim hedefine (%%%g) ulaşıyorsa EVET sayılır. 1 ve 2 '
            'gerekli koşullardır; asıl sonucu 3 verir.' % A['verimHedef'],
        ]
        yontemSayfa = zc.text_page('1. ANALİZ YÖNTEMİ', yontem, 'Arial', 10)

        yorum = [
            'KABUL PENCERESİ',
            'Kompanzatörün MTF\'i bozmadan ve stroku aşmadan düzeltebildiği hareket aralığıdır. Bu analizde '
            '%+.4f ... %+.4f mm; sınırlayan: %s.' % (pencere[0], pencere[1], sinirMetin),
            '•  Sınırlayan "strok" ise kompanzatör optik olarak daha fazlasını düzeltebiliyor ama mekanik hareket '
            'yetmiyor demektir. "MTF" ise kompanzatör lensi çok hareket ettiğinde aberasyon dengesi bozuluyor '
            'demektir; bu durumda stroku artırmak işe yaramaz. "Tarama sınırı" ise gerçek pencere daha geniştir; '
            'B guc aralığı genişletilmelidir.',
            '',
            'KOMPANZATÖR HAREKETİ',
            'Bu analizde %d MC dosyasında en büyük hareket %.4f mm, %%95 değeri %.4f mm, ortalama %+.4f mm\'dir. '
            'Dosyaların %%%.1f\'inde hareket stroka sığıyor, %%%.1f\'inde pencere içinde.'
            % (nGec, st['dzMax'], st['dzP95'], st['dzOrt'], st['strok'], st['pencere']),
            '•  Ortalama sıfırdan belirgin uzaksa nominal dosyadaki kompanzatör tam optimumda değildir; tüm '
            'hareketlerde sabit bir kayma vardır.',
            '',
            'KOMPANZASYON SONRASI MTF TABLOSU',
            'Özet sayfasındaki tabloda her frekans için: nominal dosyanın MTF\'i, MC dosyalarının ortalaması, '
            '%90 verim değeri (dosyaların en az %90\'ının sağladığı MTF) ve en kötü dosya verilir.',
            '•  Nominal ile %90 verim arasındaki fark, toleransların kompanzasyondan SONRA bıraktığı kayıptır. '
            'Bu kayıp, kompanzatörün düzeltemediği aberasyonlardan (koma, astigmatizma, küresel) gelir.',
            '',
            'SONUÇ METNİNİN ANLAMI',
            '•  EVET: Üç kontrol de sağlanıyor; extender\'ın bozulması kompanze edilebiliyor.',
            '•  KISMEN: Kompanzatör odak hatasını düzeltmeye yetiyor (1 ve 2 tamam), ama kalan MTF şartı '
            'sağlamıyor. Kayıp odak türünden değildir: toleransları sıkılaştırmak ya da başka bir ayar (yanal '
            'ayar, clocking) düşünmek gerekir.',
            '•  HAYIR: Strok ya da kapasite yetmiyor; en büyük hareketi veren toleranslar sıkılaştırılmalı ya da strok artırılmalı.',
            '•  MTF şartı girilmediyse yalnızca 1 ve 2 değerlendirilir; bu gerekli ama yeterli olmayan koşuldur.',
            'Sonuç, Monte Carlo\'ya hangi toleransların konduğuna bağlıdır. Yalnızca extender\'ın etkisini görmek '
            'için MC yalnızca extender toleranslarıyla koşulmuş olmalıdır.',
            '',
            'GRAFİKLER NASIL OKUNUR?',
            '•  Kapasite grafiği (Parça 1): Yatay eksen kompanzatör hareketi, dikey eksen saf odak hatası kompanze '
            'edildikten sonra kalan MTF (en kötü field ve yön). Eğri yataysa kompanzatör odak hatasını temiz '
            'düzeltiyor demektir. Kırmızı çizgiler strok, yeşil çizgiler kabul penceresidir.',
            '•  Hareket dağılımı: MC dosyalarındaki kompanzatör hareketlerinin histogramı; pencere (yeşil) ve strok '
            '(kırmızı) çizgileriyle.',
            '•  MTF dağılımı: MC dosyalarının kompanzasyon sonrası MTF histogramı; siyah çizgi nominal, kırmızı çizgi şart.',
            '•  MTF ve kompanzatör hareketi: Her nokta bir MC dosyasıdır. MTF, hareket büyüdükçe düşüyorsa kayıp '
            'odak türündendir ve kompanzatörün sınırına yaklaşılmıştır. Noktalar hareketten bağımsız, rastgele '
            'dağılmışsa kayıp kompanzatörün düzeltemediği aberasyonlardan gelmektedir.',
        ]
        yorumSayfa = zc.text_page('2. SONUÇLARIN YORUMU', yorum, 'Arial', 9.5)

        sayfalar = [ozetSayfa, yontemSayfa, yorumSayfa] + zc.grafik_sayfalari(cizimler)
        zc.pdf_yaz(sayfalar, cikti + '_rapor.pdf', 'Afokal Tolerans Analizi V2  |  %s' % dosyaA)
    except Exception as raporHata:
        zc.uyari('PDF rapor olusturulamadi (analiz sonuclari ve grafikler yazildi): %s' % raporHata)

    plt.show()


# ===================== YARDIMCI FONKSIYONLAR =====================
def nyquist():
    if ayar['ters']:
        return ayar['efl'] / (2 * ayar['pikselUm']), 'cycles/mrad'
    return 1000 / (2 * ayar['pikselUm']), 'lp/mm'


def frekEtiket(kat):
    """Sutun adi icin frekans etiketi: 0.5 -> 'N050', 1 -> 'N100'"""
    return 'N%03d' % round(100 * kat)


def evetHayir(d):
    return 'EVET' if d else 'HAYIR'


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


if __name__ == '__main__':
    main()
