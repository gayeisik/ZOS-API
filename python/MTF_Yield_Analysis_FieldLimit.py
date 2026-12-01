"""MTF YIELD ANALİZİ - FIELD SINIRLI (ZOS-API, Python)

NE YAPAR
  MTF_Yield_Analysis ile aynı analizi yapar, ancak yalnızca dedektörün
  belirli bir oranına kadar olan fieldleri kullanır (varsayılan %75). MTF
  ölçümü en uç fieldlerde yapılamadığı, yaklaşık %70 fielde kadar yapılabildiği
  için analiz ölçülebilen fieldlerle sınırlandırılır.

NASIL ÇALIŞIR
  1. Kullanıcıdan dedektör formatı (yatay ve dikey piksel sayısı) istenir;
     piksel aralığı User settings'tedir.
  2. Klasör seçilir. Adı "MC_" ile başlamayan .zmx dosyası nominal tasarımdır.
  3. Kullanılacak fieldler YALNIZCA nominal dosyada, bir kez belirlenir; MC_T
     dosyalarında aynı field numaraları kullanılır.
  4. Nominal dosya afokal moddaysa her MC_T dosyasına image yüzeyinden önce
     bir paraxial yüzey eklenir (focal length = thickness = nominal |EFL|) ve
     afokal mod kapatılır; böylece MTF cyc/mm olarak hesaplanır. Değişiklikler
     yalnızca hafızadadır, diskteki dosyalar değişmez.
  5. Her MC_T dosyasında polikromatik FFT MTF hesaplanır (tüm dalga boyları,
     T ve S ayrı, 0'dan Nyquist'e kadar); yalnızca seçilen fieldler saklanır.
     Tüm fieldler tek analizde hesaplanır: OpticStudio fieldleri işlemci
     çekirdeklerine paralel dağıttığı için bu, her fieldi ayrı ayrı
     hesaplatmaktan daha hızlıdır.

HESAPLAR
  Nyquist frekansı = 1000 / (2 × piksel aralığı[µm])  [cyc/mm]
  Tam field (%100) = dedektörün yarım köşegeni
      = 0.5 × sqrt( (yatay piksel × aralık)² + (dikey piksel × aralık)² )
  Field oranı (%) = sqrt(X² + Y²) / yarım köşegen × 100
    - Field tipi yükseklik (object/image height, mm) ise X ve Y doğrudan
      dedektör koordinatı kabul edilir.
    - Field tipi açı ise |EFL| · tan(açı) ile mm'ye çevrilir.
  Oranı fieldLimitPct'ten küçük veya eşit olan fieldler kullanılır.
  Ortalama ve yield MTF: MTF_Yield_Analysis ile aynı (yield %X = dosyaların
  en az %X'inin sağladığı MTF, her frekansta ayrı).

AYARLAR (User settings)
  filePrefix, pixelPitch_um, nFreqPoints, yieldLevels, fieldLimitPct

ÇIKTILAR (seçilen klasörde "MTF ANALİZİ - %75 FIELD" klasörüne)
  MTF_Report.pdf, MTF_Mean.png, MTF_Yield*.png, MTF_Results.xlsx,
  MTF_RawData.mat. PDF A4 sayfalardan oluşur: özet, yöntem ve yorum
  açıklamaları, ortalama MTF ve her yield seviyesi için bir sayfa (üstte seçilen
  fieldler, altta on-axis). Hangi fieldin kullanıldığı ve yüzdesi konsolda,
  PDF özet sayfasında ve Excel "Field Info" sayfasında yazar.

MATLAB sürümü: ../MTF_Yield_Analysis_FieldLimit.m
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
fieldLimitPct = 75             # max relative field used (% of detector half-diagonal)
                               # (MTF can be measured up to ~70 % field)
# FFT MTF sample size: S_64x64 (zc.mtf_hesapla)
# Nominal file: the .zmx file in the folder whose name does NOT start with "MC_"


def main():
    zc.stil_ayarla()

    # Nyquist frequency of the detector, used as the maximum MTF frequency
    maxFreq = 1000 / (2 * pixelPitch_um)   # cyc/mm

    # ---- Ask user for detector format
    answer = zc.inputdlg(['Detector format - horizontal pixel count (e.g. 640):',
                          'Detector format - vertical pixel count (e.g. 512):'],
                         'Detector Format', ['640', '512'])
    if answer is None:
        return
    nPixH, nPixV = zc.sayi(answer[0]), zc.sayi(answer[1])
    if not (np.isfinite(nPixH) and nPixH > 0 and nPixH == round(nPixH)) or \
       not (np.isfinite(nPixV) and nPixV > 0 and nPixV == round(nPixV)):
        zc.hata_cik('Pixel counts must be positive integers.')
    nPixH, nPixV = int(nPixH), int(nPixV)

    # Detector size; full field (100 %) = detector half-diagonal
    detW_mm = nPixH * pixelPitch_um / 1000
    detH_mm = nPixV * pixelPitch_um / 1000
    halfDiag_mm = np.hypot(detW_mm, detH_mm) / 2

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
    paraxialEFL = np.nan       # focal length of the paraxial lens added to afocal files (mm)
    nConverted = 0             # number of afocal MC files converted with a paraxial lens

    print('Computing MTF for %d files...' % nFiles)
    wb = zc.WaitBar('Computing MTF...', 'MTF Analysis')

    try:
        TheSystem = TheApplication.PrimarySystem

        # ---- Nominal file: afocal check and EFL
        if not TheSystem.LoadFile(os.path.join(folderPath, nominalName), False):
            raise RuntimeError('OpticStudio could not load the nominal file: %s' % nominalName)

        nominalAfocal = bool(TheSystem.SystemData.Aperture.AFocalImageSpace)

        # EFL is read in the file's own mode (also used for angle fields)
        nominalEFL = zc.effl(TheSystem)

        if nominalAfocal:
            if not np.isfinite(nominalEFL) or nominalEFL == 0:
                raise RuntimeError('Could not compute the EFL of the nominal file: %s' % nominalName)
            paraxialEFL = abs(nominalEFL)
            print('Nominal file %s is in afocal mode.' % nominalName)
            print('Paraxial lens focal length (|EFL|): %.4f mm' % paraxialEFL)
        else:
            print('Nominal file %s is not in afocal mode.' % nominalName)

        print('Nyquist frequency: %.4f cyc/mm (pixel pitch %.2f um)' % (maxFreq, pixelPitch_um))

        # ---- Field selection (done once, on the nominal file)
        selFields, allRelPct, fieldTypeName = selectFields(TheSystem, halfDiag_mm, nominalEFL, fieldLimitPct)
        nominalNumFields = TheSystem.SystemData.Fields.NumberOfFields
        nominalOnAxis = zc.find_on_axis_field(TheSystem)
        fieldRelPct = allRelPct[np.array(selFields, int) - 1] if selFields else np.array([])

        print('\nDetector: %d x %d px, %.4f x %.4f mm (half-diagonal %.4f mm)'
              % (nPixH, nPixV, detW_mm, detH_mm, halfDiag_mm))
        print('Field type: %s, field limit: %g %% of full field' % (fieldTypeName, fieldLimitPct))
        for i in range(1, nominalNumFields + 1):
            mark = 'used' if i in selFields else 'excluded'
            print('  Field %2d: %6.1f %% -> %s' % (i, allRelPct[i - 1], mark))

        if not selFields:
            raise RuntimeError('No field of the nominal file is within %g %% of the full field.' % fieldLimitPct)

        tStart = time.time()

        for k, name in enumerate(files):
            try:
                # Load optical system
                if not TheSystem.LoadFile(os.path.join(folderPath, name), False):
                    raise RuntimeError('OpticStudio could not load this file.')

                # Nominal is afocal (so MC files are too): add paraxial lens
                # before image, switch afocal mode off
                if nominalAfocal:
                    addParaxialFocus(TheSystem, paraxialEFL)
                    nConverted += 1

                # FFT MTF analysis (diffraction limit requested), cyc/mm
                T, S, labels, dT, dS = zc.mtf_hesapla(TheSystem, maxFreq, freqGrid, 1.0, True, 0)

                if T.shape[1] != nominalNumFields:
                    raise RuntimeError('Number of fields (%d) differs from nominal file (%d).'
                                       % (T.shape[1], nominalNumFields))

                # Keep only the fields selected on the nominal file
                sel0 = [f - 1 for f in selFields]
                T, S = T[:, sel0], S[:, sel0]
                labels = [labels[f] for f in sel0]

                if nFields == 0:
                    nFields = len(selFields)
                    MTF_T = np.full((nFiles, nFreq, nFields), np.nan)
                    MTF_S = MTF_T.copy()
                    fieldLabels = [''] * nFields
                    onAxisField = selFields.index(nominalOnAxis) + 1 if nominalOnAxis in selFields else 1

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

    # ---- Output folder: "MTF ANALİZİ - %75 FIELD"
    outFolder = zc.klasor_olustur(os.path.join(folderPath, 'MTF ANALİZİ - %%%g FIELD' % fieldLimitPct))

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
    sayfalar.append(('Field Info', pd.DataFrame({'Field': np.arange(1, nFields + 1), 'NominalFieldNo': selFields,
                                                 'Description': fieldLabels, 'RelativeField_pct': fieldRelPct})))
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
        'nominalAfocal': nominalAfocal, 'paraxialEFL': float(paraxialEFL),
        'nPixH': nPixH, 'nPixV': nPixV, 'fieldLimitPct': float(fieldLimitPct),
        'selFields': np.array(selFields, float), 'fieldRelPct': np.asarray(fieldRelPct, float)})

    # ---- PDF report (A4): summary, explanation pages, mean MTF page, one page per yield level
    yieldListText = ', '.join(str(y) for y in yieldLevels)

    if nominalAfocal:
        afocalText = ('Evet – %d MC dosyasına paraxial yüzey (f = %.4f mm) eklendi, afokal mod kapatıldı'
                      % (nConverted, paraxialEFL))
        afocalPara = ('Nominal dosya afokal moddadır. Bu modda Zemax MTF\'i açısal frekansta (cyc/mrad) '
                      'verir. MTF\'i cyc/mm olarak almak için her MC_T dosyasında image yüzeyinden önce ideal bir paraxial '
                      'yüzey eklenir (focal length = thickness = nominal |EFL| = %.4f mm) ve afokal mod kapatılır. Paraxial '
                      'yüzey aberasyon eklemez; yalnızca kolime ışını odaklar. Bu değişiklikler hafızada yapılır.'
                      % paraxialEFL)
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
        'Dedektör formatı:    %d x %d piksel (%.4f x %.4f mm)' % (nPixH, nPixV, detW_mm, detH_mm),
        'Field sınırı:        %g %%  (tam field = dedektör yarım köşegeni %.4f mm)' % (fieldLimitPct, halfDiag_mm),
        'Kullanılan field:    %d / %d  (field tipi: %s)' % (nFields, nominalNumFields, fieldTypeName),
        'MTF tipi:            Polikromatik FFT MTF (tüm dalga boyları, seçilen fieldler)',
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
    summaryLines += ['  F%d: %s  (nominal field %d, tam fieldin %%%.1f\'i)' % (f + 1, l, selFields[f], fieldRelPct[f])
                     for f, l in enumerate(fieldLabels)]

    failed = [n for n, v in zip(fileNames, valid) if not v]
    if failed:
        summaryLines += ['', 'Hesaplanamayan dosyalar (%d):' % len(failed)]
        shown = failed[:10]
        summaryLines += ['  ' + n for n in shown]
        if len(failed) > len(shown):
            summaryLines.append('  ... ve %d dosya daha (Excel, Files sayfası)' % (len(failed) - len(shown)))

    summaryFig = zc.text_page('MTF YIELD ANALİZ RAPORU – MAKS. FIELD %%%g' % fieldLimitPct, summaryLines,
                              'Courier New', 8.5)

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
        'ADIM 2 – FIELD SEÇİMİ',
        'MTF ölçümü en uç fieldlerde yapılamadığı için analiz, dedektörün %%%g\'ine kadar olan fieldlerle '
        'sınırlandırılmıştır. Tam field (%%100) dedektörün yarım köşegenidir: %d x %d piksel ve %.2f µm piksel '
        'aralığı için %.4f mm. Her fieldin oranı  sqrt(X² + Y²) / yarım köşegen  ile hesaplanır; oranı sınırın '
        'altında kalan fieldler kullanılır. Seçim yalnızca nominal dosyada bir kez yapılır ve tüm MC '
        'dosyalarında aynı fieldler kullanılır. Bu analizde nominal dosyadaki %d fieldden %d tanesi '
        'kullanılmıştır; liste ve oranlar özet sayfasındadır.'
        % (fieldLimitPct, nPixH, nPixV, pixelPitch_um, halfDiag_mm, nominalNumFields, nFields),
        '',
        'ADIM 3 – MTF HESABI',
        'Her MC_T dosyası açılır ve polikromatik FFT MTF hesaplanır: tüm dalga boyları, '
        'seçilen fieldler, tanjansiyel (T) ve sajital (S) ayrı ayrı, 0\'dan Nyquist frekansına '
        '(%.2f cyc/mm) kadar. Diskteki dosyalar değiştirilmez. Açılamayan veya MTF\'i hesaplanamayan '
        'dosyalar özet sayfasında listelenir ve istatistiğe katılmaz.' % maxFreq,
        'Diffraction limit eğrisi (aberasyonsuz ideal sistemin teorik üst sınırı) ilk dosyadan '
        'bir kez alınır; MC dosyaları arasında pratikte değişmez. Kaynak: %s.' % diffSource,
        '',
        'ADIM 4 – İSTATİSTİK: ORTALAMA VE YIELD MTF',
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
        'Her sayfada üstteki grafik seçilen fieldleri, alttaki grafik yalnızca on-axis fieldi içerir.',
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
    zc.pdf_yaz(allFigs, os.path.join(outFolder, 'MTF_Report.pdf'), 'MTF Yield Analizi (field sınırlı)  |  %s' % nominalName,
               pngler=[(fig, os.path.join(outFolder, name + '.png')) for fig, name in zip(levelFigs, levelFiles)])

    print('\nResults saved to:\n%s' % outFolder)


def addParaxialFocus(TheSystem, focalLength):
    """Image yuzeyinden once paraxial lens ekler (focal length = thickness =
    focalLength) ve afokal modu kapatir; MTF cyc/mm olarak verilir.
    Diskteki dosya degismez."""
    lde = TheSystem.LDE
    imageIdx = lde.NumberOfSurfaces - 1
    lde.InsertNewSurfaceAt(imageIdx)
    surf = lde.GetSurfaceAt(imageIdx)
    surf.ChangeType(surf.GetSurfaceTypeSettings(zc.ZOSAPI.Editors.LDE.SurfaceType.Paraxial))
    focalCell = surf.GetSurfaceCell(zc.ZOSAPI.Editors.LDE.SurfaceColumn.Par1)
    focalCell.DoubleValue = focalLength
    surf.Thickness = focalLength
    surf.Comment = 'Paraxial focus (MTF script)'
    TheSystem.SystemData.Aperture.AFocalImageSpace = False


def selectFields(TheSystem, halfDiag_mm, efl, limitPct):
    """Her fieldin goreli orani (%) = radyal field / dedektor yarim kosegeni.
    limitPct icindeki field numaralarini (1'den) dondurur. Yukseklik fieldleri
    (object/image height, X/Y mm) dogrudan dedektor koordinati kabul edilir;
    aci fieldleri EFL ile goruntu yuksekligine cevrilir."""
    sysFields = TheSystem.SystemData.Fields
    typeName = zc.ad(sysFields.GetFieldType())
    n = sysFields.NumberOfFields
    r_mm = np.zeros(n)

    isAngle = 'angle' in typeName.lower()
    isHeight = 'height' in typeName.lower()

    if isAngle and (not np.isfinite(efl) or efl == 0):
        raise RuntimeError('Angle fields need a valid EFL to convert to image height.')
    if not isAngle and not isHeight:
        raise RuntimeError('Field type "%s" is not supported (use height or angle fields).' % typeName)

    for i in range(1, n + 1):
        fld = sysFields.GetField(i)
        if isAngle:
            r_mm[i - 1] = abs(efl) * np.hypot(np.tan(np.radians(fld.X)), np.tan(np.radians(fld.Y)))
        else:
            r_mm[i - 1] = np.hypot(fld.X, fld.Y)

    relPct = 100 * r_mm / halfDiag_mm
    sel = [i + 1 for i in range(n) if relPct[i] <= limitPct + 1e-9]
    return sel, relPct, typeName


if __name__ == '__main__':
    main()
