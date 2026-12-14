"""MTF YIELD ANALİZİ (ZOS-API, Python)

NE YAPAR
  Monte Carlo dosyalarının (adı "MC_T" ile başlayan .zmx) her biri için MTF
  hesaplar ve tüm dosyalar üzerinden ortalama MTF ile yield MTF eğrilerini
  çıkarır. Zemax'in Monte Carlo yield mantığıyla aynıdır.

NASIL ÇALIŞIR
  1. Klasör seçilir. Adı "MC_" ile başlamayan .zmx dosyası nominal tasarım
     kabul edilir (birden fazlaysa listeden seçilir).
  2. Nominal dosyada "Afocal Image Space" modu kontrol edilir. Afokalse EFFL
     okunur ve |EFL| kaydedilir.
  3. Her MC_T dosyası açılır ve polikromatik FFT MTF hesaplanır: tüm dalga
     boyları, tüm fieldler, tanjansiyel (T) ve sajital (S) ayrı ayrı, 0'dan
     Nyquist frekansına kadar. Dosyalar değiştirilmez.
  4. Diffraction limit eğrisi ilk dosyadan alınır.

HESAPLAR
  Nyquist frekansı = 1000 / (2 × piksel aralığı[µm])  [cyc/mm]  -> maksimum frekans
  Afokal dosyalarda Zemax MTF'i cyc/mrad verir. Frekans ekseni
      ν[cyc/mm] = ν[cyc/mrad] × 1000 / |EFL|
  ile cyc/mm'ye çevrilir; MTF değerleri değişmez.
  Ortalama MTF  : her frekansta dosyaların MTF ortalaması.
  Yield %X MTF  : her frekansta, dosyaların en az %X'inin sağladığı (eşit veya
                  üstünde kaldığı) MTF değeri. Eğri her frekansta ayrı
                  hesaplanır; tek bir sistemin eğrisi değildir.

AYARLAR (User settings)
  filePrefix, pixelPitch_um, nFreqPoints, yieldLevels

ÇIKTILAR (seçilen klasörde "MTF ANALİZİ" klasörüne)
  MTF_Report.pdf   : A4; özet, yöntem ve yorum açıklamaları, ortalama MTF ve her
                     yield seviyesi için bir sayfa (üstte tüm fieldler, altta
                     on-axis, siyah: diff. limit)
  MTF_Mean.png, MTF_Yield*.png : aynı grafikler
  MTF_Results.xlsx : her field için frekansa göre ortalama ve yield MTF,
                     field bilgisi, diffraction limit, dosya durumları
  MTF_RawData.mat  : her dosyanın ham MTF eğrileri (MATLAB ile de açılır)

MATLAB sürümü: ../MTF_Yield_Analysis.m
"""

import os
import time

import numpy as np
import pandas as pd
from scipy.io import savemat

import zos_common as zc

# ===================== User settings =====================
filePrefix = 'MC_T'            # only files starting with this are used
pixelPitch_um = 15             # detector pixel pitch (um)
nFreqPoints = 100              # number of frequency steps from 0 to maxFreq
yieldLevels = [50, 80, 90, 95] # yield levels (%)
# FFT MTF sample size: S_64x64 (zc.mtf_hesapla)
# Nominal file: the .zmx file in the folder whose name does NOT start with "MC_"


def main():
    zc.stil_ayarla()

    # Nyquist frequency of the detector, used as the maximum MTF frequency
    maxFreq = 1000 / (2 * pixelPitch_um)   # cyc/mm

    # ---- Select folder
    folderPath = zc.uigetdir('Select Zemax folder')
    if folderPath is None:
        return

    files = zc.mc_dosyalari(folderPath, filePrefix)
    if not files:
        zc.hata_cik('No ZMX files starting with "%s" found.' % filePrefix)
    nFiles = len(files)

    nominalName = zc.nominal_sec(folderPath)
    if nominalName is None:
        return

    # ---- Initialize ZOS-API connection
    TheApplication = zc.baglan()

    # ---- Compute MTF (polychromatic FFT MTF, all fields, tangential and sagittal)
    freqGrid = np.linspace(0, maxFreq, nFreqPoints + 1)
    nFreq = freqGrid.size

    fileNames = list(files)
    status = [''] * nFiles
    MTF_T = MTF_S = None       # nFiles x nFreq x nFields
    fieldLabels = []
    nFields = 0
    onAxisField = 1
    diffT = diffS = None
    diffSource = ''
    paraxialEFL = np.nan       # |EFL| of the nominal file (mm)
    freqScale = 1.0            # Zemax frequency -> cyc/mm (1000/|EFL| for afocal files)

    print('Computing MTF for %d files...' % nFiles)
    wb = zc.WaitBar('Computing MTF...', 'MTF Analysis')

    try:
        TheSystem = TheApplication.PrimarySystem

        # ---- Nominal file: afocal check and EFL
        if not TheSystem.LoadFile(os.path.join(folderPath, nominalName), False):
            raise RuntimeError('OpticStudio could not load the nominal file: %s' % nominalName)

        nominalAfocal = bool(TheSystem.SystemData.Aperture.AFocalImageSpace)

        if nominalAfocal:
            # EFL is read in the file's own (afocal) mode
            nominalEFL = zc.effl(TheSystem)
            if not np.isfinite(nominalEFL) or nominalEFL == 0:
                raise RuntimeError('Could not compute the EFL of the nominal file: %s' % nominalName)
            paraxialEFL = abs(nominalEFL)
            print('Nominal file %s is in afocal mode.' % nominalName)
            print('|EFL|: %.4f mm, MTF frequency cyc/mrad -> cyc/mm (x 1000/|EFL|)' % paraxialEFL)
            # Afocal MTF is in cyc/mrad: nu_mm = nu_mrad * 1000 / |EFL|
            freqScale = 1000 / paraxialEFL
        else:
            print('Nominal file %s is not in afocal mode.' % nominalName)

        print('Nyquist frequency: %.4f cyc/mm (pixel pitch %.2f um)' % (maxFreq, pixelPitch_um))

        tStart = time.time()

        for k, name in enumerate(files):
            try:
                # Load optical system
                if not TheSystem.LoadFile(os.path.join(folderPath, name), False):
                    raise RuntimeError('OpticStudio could not load this file.')

                # FFT MTF analysis (diffraction limit requested)
                T, S, labels, dT, dS = zc.mtf_hesapla(TheSystem, maxFreq, freqGrid, freqScale, True, 0)

                # First successful file defines the number of fields
                if nFields == 0:
                    nFields = T.shape[1]
                    MTF_T = np.full((nFiles, nFreq, nFields), np.nan)
                    MTF_S = MTF_T.copy()
                    fieldLabels = [''] * nFields
                    onAxisField = zc.find_on_axis_field(TheSystem)
                elif T.shape[1] != nFields:
                    raise RuntimeError('Number of fields (%d) differs from first file (%d).' % (T.shape[1], nFields))

                MTF_T[k] = T
                MTF_S[k] = S
                for f in range(nFields):
                    if fieldLabels[f] == '':
                        fieldLabels[f] = labels[f]

                # Diffraction limit (taken once, from the first successful file)
                if diffT is None:
                    if dT is not None:
                        diffT, diffS = dT, dS
                        diffSource = 'OpticStudio FFT MTF'
                    else:
                        diffT = zc.analytic_diff_limit(TheSystem, freqGrid)
                        diffS = diffT.copy()
                        diffSource = 'Analytical (circular aperture, working F/#)'

                if np.isnan(MTF_T[k]).any() or np.isnan(MTF_S[k]).any():
                    raise RuntimeError('MTF data contains invalid values.')

                status[k] = 'OK'

            except Exception as ME:
                status[k] = str(ME)
                print('ERROR: %s - %s' % (name, ME))

            wb.guncelle((k + 1) / nFiles, 'Computing MTF... %d / %d' % (k + 1, nFiles))
    finally:
        wb.kapat()
        zc.kapat(TheApplication)

    # ---- Keep valid results only
    valid = np.array(status) == 'OK'
    nValid = int(valid.sum())
    if nValid == 0:
        zc.hata_cik('No valid MTF results were obtained.')

    # Clip small interpolation overshoots
    MTF_T_valid = np.clip(MTF_T[valid], 0, 1)
    MTF_S_valid = np.clip(MTF_S[valid], 0, 1)
    diffT = np.clip(diffT, 0, 1)
    diffS = np.clip(diffS, 0, 1)

    fieldLabels = [l if l else 'Field %d' % (f + 1) for f, l in enumerate(fieldLabels)]

    print('Valid files: %d / %d (MTF computation time: %.1f s)' % (nValid, nFiles, time.time() - tStart))

    # ---- Mean MTF and yield MTF curves
    # Yield Y% MTF = the MTF value that at least Y% of the systems meet or exceed
    nYield = len(yieldLevels)
    meanT = MTF_T_valid.mean(axis=0)                  # nFreq x nFields
    meanS = MTF_S_valid.mean(axis=0)
    yieldT = np.zeros((nFreq, nYield, nFields))
    yieldS = np.zeros((nFreq, nYield, nFields))
    for f in range(nFields):
        for y, lvl in enumerate(yieldLevels):
            yieldT[:, y, f] = zc.yield_value(MTF_T_valid[:, :, f], lvl)
            yieldS[:, y, f] = zc.yield_value(MTF_S_valid[:, :, f], lvl)

    # ---- Output folder: "MTF ANALİZİ"
    outFolder = zc.klasor_olustur(os.path.join(folderPath, 'MTF ANALİZİ'))

    # ---- Plot pages (A4 portrait, two plots per page): top all fields, bottom on-axis
    plotT = np.concatenate([meanT[:, None, :], yieldT], axis=1)
    plotS = np.concatenate([meanS[:, None, :], yieldS], axis=1)
    levelNames = ['Ortalama MTF'] + ['%d%% yield MTF' % y for y in yieldLevels]
    levelFiles = ['MTF_Mean'] + ['MTF_Yield%d' % y for y in yieldLevels]
    levelFigs = [zc.mtf_sayfasi('%s (%d dosya)' % (levelNames[y], nValid), freqGrid, diffT, diffS,
                                plotT[:, y, :], plotS[:, y, :], fieldLabels, onAxisField, maxFreq)
                 for y in range(len(levelNames))]

    # ---- Export Excel
    outputFile = os.path.join(outFolder, 'MTF_Results.xlsx')
    sayfalar = []
    for f in range(nFields):
        tbl = pd.DataFrame({'Frequency_cyc_mm': freqGrid, 'Mean_T': meanT[:, f], 'Mean_S': meanS[:, f]})
        for y, lvl in enumerate(yieldLevels):
            tbl['Yield%d_T' % lvl] = yieldT[:, y, f]
            tbl['Yield%d_S' % lvl] = yieldS[:, y, f]
        sayfalar.append(('Field %d' % (f + 1), tbl))
    sayfalar.append(('Field Info', pd.DataFrame({'Field': np.arange(1, nFields + 1), 'Description': fieldLabels})))
    sayfalar.append(('Diffraction Limit', pd.DataFrame({'Frequency_cyc_mm': freqGrid,
                                                        'DiffLimit_T': diffT, 'DiffLimit_S': diffS})))
    sayfalar.append(('Files', pd.DataFrame({'FileName': fileNames, 'Status': status})))
    zc.excel_yaz(outputFile, sayfalar)

    # Raw per-file MTF curves for further analysis (readable from MATLAB as well)
    savemat(os.path.join(outFolder, 'MTF_RawData.mat'), {
        'freqGrid': freqGrid.reshape(-1, 1), 'MTF_T': MTF_T, 'MTF_S': MTF_S,
        'diffT': diffT.reshape(-1, 1), 'diffS': diffS.reshape(-1, 1),
        'fileNames': zc.hucre_dizisi(fileNames), 'status': zc.hucre_dizisi(status),
        'fieldLabels': zc.hucre_dizisi(fieldLabels), 'yieldLevels': np.array(yieldLevels, float),
        'pixelPitch_um': float(pixelPitch_um), 'maxFreq': float(maxFreq), 'nominalName': nominalName,
        'nominalAfocal': nominalAfocal, 'paraxialEFL': float(paraxialEFL)})

    # ---- PDF report (A4): summary, explanation pages, mean MTF page, one page per yield level
    yieldListText = ', '.join(str(y) for y in yieldLevels)

    if nominalAfocal:
        afocalText = ('Evet – MTF cyc/mrad olarak hesaplandı, 1000/|EFL| ile cyc/mm\'ye çevrildi '
                      '(|EFL| = %.4f mm)' % paraxialEFL)
        afocalPara = ('Nominal dosya afokal moddadır. Bu modda Zemax MTF\'i açısal frekansta (cyc/mrad) '
                      'verir. Nominal dosyadan |EFL| = %.4f mm okunmuş ve frekanslar  ν[cyc/mm] = ν[cyc/mrad] × 1000 / |EFL|  '
                      'ile cyc/mm\'ye çevrilmiştir (katsayı %.4f). MTF değerleri değişmez, sadece frekans ekseni ölçeklenir. '
                      'Bu, sistemin sonuna odak uzaklığı |EFL| olan ideal bir lens koymakla eşdeğerdir.'
                      % (paraxialEFL, freqScale))
    else:
        afocalText = 'Hayır'
        afocalPara = 'Nominal dosya afokal modda değildir; MTF doğrudan cyc/mm olarak hesaplanır.'

    # --- Page: summary
    summaryLines = [
        'Tarih:               %s' % zc.simdi(),
        'Klasör:              %s' % folderPath,
        'Nominal dosya:       %s' % nominalName,
        'MC dosyaları:        %s*  (geçerli: %d / %d)' % (filePrefix, nValid, nFiles),
        'Afokal mod:          %s' % afocalText,
        'Piksel aralığı:      %.2f µm' % pixelPitch_um,
        'Nyquist frekansı:    %.2f cyc/mm  (maksimum MTF frekansı)' % maxFreq,
        'Yield seviyeleri:    %s %%' % yieldListText,
        'MTF tipi:            Polikromatik FFT MTF (tüm dalga boyları, tüm fieldler)',
        'On-axis field:       F%d (%s)' % (onAxisField, fieldLabels[onAxisField - 1]),
        'Diffraction limit:   %s' % diffSource,
        '',
        'RAPORUN İÇERİĞİ',
        '  Sayfa 2-3 : Analiz yöntemi ve grafiklerin yorumu',
        '  Sayfa 4   : Ortalama MTF',
        '  Sayfa 5-%d : Yield MTF (%s %%)' % (4 + len(yieldLevels), yieldListText),
        '',
        'FIELDLER (grafiklerde düz çizgi = T, kesikli çizgi = S)',
    ]
    summaryLines += ['  F%d: %s' % (f + 1, l) for f, l in enumerate(fieldLabels)]

    failed = [n for n, v in zip(fileNames, valid) if not v]
    if failed:
        summaryLines += ['', 'Hesaplanamayan dosyalar (%d):' % len(failed)]
        shown = failed[:10]
        summaryLines += ['  ' + n for n in shown]
        if len(failed) > len(shown):
            summaryLines.append('  ... ve %d dosya daha (Excel, Files sayfası)' % (len(failed) - len(shown)))

    summaryFig = zc.text_page('MTF YIELD ANALİZ RAPORU', summaryLines, 'Courier New', 8.5)

    # --- Explanation pages
    explain1 = [
        'AMAÇ',
        'Bu analiz, Monte Carlo (MC) tolerans analizinin kaydettiği MC_T dosyalarının MTF performansını '
        'istatistiksel olarak değerlendirir. Her MC dosyası, toleranslar uygulanmış ve kompanzatörü '
        'optimize edilmiş olası bir üretim sistemini temsil eder. Amaç, üretilecek sistemlerin belirli '
        'bir oranının (yield) en az hangi MTF değerini sağlayacağını görmektir.',
        '',
        'ADIM 1 – NOMİNAL DOSYA',
        'Klasörde adı MC_ ile başlamayan dosya nominal tasarım kabul edilir (bu analizde: %s). '
        'Bu dosyada sistemin "Afocal Image Space" modunda olup olmadığına bakılır.' % nominalName,
        afocalPara,
        '',
        'ADIM 2 – MTF HESABI',
        'Her MC_T dosyası açılır ve polikromatik FFT MTF hesaplanır: tüm dalga boyları, '
        'tüm fieldler, tanjansiyel (T) ve sajital (S) ayrı ayrı, 0\'dan Nyquist frekansına '
        '(%.2f cyc/mm) kadar. Diskteki dosyalar değiştirilmez. Açılamayan veya MTF\'i hesaplanamayan '
        'dosyalar özet sayfasında listelenir ve istatistiğe katılmaz.' % maxFreq,
        'Diffraction limit eğrisi (aberasyonsuz ideal sistemin teorik üst sınırı) ilk dosyadan '
        'bir kez alınır; MC dosyaları arasında pratikte değişmez. Kaynak: %s.' % diffSource,
        '',
        'ADIM 3 – İSTATİSTİK: ORTALAMA VE YIELD MTF',
        'Tüm geçerli dosyaların MTF\'leri her frekansta ayrı ayrı istatistiğe sokulur:',
        '•  Ortalama MTF: Dosyaların MTF değerlerinin ortalaması.',
        '•  Yield %X MTF: Dosyaların en az %X\'inin sağladığı (bu değere eşit veya üstünde kalan) MTF '
        'değeri. Örneğin 200 dosyada %90 yield MTF = 0.25 ise sistemlerin en az 180\'inin MTF\'i 0.25 '
        'veya üstündedir. Üretim açısından "sistemlerin %90\'ı en az bu performansı verir" anlamına gelir.',
        'Önemli: Yield eğrisi her frekansta ayrı hesaplanır. Bu yüzden %90 yield eğrisi tek bir gerçek '
        'sistemin MTF eğrisi değildir; her frekanstaki alt sınırların birleşimidir.',
    ]

    explain2 = [
        'NYQUIST FREKANSI NEDİR?',
        'Nyquist frekansı, dedektörün örnekleyebileceği en yüksek uzaysal frekanstır:  '
        'ν_N = 1 / (2 × piksel aralığı). Bir çizgi çifti (bir açık + bir koyu çizgi) iki piksele denk '
        'gelir. Bu analizde piksel aralığı %.2f µm olduğu için Nyquist = %.2f cyc/mm\'dir. Nyquist\'in '
        'üzerindeki detaylar dedektör tarafından doğru örneklenemez (aliasing); bu yüzden grafikler '
        'Nyquist\'e kadar çizilir.' % (pixelPitch_um, maxFreq),
        '•  Nyquist\'teki MTF (grafiğin en sağı): Sistemin, dedektörün çözebileceği en ince detayı ne kadar '
        'kontrastla ilettiğini gösterir. Küçük hedeflerin ve ince çizgilerin seçilebilirliği buna bağlıdır.',
        '•  Nyquist/2\'deki MTF (grafiğin ortası): Orta frekanslardaki kontrastı, yani görüntünün genel '
        'keskinliğini ve algılanan netliğini temsil eder.',
        '',
        'GRAFİK SAYFALARI NASIL OKUNUR?',
        'İlk grafik sayfası ortalama MTF\'i, sonraki sayfalar her yield seviyesinin MTF eğrilerini gösterir. '
        'Her sayfada üstteki grafik tüm fieldleri, alttaki grafik yalnızca on-axis fieldi içerir.',
        '•  Yatay eksen: uzaysal frekans (cyc/mm), 0\'dan Nyquist\'e kadar. Dikey eksen: MTF (0-1).',
        '•  Her renk bir fielddir (F1, F2, ...; liste özet sayfasındadır). Düz çizgi tanjansiyel (T), '
        'kesikli çizgi sajital (S) yöndür.',
        '•  Siyah çizgi diffraction limittir. Hiçbir eğri bunun üzerine çıkamaz; eğriler bu çizgiye ne kadar '
        'yakınsa performans o kadar iyidir.',
        '',
        'SONUÇLAR NASIL YORUMLANIR?',
        '•  %50 yield medyan sistemi temsil eder: sistemlerin yarısı bundan iyi, yarısı kötüdür. Yüksek '
        'yield (%90, %95) eğrileri üretimde neredeyse tüm sistemlerin sağlayacağı alt sınırı gösterir ve '
        'her zaman daha alttadır. Spesifikasyon karşılaştırması genellikle yüksek yield eğrisiyle yapılır.',
        '•  Ortalama MTF ile yüksek yield eğrisi arasındaki fark, toleransların performansı ne kadar '
        'dağıttığını gösterir. Fark büyükse tasarım toleranslara hassastır; toleransları sıkılaştırmak veya '
        'kompanzasyonu iyileştirmek gerekebilir.',
        '•  Fieldler arasındaki fark: Kenar fieldlerin eğrileri on-axis\'e göre belirgin düşükse performansı '
        'kenar fieldler sınırlıyor demektir. Aynı fieldde T ve S eğrilerinin ayrılması astigmatizma / '
        'field curvature etkisini gösterir.',
        '•  Bir MTF şartını kontrol etmek için (örneğin "%90 yield\'de Nyquist\'te MTF ≥ 0.15") ilgili yield '
        'sayfasında o frekanstaki en düşük eğriye bakılır. Sayısal değerler MTF_Results.xlsx dosyasında '
        'her field için frekansa göre verilmiştir.',
    ]

    explainFig1 = zc.text_page('1. ANALİZ YÖNTEMİ', explain1, 'Arial', 10)
    explainFig2 = zc.text_page('2. NYQUIST FREKANSI VE GRAFİKLERİN YORUMU', explain2, 'Arial', 10)

    # --- Assemble pages (frame, header, page numbers), PNG of the plot pages, multi-page PDF
    allFigs = [summaryFig, explainFig1, explainFig2] + levelFigs
    zc.pdf_yaz(allFigs, os.path.join(outFolder, 'MTF_Report.pdf'), 'MTF Yield Analizi  |  %s' % nominalName,
               pngler=[(fig, os.path.join(outFolder, name + '.png')) for fig, name in zip(levelFigs, levelFiles)])

    print('\nResults saved to:\n%s' % outFolder)


if __name__ == '__main__':
    main()
