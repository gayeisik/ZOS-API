"""EFL VE FOV HATA ANALİZİ (Python, OpticStudio gerekmez)

NE YAPAR
  Her dosyanın EFL ve görüş açısı (yatay/dikey FOV) değerlerini kullanıcının
  girdiği hedef değerlerle karşılaştırır, yüzde hatayı ve tolerans içinde
  kalan dosya oranını (verim) hesaplar.

NASIL ÇALIŞIR
  1. Zemax klasörü seçilir. Veriler "FOV ANALİZİ/FOV_Results.xlsx" dosyasından
     okunur (önce EFL_Batch_Analysis, sonra FOV_Analysis çalıştırılmalıdır).
  2. Kullanıcıdan hedef EFL (mm), hedef yatay ve dikey FOV (derece) ve her biri
     için kabul edilen tolerans (± %) istenir.

HESAPLAR
  Yüzde hata = (gerçek − hedef) / |hedef| × 100   (işaretli)
    +  : değer hedeften büyük,   −  : değer hedeften küçük
  EFL büyüklük (mutlak değer) üzerinden karşılaştırılır; böylece negatif EFL'de
  de "+" daha uzun odak uzaklığı anlamına gelir.
  FOV için ayrıca derece cinsinden hata (gerçek − hedef) verilir.
  |hata| ≤ tolerans ise dosya PASS, değilse FAIL.
  Verim = PASS olan dosyaların yüzdesi. Genel verim: EFL, yatay FOV ve dikey
  FOV'un üçü birden tolerans içinde olan dosyaların yüzdesi.
  İstatistikler: ortalama, medyan, standart sapma, min, max, en büyük |hata|
  ve %95'lik dilim (dosyaların %95'inin altında kaldığı |hata|).

ÇIKTILAR (seçilen klasörde "HATA ANALİZİ" klasörüne)
  Error_Histogram.png : üç hata histogramı, tolerans sınırları kırmızı çizgiyle
  Error_Results.xlsx  : "Errors by File", "Statistics", "Inputs"
  Konsol              : istatistik ve verim özeti

MATLAB sürümü: ../Error_Analysis.m
"""

import os

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

import zos_common as zc


def main():
    zc.stil_ayarla()

    # ---- Select folder (the Zemax folder that was used in EFL_Batch_Analysis)
    folderPath = zc.uigetdir('Select Zemax folder')
    if folderPath is None:
        return

    # FOV results are in the "FOV ANALİZİ" subfolder
    fovFolder = os.path.join(folderPath, 'FOV ANALİZİ')
    fovFile = os.path.join(fovFolder, 'FOV_Results.xlsx')
    if not os.path.isfile(fovFile):
        zc.hata_cik('FOV_Results.xlsx not found in:\n%s\nRun FOV_Analysis first.' % fovFolder)

    # ---- Read EFL and FOV results
    Data = zc.excel_oku(fovFile, 'FOV by File')
    fileNames = Data['FileName'].astype(str).to_numpy()
    EFL_mm = Data['EFL_mm'].to_numpy(float)
    HFOV_deg = Data['HFOV_deg'].to_numpy(float)
    VFOV_deg = Data['VFOV_deg'].to_numpy(float)
    if EFL_mm.size == 0:
        zc.hata_cik('No data found in FOV_Results.xlsx.')

    # ---- Ask user for target values and tolerances
    answer = zc.inputdlg(['Target EFL (mm):',
                          'Target horizontal FOV (deg):',
                          'Target vertical FOV (deg):',
                          'EFL tolerance (+/- %):',
                          'Horizontal FOV tolerance (+/- %):',
                          'Vertical FOV tolerance (+/- %):'],
                         'Target Values', ['', '', '', '2', '2', '2'])
    if answer is None:
        return

    inputs = np.array([zc.sayi(a) for a in answer])
    if np.any(~np.isfinite(inputs)):
        zc.hata_cik('All inputs must be numbers.')

    targetEFL, targetHFOV, targetVFOV, tolEFL, tolHFOV, tolVFOV = inputs

    if targetEFL == 0:
        zc.hata_cik('Target EFL cannot be zero.')
    if targetHFOV <= 0 or targetVFOV <= 0:
        zc.hata_cik('Target FOV values must be positive.')
    if np.any(inputs[3:6] < 0):
        zc.hata_cik('Tolerances must be non-negative.')

    # ---- Percentage error for each file
    # error (%) = (actual - target) / target * 100   (signed: + larger, - smaller)
    def pctError(x, t):
        return (x - t) / abs(t) * 100

    # EFL is compared by magnitude so the sign means the same for negative EFL:
    # + : |EFL| longer than target, - : |EFL| shorter than target
    EFL_err_pct = pctError(np.abs(EFL_mm), abs(targetEFL))
    HFOV_err_pct = pctError(HFOV_deg, targetHFOV)
    VFOV_err_pct = pctError(VFOV_deg, targetVFOV)

    # Absolute FOV error in degrees (for reference)
    HFOV_err_deg = HFOV_deg - targetHFOV
    VFOV_err_deg = VFOV_deg - targetVFOV

    # Tolerance check
    EFL_pass = np.abs(EFL_err_pct) <= tolEFL
    HFOV_pass = np.abs(HFOV_err_pct) <= tolHFOV
    VFOV_pass = np.abs(VFOV_err_pct) <= tolVFOV
    All_pass = EFL_pass & HFOV_pass & VFOV_pass

    # ---- Statistics of the errors
    statNames = ['Count', 'Mean error (%)', 'Median error (%)', 'Std error (%)',
                 'Min error (%)', 'Max error (%)', 'Max |error| (%)',
                 '95th percentile |error| (%)', 'Tolerance (+/- %)', 'Yield (%)']

    def calcStats(e, tol, ok):
        return [e.size, np.mean(e), np.median(e), zc.std1(e), np.min(e), np.max(e),
                np.max(np.abs(e)), zc.percentile95(np.abs(e)), tol, 100 * np.mean(ok)]

    eflStats = calcStats(EFL_err_pct, tolEFL, EFL_pass)
    hfovStats = calcStats(HFOV_err_pct, tolHFOV, HFOV_pass)
    vfovStats = calcStats(VFOV_err_pct, tolVFOV, VFOV_pass)
    allYield = 100 * np.mean(All_pass)

    print('Number of files: %d\n' % EFL_mm.size)
    print('%-28s %12s %12s %12s' % ('', 'EFL', 'HFOV', 'VFOV'))
    for i in range(1, len(statNames)):
        print('%-28s %12.4f %12.4f %12.4f' % (statNames[i], eflStats[i], hfovStats[i], vfovStats[i]))
    print('\nOverall yield (EFL, HFOV and VFOV all in tolerance): %.2f %%' % allYield)

    # ---- Output folder: "HATA ANALİZİ"
    outFolder = zc.klasor_olustur(os.path.join(folderPath, 'HATA ANALİZİ'))

    # ---- Histograms: percentage error distributions with tolerance limits
    fig, axs = plt.subplots(1, 3, num='Error Distribution', figsize=(15, 4.5))
    errData = [EFL_err_pct, HFOV_err_pct, VFOV_err_pct]
    tolData = [tolEFL, tolHFOV, tolVFOV]
    labels = ['EFL', 'Horizontal FOV', 'Vertical FOV']
    yields = [eflStats[-1], hfovStats[-1], vfovStats[-1]]

    for i in range(3):
        ax = axs[i]
        zc.histogram(ax, errData[i])
        zc.xline(ax, -tolData[i], 'r--', lw=1.5)
        zc.xline(ax, tolData[i], 'r--', lw=1.5)
        zc.xline(ax, 0, 'k-')
        ax.set_xlabel('%s error (%%)' % labels[i])
        ax.set_ylabel('Number of optical systems')
        ax.set_title('%s - yield %.1f %%' % (labels[i], yields[i]))
        ax.grid(True, alpha=0.3)

    fig.suptitle('Percentage error distribution - %d files (red: tolerance limits)' % EFL_mm.size)
    fig.tight_layout()

    imageFile = os.path.join(outFolder, 'Error_Histogram.png')
    zc.resim_kaydet(fig, imageFile)

    # ---- Export Excel
    outputFile = os.path.join(outFolder, 'Error_Results.xlsx')
    Results = pd.DataFrame({
        'FileName': fileNames,
        'EFL_mm': EFL_mm, 'EFL_err_pct': EFL_err_pct, 'EFL_result': zc.gecis_metni(EFL_pass),
        'HFOV_deg': HFOV_deg, 'HFOV_err_pct': HFOV_err_pct, 'HFOV_err_deg': HFOV_err_deg,
        'HFOV_result': zc.gecis_metni(HFOV_pass),
        'VFOV_deg': VFOV_deg, 'VFOV_err_pct': VFOV_err_pct, 'VFOV_err_deg': VFOV_err_deg,
        'VFOV_result': zc.gecis_metni(VFOV_pass),
        'Overall_result': zc.gecis_metni(All_pass)})
    Stats = pd.DataFrame({'Statistic': statNames, 'EFL': eflStats, 'HFOV': hfovStats, 'VFOV': vfovStats})
    Inputs = pd.DataFrame({
        'Parameter': ['Target EFL (mm)', 'Target HFOV (deg)', 'Target VFOV (deg)',
                      'EFL tolerance (+/- %)', 'HFOV tolerance (+/- %)', 'VFOV tolerance (+/- %)',
                      'Overall yield (%)'],
        'Value': list(inputs) + [allYield]})
    zc.excel_yaz(outputFile, [('Errors by File', Results), ('Statistics', Stats), ('Inputs', Inputs)])

    print('\nHistogram saved to:\n%s' % imageFile)
    print('Results saved to:\n%s' % outputFile)
    plt.show()


if __name__ == '__main__':
    main()
