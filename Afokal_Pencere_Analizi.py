"""AFOKAL PENCERE ANALIZI (ZOS-API, Python)

Afokal on grup ile objektif arasindaki kolime bosluga konmus bir Paraxial
yuzeyle yapay "afokallik hatasi" (vergens, phi) uretir. Her phi icin:
  1) Kompanzator bosluguna (T_on) nominalden baslayarak local optimizasyon yapar
  2) Kompanzator hareketini (dz) ve Nyquist'teki FFT MTF'yi (T ve S, her alan) okur
Sonunda kompanzatorun tolere edebildigi phi penceresini bulur, grafik ve CSV uretir.

DOSYA HAZIRLIGI (ozet): Paraxial yuzey eklenmis (f = 1e10 mm), kolime
boslukta (afokal grup ile kompanzator arasinda). Kompanzator dummy yontemi:
lensten onceki dummy kalinligi degisken (nominal 0), lensten sonraki dummy
pickup -1. Baska degisken yok, tek konfigurasyon, default merit function hazir.
Birimler mm olmali.

MATLAB surumu: Afokal_Pencere_Analizi.m (matlab branch'i)
"""

import os

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

import zos_common as zc

# ===================== KULLANICI AYARLARI =====================
ayar = dict(
    mod='standalone',        # 'standalone': dosyayi arka planda kendisi acar (diger scriptlerle ayni yontem)
                             # 'extension' : acik OpticStudio'ya baglan (once Programming > Interactive Extension)
    dosya=r'C:\Tasarimlar\MWIR_B_paraxial.zmx',   # sadece 'standalone' icin

    paraxSurf=12,            # Paraxial yuzeyin numarasi
    kompOnSurf=12,           # Kompanzatoru hareket ettiren DEGISKEN kalinlik
                             # (dummy yontemi: lensten onceki dummy yuzey, nominal 0)
    kompArkaSurf=14,         # Pickup -1 olan kalinlik (dummy yontemi: lensten sonraki dummy yuzey)

    ters=True,               # True: tasarim TERS (dedektor = obje, cikis sonsuzda, Afocal Image Space)
                             #       MTF cycles/mrad olarak, acisal Nyquist'te okunur
                             # False: normal yon, MTF lp/mm olarak goruntu duzleminde
    efl=100,                 # [mm] objektifin EFL'si (sadece ters=True icin; acisal Nyquist hesabi)

    phiD=np.linspace(-0.05, 0.05, 11),  # taranacak vergens [diyoptri = 1/m]; 0 otomatik eklenir
                                        # 0.05 D = f 20 m, 0.01 D = f 100 m
    pikselUm=15,             # dedektor piksel araligi [um] -> Nyquist = 1000/(2*piksel) lp/mm
    strok=0.30,              # kompanzator icin kullanilabilir strok, +/- [mm] (termal pay dusulmus)
    mtfDusus=0.05,           # kabul edilen goreli MTF dususu (0.05 = nominalin %5'i)
    cekirdek=8,              # optimizasyonda kullanilacak cekirdek sayisi
    cikti='afokal_pencere_sonuc.csv',
)


def main():
    zc.stil_ayarla()
    ayar['dosya'] = ayar['dosya'].replace('"', '').strip()   # "Yol olarak kopyala" tirnaklarini temizle

    # ===================== BAGLANTI =====================
    TheApplication = zc.baglan(ayar['mod'])
    TheSystem = TheApplication.PrimarySystem
    if ayar['mod'] == 'standalone':
        TheSystem.LoadFile(ayar['dosya'], False)
    LDE = TheSystem.LDE
    ZOSAPI = zc.ZOSAPI

    # ===================== KONTROLLER =====================
    sP = LDE.GetSurfaceAt(ayar['paraxSurf'])
    sOn = LDE.GetSurfaceAt(ayar['kompOnSurf'])
    sArka = LDE.GetSurfaceAt(ayar['kompArkaSurf'])

    print('Acilan dosya: %s' % TheSystem.SystemFile)
    if not zc.paraxial_mi(sP):
        # Dosyadaki tum Paraxial yuzeyleri bul ve listele
        bulunan = zc.paraxial_bul(LDE)
        if not bulunan:
            zc.hata_cik('Acilan dosyada hic Paraxial yuzey yok. ayar dosya dogru dosyayi mi gosteriyor, '
                        've paraxial ekledikten sonra dosyayi KAYDETTIN mi?')
        zc.hata_cik('Yuzey %d Paraxial degil (tip: %s). Paraxial yuzey(ler): %s -> ayar paraxSurf\'i buna gore duzelt.'
                    % (ayar['paraxSurf'], sP.TypeName, bulunan))
    if 'millimeter' not in zc.ad(TheSystem.SystemData.Units.LensUnits).lower():
        zc.uyari('Lens birimi mm degil. Kod mm varsayiyor.')
    if 'Pickup' not in zc.kalinlik_solve(sArka):
        zc.uyari('Yuzey %d kalinliginda pickup solve yok. Kompanzator hareket ederken toplam uzunluk korunmayacak.'
                 % ayar['kompArkaSurf'])
    if not ayar['ters']:
        nSurf = LDE.NumberOfSurfaces              # object dahil
        solveTipi = zc.kalinlik_solve(LDE.GetSurfaceAt(nSurf - 2))
        if solveTipi not in ('Fixed', 'Variable'):
            zc.uyari('Goruntu oncesi kalinlikta "%s" solve var. Odak otomatik duzeltilir, test anlamsizlasir. Kaldir!'
                     % solveTipi)
    else:
        try:
            if not TheSystem.SystemData.Aperture.AFocalImageSpace:
                zc.uyari('ters=True ama Afocal Image Space kapali. System Explorer > Aperture\'dan ac.')
        except Exception:
            pass   # ozellik adi surume gore farkli olabilir; elle kontrol et
    if TheSystem.MCE.NumberOfConfigurations > 1:
        zc.uyari('Birden fazla konfigurasyon var. Merit function hepsini kapsiyorsa sonuclar karisir. '
                 'Tek konfigurasyon onerilir.')
    if TheSystem.MFE.NumberOfOperands < 1:
        zc.hata_cik('Merit function bos. Optimization Wizard ile default merit function olustur.')

    # ===================== HAZIRLIK =====================
    parCell = sP.GetSurfaceCell(ZOSAPI.Editors.LDE.SurfaceColumn.Par1)   # Paraxial: Par1 = Focal Length
    f_orj = parCell.DoubleValue
    T_on0 = sOn.Thickness
    T_arka0 = sArka.Thickness

    if ayar['ters']:
        fNyq = ayar['efl'] / (2 * ayar['pikselUm'])   # cycles/mrad  (= EFL[mm] / (2 * p[um]))
        birim = 'cycles/mrad'
    else:
        fNyq = 1000 / (2 * ayar['pikselUm'])          # lp/mm
        birim = 'lp/mm'
    nAlan = TheSystem.SystemData.Fields.NumberOfFields
    phiD = np.unique(np.r_[np.ravel(ayar['phiD']), 0.0])   # sirali, 0 dahil
    n = phiD.size
    i0 = int(np.flatnonzero(phiD == 0)[0])

    print('Nyquist: %.3f %s | Alan sayisi: %d | Nokta sayisi: %d' % (fNyq, birim, nAlan, n))
    print('Nominal T_on = %.4f mm, T_arka = %.4f mm\n' % (T_on0, T_arka0))

    TheSystem.Tools.RemoveAllVariables()
    sOn.ThicknessCell.MakeSolveVariable()

    dz = np.full(n, np.nan)
    mf = np.full(n, np.nan)
    mtfT = np.full((n, nAlan), np.nan)
    mtfS = np.full((n, nAlan), np.nan)

    # ===================== TARAMA =====================
    try:
        for k in range(n):
            f = 1e10 if phiD[k] == 0 else 1000 / phiD[k]   # 0: pratikte sifir guc; D -> mm
            parCell.DoubleValue = float(f)
            sOn.Thickness = T_on0                            # her adimda nominalden basla

            zc.optimize_et(TheSystem, ayar['cekirdek'])

            dz[k] = sOn.Thickness - T_on0
            mf[k] = TheSystem.MFE.CalculateMeritFunction()
            T, S = zc.mtf_tek_frekans(TheSystem, fNyq, nAlan, uyar=True)
            mtfT[k], mtfS[k] = T[0], S[0]

            print('phi = %+7.4f D (f = %10.3g mm) | dz = %+8.4f mm | MF = %.5g | MTF_T(eksen) = %.3f'
                  % (phiD[k], f, dz[k], mf[k], mtfT[k, 0]))
    finally:
        geriYukle(parCell, f_orj, sOn, T_on0)

    # ===================== DEGERLENDIRME =====================
    dzRel = dz - dz[i0]                       # nominal tam optimum degilse bile dogru fark
    nT = mtfT / mtfT[i0]                      # nominale gore normalize MTF
    nS = mtfS / mtfS[i0]

    okMTF = np.all(nT >= (1 - ayar['mtfDusus']), axis=1) & np.all(nS >= (1 - ayar['mtfDusus']), axis=1)
    okStrok = np.abs(dzRel) <= ayar['strok']
    ok = okMTF & okStrok

    lo = i0
    while lo > 0 and ok[lo - 1]:
        lo -= 1
    hi = i0
    while hi < n - 1 and ok[hi + 1]:
        hi += 1

    egim = np.polyfit(phiD, dzRel, 1)        # mm / D

    print('\n===== SONUC =====')
    print('Kompanzator duyarliligi: %.4f mm/D (dogrusal fit)' % egim[0])
    print('Kabul penceresi (taranan noktalarda): %+.4f D ... %+.4f D' % (phiD[lo], phiD[hi]))
    if phiD[lo] != 0:
        print('  -> negatif tarafta |f| >= %.1f m' % (1 / abs(phiD[lo])))
    if phiD[hi] != 0:
        print('  -> pozitif tarafta |f| >= %.1f m' % (1 / abs(phiD[hi])))
    if lo == 0 or hi == n - 1:
        print('UYARI: Pencere tarama sinirina dayandi. ayar phiD araligini genislet.')
    sinirlayan = ''
    if np.any(~okStrok):
        sinirlayan += 'strok '
    if np.any(~okMTF):
        sinirlayan += 'MTF'
    if sinirlayan:
        print('Pencereyi sinirlayan: %s' % sinirlayan)

    # ===================== CSV =====================
    with np.errstate(divide='ignore'):
        f_mm = 1000 / phiD
    tablo = pd.DataFrame({'phi_D': phiD, 'f_mm': f_mm, 'dz_komp_mm': dzRel, 'MeritFunction': mf,
                          'Strok_OK': okStrok, 'MTF_OK': okMTF})
    for a in range(nAlan):
        tablo['MTF_T_alan%d' % (a + 1)] = mtfT[:, a]
        tablo['MTF_S_alan%d' % (a + 1)] = mtfS[:, a]
    tablo.to_csv(ayar['cikti'], index=False)
    print('Sonuclar yazildi: %s' % os.path.abspath(ayar['cikti']))

    # ===================== GRAFIKLER =====================
    fig1, ax = plt.subplots(num='Kompanzator hareketi')
    ax.plot(phiD, dzRel, 'o-', lw=1.5)
    ax.grid(True, alpha=0.3)
    zc.yline(ax, ayar['strok'], 'r--', 'strok siniri')
    zc.yline(ax, -ayar['strok'], 'r--')
    zc.xline(ax, phiD[lo], 'g:')
    zc.xline(ax, phiD[hi], 'g:')
    ax.set_xlabel(r'$\phi$ [D]')
    ax.set_ylabel(r'$\Delta z_{komp}$ [mm]')
    ax.set_title('Kompanzator hareketi (egim %.3f mm/D)' % egim[0])

    fig2, ax = plt.subplots(num='Normalize MTF')
    renk = zc.lines(nAlan)
    for a in range(nAlan):
        ax.plot(phiD, nT[:, a], '-o', color=renk[a], label='Alan %d T' % (a + 1))
        ax.plot(phiD, nS[:, a], '--s', color=renk[a], label='Alan %d S' % (a + 1))
    ax.grid(True, alpha=0.3)
    zc.yline(ax, 1 - ayar['mtfDusus'], 'r--', 'esik')
    zc.xline(ax, phiD[lo], 'g:')
    zc.xline(ax, phiD[hi], 'g:')
    ax.set_xlabel(r'$\phi$ [D]')
    ax.set_ylabel(r'MTF / MTF$_{nominal}$')
    ax.set_title('Kompanzasyon sonrasi MTF @ %.3f %s' % (fNyq, birim))
    ax.legend(loc='best')

    if ayar['mod'] == 'standalone':
        zc.kapat(TheApplication)
    plt.show()


def geriYukle(parCell, f_orj, sOn, T_on0):
    parCell.DoubleValue = f_orj
    sOn.Thickness = T_on0
    sOn.ThicknessCell.MakeSolveFixed()


if __name__ == '__main__':
    main()
