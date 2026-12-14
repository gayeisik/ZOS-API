"""EFL TOPLU ANALİZİ (ZOS-API, Python)

NE YAPAR
  Seçilen klasördeki Monte Carlo dosyalarının (adı "MC_T" ile başlayan .zmx)
  her birini OpticStudio'da açar, etkin odak uzaklığını (EFL) okur ve EFL'nin
  dosyalar arasındaki dağılımını çıkarır.

NASIL ÇALIŞIR
  1. Klasör seçilir; adı filePrefix ("MC_T") ile başlayan .zmx dosyaları bulunur.
  2. OpticStudio arka planda (standalone) açılır.
  3. Her dosya yüklenir ve EFL, merit function'daki EFFL operandı ile okunur
     (birincil dalga boyu, lens birimi mm).
  4. Açılamayan veya geçerli EFL vermeyen dosyalar "Status" sütununda işaretlenir
     ve istatistiğe katılmaz.

HESAPLAR
  Geçerli EFL değerleri üzerinden: dosya sayısı, ortalama, medyan, standart
  sapma, minimum ve maksimum.

ÇIKTILAR (seçilen klasörde "EFL ANALİZİ" klasörüne)
  EFL_Histogram.png : EFL dağılım histogramı
  EFL_Results.xlsx  : "EFL by File" (dosya adı, EFL, durum) ve "Statistics"
  Konsol            : istatistik özeti (EFL'ler tek tek yazdırılmaz)

NOT
  FOV_Analysis.py ve Error_Analysis.py bu kodun ürettiği EFL_Results.xlsx
  dosyasını kullanır; önce bu kod çalıştırılmalıdır.
  MATLAB sürümü: ../EFL_Batch_Analysis.m
"""

import os

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

import zos_common as zc


def main():
    zc.stil_ayarla()

    # ---- Select folder
    folderPath = zc.uigetdir('Select Zemax folder')
    if folderPath is None:
        return

    # Find ZMX files whose names start with "MC_T" (case-sensitive prefix)
    filePrefix = 'MC_T'
    files = zc.mc_dosyalari(folderPath, filePrefix)
    if not files:
        zc.hata_cik('No ZMX files starting with "%s" found.' % filePrefix)

    # ---- Initialize ZOS-API connection
    TheApplication = zc.baglan()

    # ---- Read EFL values
    n = len(files)
    fileNames = list(files)
    EFL_mm = np.full(n, np.nan)
    status = [''] * n

    print('Processing %d files...' % n)

    try:
        TheSystem = TheApplication.PrimarySystem
        for k, name in enumerate(files):
            filePath = os.path.join(folderPath, name)
            try:
                # Load optical system
                if not TheSystem.LoadFile(filePath, False):
                    raise RuntimeError('OpticStudio could not load this file.')
                # Calculate effective focal length
                EFL_mm[k] = zc.effl(TheSystem)
                status[k] = 'OK' if np.isfinite(EFL_mm[k]) else 'Invalid EFL'
            except Exception as ME:
                status[k] = str(ME)
    finally:
        zc.kapat(TheApplication)

    # ---- Results table (file -> EFL)
    Results = pd.DataFrame({'FileName': fileNames, 'EFL_mm': EFL_mm, 'Status': status})

    # ---- Keep valid results only
    valid = np.isfinite(EFL_mm) & (np.array(status) == 'OK')
    eflValid = EFL_mm[valid]

    nFailed = int(np.sum(~valid))
    if nFailed > 0:
        print('%d file(s) could not be evaluated (see Status column in Excel).' % nFailed)

    if eflValid.size == 0:
        zc.uyari('No valid EFL values were obtained.')
        return

    # ---- Statistical summary
    statNames = ['Count', 'Mean', 'Median', 'Std', 'Min', 'Max']
    statValues = [eflValid.size, np.mean(eflValid), np.median(eflValid),
                  zc.std1(eflValid), np.min(eflValid), np.max(eflValid)]

    print('\nNumber of valid files: %d' % eflValid.size)
    print('Mean EFL:   %.4f mm' % statValues[1])
    print('Median EFL: %.4f mm' % statValues[2])
    print('Std EFL:    %.4f mm' % statValues[3])
    print('Min EFL:    %.4f mm' % statValues[4])
    print('Max EFL:    %.4f mm' % statValues[5])

    # ---- Output folder: "EFL ANALİZİ"
    outFolder = zc.klasor_olustur(os.path.join(folderPath, 'EFL ANALİZİ'))

    # ---- Histogram: EFL distribution
    fig, ax = plt.subplots(num='EFL Distribution')
    zc.histogram(ax, eflValid)
    ax.set_xlabel('Effective Focal Length (mm)')
    ax.set_ylabel('Number of optical systems')
    ax.set_title('EFL Distribution - %d files' % eflValid.size)
    ax.grid(True, alpha=0.3)

    imageFile = os.path.join(outFolder, 'EFL_Histogram.png')
    zc.resim_kaydet(fig, imageFile)

    # ---- Export Excel
    outputFile = os.path.join(outFolder, 'EFL_Results.xlsx')
    Stats = pd.DataFrame({'Statistic': statNames, 'EFL_mm': statValues})
    zc.excel_yaz(outputFile, [('EFL by File', Results), ('Statistics', Stats)])

    print('\nHistogram saved to:\n%s' % imageFile)
    print('Results saved to:\n%s' % outputFile)
    plt.show()


if __name__ == '__main__':
    main()
