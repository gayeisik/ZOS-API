"""GÖRÜŞ AÇISI (FOV) ANALİZİ (Python, OpticStudio gerekmez)

NE YAPAR
  EFL_Batch_Analysis'in bulduğu EFL değerlerinden, kullanıcının girdiği
  dedektör bilgisiyle her dosya için yatay ve dikey görüş açısını hesaplar.

NASIL ÇALIŞIR
  1. Zemax klasörü seçilir (EFL kodunda seçilen klasörle aynı). EFL değerleri
     "EFL ANALİZİ/EFL_Results.xlsx" dosyasından okunur; yalnızca durumu "OK"
     olan dosyalar kullanılır.
  2. Kullanıcıdan dedektör formatı (yatay ve dikey piksel sayısı) ve piksel
     aralığı (µm) istenir. Piksel sayıları dedektörün TAKILI haline göre
     girilmelidir: "yatay" kutusuna yatay yöndeki piksel sayısı yazılır.

HESAPLAR
  Dedektör genişliği  = yatay piksel × piksel aralığı
  Dedektör yüksekliği = dikey piksel × piksel aralığı
  Yatay FOV = 2 · atan( genişlik  / (2 · |EFL|) )
  Dikey FOV = 2 · atan( yükseklik / (2 · |EFL|) )
  EFL'nin mutlak değeri kullanılır (negatif EFL sonucu değiştirmez).
  İki açı için: ortalama, medyan, standart sapma, minimum, maksimum.

ÇIKTILAR (seçilen klasörde "FOV ANALİZİ" klasörüne)
  FOV_Histogram.png : yatay ve dikey FOV histogramları
  FOV_Results.xlsx  : "FOV by File", "Statistics", "Detector"
  Konsol            : dedektör boyutları ve istatistik özeti

MATLAB sürümü: ../FOV_Analysis.m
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

    # EFL results are in the "EFL ANALİZİ" subfolder
    eflFolder = os.path.join(folderPath, 'EFL ANALİZİ')
    eflFile = os.path.join(eflFolder, 'EFL_Results.xlsx')
    if not os.path.isfile(eflFile):
        zc.hata_cik('EFL_Results.xlsx not found in:\n%s\nRun EFL_Batch_Analysis first.' % eflFolder)

    # ---- Read EFL results
    EFLTable = zc.excel_oku(eflFile, 'EFL by File')
    fileNames = EFLTable['FileName'].astype(str).to_numpy()
    EFL_mm = pd.to_numeric(EFLTable['EFL_mm'], errors='coerce').to_numpy(float)
    status = EFLTable['Status'].astype(str).to_numpy()

    valid = np.isfinite(EFL_mm) & (status == 'OK') & (EFL_mm != 0)
    fileNames = fileNames[valid]
    EFL_mm = EFL_mm[valid]
    if EFL_mm.size == 0:
        zc.hata_cik('No valid EFL values found in EFL_Results.xlsx.')

    # ---- Ask user for detector information
    answer = zc.inputdlg(['Detector format - horizontal pixel count (e.g. 640):',
                          'Detector format - vertical pixel count (e.g. 512):',
                          'Pixel pitch (um):'],
                         'Detector Information', ['640', '512', '12'])
    if answer is None:
        return

    nPixH, nPixV, pitch_um = (zc.sayi(a) for a in answer)

    if not (np.isfinite(nPixH) and nPixH > 0 and nPixH == round(nPixH)):
        zc.hata_cik('Horizontal pixel count must be a positive integer.')
    if not (np.isfinite(nPixV) and nPixV > 0 and nPixV == round(nPixV)):
        zc.hata_cik('Vertical pixel count must be a positive integer.')
    if not (np.isfinite(pitch_um) and pitch_um > 0):
        zc.hata_cik('Pixel pitch must be a positive number.')
    nPixH, nPixV = int(nPixH), int(nPixV)

    # ---- Detector size
    detW_mm = nPixH * pitch_um / 1000
    detH_mm = nPixV * pitch_um / 1000
    detD_mm = np.hypot(detW_mm, detH_mm)

    print('Detector: %d x %d px, pitch %.3f um' % (nPixH, nPixV, pitch_um))
    print('Detector size: %.4f mm x %.4f mm (diagonal %.4f mm)' % (detW_mm, detH_mm, detD_mm))

    # ---- Field of view for each EFL: FOV = 2 * atan(detector size / (2 * EFL))
    HFOV_deg = 2 * np.degrees(np.arctan(detW_mm / (2 * np.abs(EFL_mm))))
    VFOV_deg = 2 * np.degrees(np.arctan(detH_mm / (2 * np.abs(EFL_mm))))

    # ---- Output folder: "FOV ANALİZİ"
    outFolder = zc.klasor_olustur(os.path.join(folderPath, 'FOV ANALİZİ'))

    # ---- Statistical summary
    statNames = ['Count', 'Mean', 'Median', 'Std', 'Min', 'Max']

    def calcStats(x):
        return [x.size, np.mean(x), np.median(x), zc.std1(x), np.min(x), np.max(x)]

    hStats = calcStats(HFOV_deg)
    vStats = calcStats(VFOV_deg)

    print('\nNumber of valid files: %d' % EFL_mm.size)
    print('\n%-8s %14s %14s' % ('', 'HFOV (deg)', 'VFOV (deg)'))
    for i in range(1, len(statNames)):
        print('%-8s %14.4f %14.4f' % (statNames[i], hStats[i], vStats[i]))

    # ---- Histograms: HFOV and VFOV distributions
    fig, axs = plt.subplots(1, 2, num='FOV Distribution', figsize=(11, 4.5))
    for ax, data, lbl in ((axs[0], HFOV_deg, 'Horizontal'), (axs[1], VFOV_deg, 'Vertical')):
        zc.histogram(ax, data)
        ax.set_xlabel('%s FOV (deg)' % lbl)
        ax.set_ylabel('Number of optical systems')
        ax.set_title('%s FOV - %d files' % (lbl, data.size))
        ax.grid(True, alpha=0.3)
    fig.suptitle('Detector %d x %d px, %.2f um pitch' % (nPixH, nPixV, pitch_um))
    fig.tight_layout()

    imageFile = os.path.join(outFolder, 'FOV_Histogram.png')
    zc.resim_kaydet(fig, imageFile)

    # ---- Export Excel
    outputFile = os.path.join(outFolder, 'FOV_Results.xlsx')
    Results = pd.DataFrame({'FileName': fileNames, 'EFL_mm': EFL_mm,
                            'HFOV_deg': HFOV_deg, 'VFOV_deg': VFOV_deg})
    Stats = pd.DataFrame({'Statistic': statNames, 'HFOV_deg': hStats, 'VFOV_deg': vStats})
    Detector = pd.DataFrame({
        'Parameter': ['Horizontal pixels', 'Vertical pixels', 'Pixel pitch (um)',
                      'Detector width (mm)', 'Detector height (mm)', 'Detector diagonal (mm)'],
        'Value': [nPixH, nPixV, pitch_um, detW_mm, detH_mm, detD_mm]})
    zc.excel_yaz(outputFile, [('FOV by File', Results), ('Statistics', Stats), ('Detector', Detector)])

    print('\nHistogram saved to:\n%s' % imageFile)
    print('Results saved to:\n%s' % outputFile)
    plt.show()


if __name__ == '__main__':
    main()
