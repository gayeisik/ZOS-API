"""KOMPANZATÖR HATASI - MTF ANALİZİ (ZOS-API, Python)

NE YAPAR
  Monte Carlo dosyalarında kompanzatör ideal konumuna optimize edilmiş olarak
  kayıtlıdır. Bu kod, kompanzatör ±δ kadar hatalı konumlandığında MTF'in
  nasıl değiştiğini gösterir; amaç kompanzatör için izin verilebilecek
  konumlandırma hata payını belirlemektir.

NASIL ÇALIŞIR
  1. Klasör seçilir. Adı "MC_" ile başlamayan .zmx dosyası nominal tasarımdır;
     ondan afokal mod, |EFL| ve on-axis field (0,0) okunur.
  2. Her MC_T dosyası açılır ve kompanzatör o dosyanın İÇİNDE bulunur:
     kalınlığı variable olan tek yüzey kompanzatördür. (Toleranslama MC
     dosyalarına coordinate break eklediği için yüzey numaraları nominal
     dosyadan farklıdır.) Variable kalınlık sayısı 1 değilse dosya hata verir
     ve analize katılmaz.
  3. Dosyanın kendi haliyle MTF hesaplanır (0 µm referans).
  4. Her hata payı δ için kompanzatör kalınlığı +δ ve -δ kaydırılır ve iki
     durumda YALNIZCA on-axis fieldin MTF'i hesaplanır (hızlı). Hata eklendikten
     sonra OPTİMİZASYON YAPILMAZ. Her değişiklikten sonra değerin sisteme
     gerçekten uygulandığı kontrol edilir.
  5. On-axis MTF'i daha çok bozan taraf (worst case) seçilir; kompanzatör o
     değere getirilir ve tüm fieldlerin MTF'i yalnızca bu tarafta hesaplanır.
     Hangi tarafın uygulandığı kaydedilir.
  6. Sonunda kompanzatör dosyanın kendi değerine geri alınır; diskteki dosyalar
     değişmez.

HESAPLAR
  MTF: polikromatik FFT MTF, tüm dalga boyları, tüm fieldler, T ve S ayrı,
       0'dan Nyquist'e kadar.  Nyquist = 1000 / (2 × piksel aralığı[µm]) [cyc/mm]
  Afokal dosyalarda frekans ekseni  ν[cyc/mm] = ν[cyc/mrad] × 1000 / |EFL|
  ile çevrilir; MTF değerleri değişmez.
  Kötü taraf ölçütü: on-axis fieldin T ve S MTF'inin tüm frekanslardaki ortalaması.
  Her hata payı için ortalama MTF ve yield MTF (yield %X = dosyaların en az
  %X'inin sağladığı MTF, her frekansta ayrı) hesaplanır.
  Özet tablosu: Nyquist/2 ve Nyquist'te, en kötü field ve on-axis için
  reportYield seviyesindeki MTF.

AYARLAR (User settings)
  filePrefix, pixelPitch_um, nFreqPoints, yieldLevels, reportYield,
  compErrors_um, compSurface (None = otomatik), nFilesMax (hızlı deneme için)

ÇIKTILAR (seçilen klasörde "KOMPANZATÖR ANALİZİ" klasörüne)
  Compensator_Report.pdf   : A4; özet, yöntem ve yorum açıklamaları, her hata
                             payı için bir MTF sayfası (üstte tüm fieldler,
                             altta on-axis, siyah: diffraction limit)
  MTF_Yield*_CompError_*um.png : MTF sayfaları
  Compensator_Results.xlsx : hata payına göre MTF tablosu, her hata payı için
                             MTF eğrileri, her dosyada bulunan kompanzatör
                             yüzeyi ve uygulanan işaretli hata (+δ / -δ)
  Compensator_RawData.mat  : her dosyanın ham MTF eğrileri
  Konsol                   : ilk dosya için kontrol çıktısı (bulunan yüzey ve
                             hata payına göre on-axis MTF)

MATLAB sürümü: ../Compensator_Error_MTF.m
"""

import os
import time

import numpy as np
import pandas as pd
from scipy.io import savemat

import zos_common as zc

# ===================== User settings =====================
filePrefix = 'MC_T'                 # only files starting with this are used
pixelPitch_um = 15                  # detector pixel pitch (um)
nFreqPoints = 100                   # number of frequency steps from 0 to maxFreq
yieldLevels = [50, 80, 90, 95]      # yield levels (%)
reportYield = 90                    # yield level shown in the per-error MTF plots
compErrors_um = [10, 20, 30, 40, 50]  # compensator setting errors (+/- um)
compSurface = None                  # None = automatic: the only VARIABLE thickness in each MC file
                                    # (a number here is the surface number in the MC files)
nFilesMax = None                    # use only the first N MC files (e.g. 50 for a quick test); None = all
# FFT MTF sample size: S_64x64 (zc.mtf_hesapla)
# Nominal file: the .zmx file in the folder whose name does NOT start with "MC_"
#
# The compensator is found in every MC file itself. Tolerancing inserts
# coordinate breaks into the MC files, so their surface numbers differ from
# the nominal file; the compensator is the only variable thickness.
#
# For every MC file and every error d, the compensator thickness is set to
# (compensated value + d) and (compensated value - d) and only the on-axis
# MTF is computed. The worse of the two (lower on-axis MTF: mean of T and S
# over all frequencies) is chosen; the MTF of all fields is then computed at
# that side only, and the chosen signed error (e.g. +10 or -10 um) is reported.


def main():
    zc.stil_ayarla()

    # Nyquist frequency of the detector, used as the maximum MTF frequency
    maxFreq = 1000 / (2 * pixelPitch_um)   # cyc/mm

    if reportYield not in yieldLevels:
        zc.hata_cik('reportYield (%g) must be one of yieldLevels.' % reportYield)

    # ---- Select folder
    folderPath = zc.uigetdir('Select Zemax folder')
    if folderPath is None:
        return

    files = zc.mc_dosyalari(folderPath, filePrefix)
    if not files:
        zc.hata_cik('No ZMX files starting with "%s" found.' % filePrefix)
    if nFilesMax is not None:
        files = files[:nFilesMax]
    nFiles = len(files)

    nominalName = zc.nominal_sec(folderPath)
    if nominalName is None:
        return

    # ---- Initialize ZOS-API connection
    TheApplication = zc.baglan()

    # ---- Compute MTF for each MC file and each compensator error
    freqGrid = np.linspace(0, maxFreq, nFreqPoints + 1)
    nFreq = freqGrid.size

    nErr = len(compErrors_um)
    levelErrors_um = [0] + list(compErrors_um)   # level 1: no error (compensated file as is)
    nLevels = nErr + 1

    fileNames = list(files)
    status = [''] * nFiles
    MTF_T = MTF_S = None                 # nFiles x nFreq x nFields x nLevels
    worstSign = np.full((nFiles, nErr), np.nan)   # +1: +d was worse, -1: -d was worse (on-axis MTF)
    compSurfUsed = np.full(nFiles, np.nan)        # compensator surface number found in each MC file
    compComment = ''                              # comment of the compensator surface (first valid file)
    compThickness = np.full(nFiles, np.nan)       # compensated thickness of each MC file
    fieldLabels = []
    nFields = 0
    diffT = diffS = None
    diffSource = ''
    paraxialEFL = np.nan
    freqScale = 1.0         # Zemax frequency -> cyc/mm (1000/|EFL| for afocal files)
    checkPrinted = False    # check output is printed for the first valid file only
    maxChange = 0.0         # largest MTF change caused by the errors in that file

    print('Computing MTF for %d files x %d compensator errors (+/-)...' % (nFiles, nErr))
    wb = zc.WaitBar('Computing MTF...', 'Compensator Error Analysis')

    try:
        TheSystem = TheApplication.PrimarySystem

        # ---- Nominal file: afocal check, EFL, compensator, on-axis field
        if not TheSystem.LoadFile(os.path.join(folderPath, nominalName), False):
            raise RuntimeError('OpticStudio could not load the nominal file: %s' % nominalName)

        nominalAfocal = bool(TheSystem.SystemData.Aperture.AFocalImageSpace)
        if nominalAfocal:
            # EFL is read in the file's own (afocal) mode
            nominalEFL = zc.effl(TheSystem)
            if not np.isfinite(nominalEFL) or nominalEFL == 0:
                raise RuntimeError('Could not compute the EFL of the nominal file: %s' % nominalName)
            paraxialEFL = abs(nominalEFL)
            freqScale = 1000 / paraxialEFL   # afocal MTF is in cyc/mrad
            print('Nominal file %s is in afocal mode, |EFL| = %.4f mm' % (nominalName, paraxialEFL))
        else:
            print('Nominal file %s is not in afocal mode.' % nominalName)

        lensUnitsPerMm = zc.units_per_mm(TheSystem)
        onAxisField = zc.find_on_axis_field(TheSystem)      # 1-based
        oa = onAxisField - 1

        print('Nyquist frequency: %.4f cyc/mm (pixel pitch %.2f um)' % (maxFreq, pixelPitch_um))

        tStart = time.time()

        for k, name in enumerate(files):
            try:
                # Load optical system
                if not TheSystem.LoadFile(os.path.join(folderPath, name), False):
                    raise RuntimeError('OpticStudio could not load this file.')

                # Compensator surface of THIS file (numbers differ from the nominal file)
                surfNo = zc.find_variable_thickness(TheSystem) if compSurface is None else compSurface
                compSurfUsed[k] = surfNo

                t0 = zc.get_compensator(TheSystem, surfNo)
                compThickness[k] = t0

                # Level 1: compensated file, no error (no optimization is run anywhere)
                T0, S0, labels, dT, dS = zc.mtf_hesapla(TheSystem, maxFreq, freqGrid, freqScale,
                                                        diffT is None, 0)

                # First successful file defines the number of fields
                if nFields == 0:
                    nFields = T0.shape[1]
                    MTF_T = np.full((nFiles, nFreq, nFields, nLevels), np.nan)
                    MTF_S = MTF_T.copy()
                    fieldLabels = list(labels)
                elif T0.shape[1] != nFields:
                    raise RuntimeError('Number of fields (%d) differs from first file (%d).' % (T0.shape[1], nFields))

                if diffT is None:
                    if dT is not None:
                        diffT, diffS = dT, dS
                        diffSource = 'OpticStudio FFT MTF'
                    else:
                        diffT = zc.analytic_diff_limit(TheSystem, freqGrid)
                        diffS = diffT.copy()
                        diffSource = 'Analytical (circular aperture, working F/#)'

                MTF_T[k, :, :, 0] = T0
                MTF_S[k, :, :, 0] = S0

                # Levels 2..end: +/- compensator error, keep the worse one
                for e in range(nErr):
                    d = compErrors_um[e] / 1000 * lensUnitsPerMm   # um -> lens units

                    # Step 1: worse side decided by the on-axis field only (fast).
                    # Each change is checked to be really applied before the MTF is computed.
                    zc.set_compensator(TheSystem, surfNo, t0 + d)
                    Tp, Sp, _, _, _ = zc.mtf_hesapla(TheSystem, maxFreq, freqGrid, freqScale, False, onAxisField)
                    onAxisPlus = np.mean(np.concatenate([Tp.ravel(), Sp.ravel()]))

                    zc.set_compensator(TheSystem, surfNo, t0 - d)
                    Tm, Sm, _, _, _ = zc.mtf_hesapla(TheSystem, maxFreq, freqGrid, freqScale, False, onAxisField)
                    onAxisMinus = np.mean(np.concatenate([Tm.ravel(), Sm.ravel()]))

                    worstSign[k, e] = 1 if onAxisPlus <= onAxisMinus else -1

                    # Step 2: MTF of all fields at the worse side only
                    zc.set_compensator(TheSystem, surfNo, t0 + worstSign[k, e] * d)
                    Tw, Sw, _, _, _ = zc.mtf_hesapla(TheSystem, maxFreq, freqGrid, freqScale, False, 0)
                    if Tw.shape[1] != nFields:
                        raise RuntimeError('Number of fields (%d) differs from first file (%d).'
                                           % (Tw.shape[1], nFields))

                    MTF_T[k, :, :, e + 1] = Tw
                    MTF_S[k, :, :, e + 1] = Sw

                    # Check output for the first file: does the MTF react to the error?
                    if not checkPrinted:
                        if e == 0:
                            compComment = str(TheSystem.LDE.GetSurfaceAt(surfNo).Comment)
                            print('\nCheck on %s: compensator = thickness of surface %d %s, value %.6f'
                                  % (name, surfNo, compComment, t0))
                            print('  on-axis mean MTF without error: %.4f'
                                  % np.mean(np.concatenate([T0[:, oa], S0[:, oa]])))
                        print('  +%g um: %.4f   -%g um: %.4f   -> applied %+g um'
                              % (compErrors_um[e], onAxisPlus, compErrors_um[e], onAxisMinus,
                                 worstSign[k, e] * compErrors_um[e]))
                        maxChange = max(maxChange, float(np.max(np.abs(Tw - T0))))

                if not checkPrinted:
                    checkPrinted = True
                    if maxChange < 1e-6:
                        zc.uyari('The MTF did not change when the compensator thickness was changed. '
                                 'Surface %d is probably not the real compensator, or its thickness has no '
                                 'effect (e.g. it is in collimated space). Check compSurface.' % surfNo)
                    print('')

                zc.set_compensator(TheSystem, surfNo, t0)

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

    MTF_T_valid = np.clip(MTF_T[valid], 0, 1)
    MTF_S_valid = np.clip(MTF_S[valid], 0, 1)
    diffT = np.clip(diffT, 0, 1)
    diffS = np.clip(diffS, 0, 1)

    fieldLabels = [l if l else 'Field %d' % (f + 1) for f, l in enumerate(fieldLabels)]

    print('Valid files: %d / %d (computation time: %.1f s)' % (nValid, nFiles, time.time() - tStart))

    # ---- Mean MTF and yield MTF curves for each compensator error level
    nYield = len(yieldLevels)
    meanT = MTF_T_valid.mean(axis=0)     # nFreq x nFields x nLevels
    meanS = MTF_S_valid.mean(axis=0)
    yieldT = np.zeros((nFreq, nYield, nFields, nLevels))
    yieldS = np.zeros((nFreq, nYield, nFields, nLevels))
    for lev in range(nLevels):
        for f in range(nFields):
            for y, lvl in enumerate(yieldLevels):
                yieldT[:, y, f, lev] = zc.yield_value(MTF_T_valid[:, :, f, lev], lvl)
                yieldS[:, y, f, lev] = zc.yield_value(MTF_S_valid[:, :, f, lev], lvl)

    # ---- Sensitivity: yield MTF vs compensator error at Nyquist/2 and Nyquist
    # Worst field and direction (min over all fields, T and S)
    keyFreqs = [maxFreq / 2, maxFreq]
    keyIdx = [int(np.argmin(np.abs(freqGrid - kf))) for kf in keyFreqs]

    sensYield = np.zeros((nLevels, nYield, 2))   # worst field
    sensMean = np.zeros((nLevels, 2))            # worst field, mean MTF
    sensOnAxis = np.zeros((nLevels, 2))          # on-axis field, report yield
    ry = yieldLevels.index(reportYield)

    for lev in range(nLevels):
        for q in range(2):
            i = keyIdx[q]
            for y in range(nYield):
                sensYield[lev, y, q] = min(yieldT[i, y, :, lev].min(), yieldS[i, y, :, lev].min())
            sensMean[lev, q] = min(meanT[i, :, lev].min(), meanS[i, :, lev].min())
            sensOnAxis[lev, q] = min(yieldT[i, ry, oa, lev], yieldS[i, ry, oa, lev])

    # ---- Output folder: "KOMPANZATÖR ANALİZİ"
    outFolder = zc.klasor_olustur(os.path.join(folderPath, 'KOMPANZATÖR ANALİZİ'))

    # ---- Plot pages: one page per error level, all fields (top), on-axis field (bottom)
    validSign = worstSign[valid]
    levelFigs = []
    for lev in range(nLevels):
        if lev == 0:
            levelName = 'Kompanzatör hatası yok (0 µm)'
        else:
            e = lev - 1
            levelName = ('Kompanzatör hatası ±%g µm (uygulanan: +%g: %d dosya, -%g: %d dosya)'
                         % (compErrors_um[e], compErrors_um[e], np.sum(validSign[:, e] == 1),
                            compErrors_um[e], np.sum(validSign[:, e] == -1)))
        levelFigs.append(zc.mtf_sayfasi('%d%% yield MTF – %s' % (reportYield, levelName), freqGrid, diffT, diffS,
                                        yieldT[:, ry, :, lev], yieldS[:, ry, :, lev], fieldLabels,
                                        onAxisField, maxFreq))

    # ---- Export Excel
    outputFile = os.path.join(outFolder, 'Compensator_Results.xlsx')
    sayfalar = []

    # Sensitivity table
    Sens = pd.DataFrame({'CompError_um': levelErrors_um})
    for q, tag in enumerate(['NyqHalf', 'Nyq']):
        for y, lvl in enumerate(yieldLevels):
            Sens['Yield%d_%s' % (lvl, tag)] = sensYield[:, y, q]
        Sens['Mean_%s' % tag] = sensMean[:, q]
    sayfalar.append(('Sensitivity', Sens))

    # Report-yield MTF curves for each error level
    for lev in range(nLevels):
        LevelTable = pd.DataFrame({'Frequency_cyc_mm': freqGrid})
        for f in range(nFields):
            LevelTable['F%d_T' % (f + 1)] = yieldT[:, ry, f, lev]
            LevelTable['F%d_S' % (f + 1)] = yieldS[:, ry, f, lev]
        sayfalar.append(('Yield%d Err %gum' % (reportYield, levelErrors_um[lev]), LevelTable))

    # Applied (worse-side) signed compensator error in um for each file, e.g. +10 or -10
    WorstSide = pd.DataFrame({'FileName': fileNames, 'CompSurface': compSurfUsed, 'CompThickness': compThickness})
    for e in range(nErr):
        WorstSide['Err%gum_applied_um' % compErrors_um[e]] = worstSign[:, e] * compErrors_um[e]
    WorstSide['Status'] = status
    sayfalar.append(('Worse Side', WorstSide))

    sayfalar.append(('Field Info', pd.DataFrame({'Field': np.arange(1, nFields + 1), 'Description': fieldLabels})))
    sayfalar.append(('Diffraction Limit', pd.DataFrame({'Frequency_cyc_mm': freqGrid,
                                                        'DiffLimit_T': diffT, 'DiffLimit_S': diffS})))
    zc.excel_yaz(outputFile, sayfalar)

    # Raw per-file MTF curves for further analysis
    savemat(os.path.join(outFolder, 'Compensator_RawData.mat'), {
        'freqGrid': freqGrid.reshape(-1, 1), 'MTF_T': MTF_T, 'MTF_S': MTF_S,
        'levelErrors_um': np.array(levelErrors_um, float), 'worstSign': worstSign,
        'compThickness': compThickness.reshape(-1, 1), 'compSurfUsed': compSurfUsed.reshape(-1, 1),
        'diffT': diffT.reshape(-1, 1), 'diffS': diffS.reshape(-1, 1),
        'fileNames': zc.hucre_dizisi(fileNames), 'status': zc.hucre_dizisi(status),
        'fieldLabels': zc.hucre_dizisi(fieldLabels), 'yieldLevels': np.array(yieldLevels, float),
        'pixelPitch_um': float(pixelPitch_um), 'maxFreq': float(maxFreq), 'nominalName': nominalName,
        'nominalAfocal': nominalAfocal, 'paraxialEFL': float(paraxialEFL)})

    # ---- PDF report (A4): summary, explanation pages, one MTF page per error level
    errListText = ', '.join(zc.gnum(e) for e in compErrors_um)
    compSurfText = ', '.join('%d' % s for s in np.unique(compSurfUsed[valid]))

    if nominalAfocal:
        afocalText = ('Evet – MTF cyc/mrad olarak hesaplandı, 1000/|EFL| ile cyc/mm\'ye çevrildi (|EFL| = %.4f mm)'
                      % paraxialEFL)
        afocalExplain = ('Bu analizde nominal dosya afokal moddadır: |EFL| = %.4f mm, '
                         'ölçek katsayısı 1000/|EFL| = %.4f.' % (paraxialEFL, freqScale))
    else:
        afocalText = 'Hayır'
        afocalExplain = 'Bu analizde nominal dosya afokal modda değildir; MTF doğrudan cyc/mm olarak alınır.'

    # --- Page: summary
    summaryLines = [
        'Tarih:               %s' % zc.simdi(),
        'Klasör:              %s' % folderPath,
        'Nominal dosya:       %s' % nominalName,
        'MC dosyaları:        %s*  (geçerli: %d / %d)' % (filePrefix, nValid, nFiles),
        'Afokal mod:          %s' % afocalText,
        'Kompanzatör:         MC dosyalarında yüzey %s kalınlığı %s (tek variable kalınlık)' % (compSurfText, compComment),
        'Kompanzatör hatası:  ±%s µm' % errListText,
        'Piksel aralığı:      %.2f µm' % pixelPitch_um,
        'Nyquist frekansı:    %.2f cyc/mm  (Nyquist/2 = %.2f cyc/mm)' % (maxFreq, maxFreq / 2),
        'Yield seviyeleri:    %s %%' % ', '.join(str(y) for y in yieldLevels),
        'MTF tipi:            Polikromatik FFT MTF (tüm dalga boyları, tüm fieldler)',
        'Diffraction limit:   %s' % diffSource,
        '',
        '%d%% YIELD MTF ÖZETİ' % reportYield,
        'Field: en kötü field ve en kötü yön (T/S)    Axis: on-axis field, T/S\'nin kötüsü',
        '',
    ]
    header = '%-10s%-26s%11s%11s%11s%11s' % ('Hata(µm)', 'Uygulanan (dosya sayısı)',
                                             'Field N/2', 'Field N', 'Axis N/2', 'Axis N')
    summaryLines += [header, '-' * len(header)]
    for lev in range(nLevels):
        if lev == 0:
            sideText = '-'
        else:
            e = lev - 1
            sideText = '+%g: %d   -%g: %d' % (compErrors_um[e], np.sum(validSign[:, e] == 1),
                                              compErrors_um[e], np.sum(validSign[:, e] == -1))
        summaryLines.append('%-10g%-26s%11.4f%11.4f%11.4f%11.4f' % (
            levelErrors_um[lev], sideText, sensYield[lev, ry, 0], sensYield[lev, ry, 1],
            sensOnAxis[lev, 0], sensOnAxis[lev, 1]))

    summaryLines += ['', 'N/2 = Nyquist/2, N = Nyquist', '', 'FIELDLER (grafiklerde düz çizgi = T, kesikli çizgi = S)']
    summaryLines += ['  F%d: %s' % (f + 1, l) for f, l in enumerate(fieldLabels)]

    failed = [n for n, v in zip(fileNames, valid) if not v]
    if failed:
        summaryLines += ['', 'Hesaplanamayan dosyalar (%d):' % len(failed)]
        shown = failed[:8]
        summaryLines += ['  ' + n for n in shown]
        if len(failed) > len(shown):
            summaryLines.append('  ... ve %d dosya daha (Excel, Worse Side sayfası)' % (len(failed) - len(shown)))

    summaryFig = zc.text_page('KOMPANZATÖR HATASI – MTF ANALİZ RAPORU', summaryLines, 'Courier New', 8.5)

    # --- Explanation pages
    explain1 = [
        'AMAÇ',
        'Monte Carlo (MC) tolerans analizinde her MC_T dosyası, toleranslar uygulandıktan sonra '
        'kompanzatör en iyi konuma optimize edilerek kaydedilir. Gerçek sistemde ise kompanzatör bu '
        'ideal konuma tam olarak getirilemez: motor adımı, mekanik boşluk (backlash), odak ayarındaki '
        'ölçüm belirsizliği ve ısıl kaymalar küçük bir konumlandırma hatası bırakır. Bu analiz, '
        'kompanzatör ±δ kadar hatalı konumlandığında MTF\'in nasıl değiştiğini gösterir ve kompanzatör '
        'için izin verilebilecek hata payının belirlenmesini sağlar.',
        '',
        'ADIM 1 – NOMİNAL DOSYA',
        'Klasörde adı MC_ ile başlamayan dosya nominal tasarım kabul edilir (bu analizde: %s). '
        'Bu dosyadan şunlar okunur:' % nominalName,
        '•  Afokal mod: Sistem "Afocal Image Space" modundaysa Zemax MTF\'i açısal frekansta (cyc/mrad) '
        'verir. Bu durumda |EFL| okunur ve frekanslar  ν[cyc/mm] = ν[cyc/mrad] × 1000 / |EFL|  ile '
        'cyc/mm\'ye çevrilir. MTF değerleri değişmez, sadece frekans ekseni ölçeklenir. ' + afocalExplain,
        '•  On-axis field: Koordinatı (0, 0) olan fielddir.',
        '',
        'ADIM 2 – KOMPANZATÖRÜN BULUNMASI VE REFERANS MTF (0 µm)',
        'Tolerans analizi MC dosyalarına tilt/decenter için yeni yüzeyler (coordinate break) eklediği '
        'için MC dosyalarındaki yüzey numaraları nominal dosyadan farklıdır. Bu yüzden kompanzatör her MC '
        'dosyasının içinde aranır: kalınlığı variable (V) olan tek yüzey kompanzatördür (bu analizde: MC '
        'dosyalarında yüzey %s). Variable kalınlık sayısı 1 değilse o dosya hata verir ve analize katılmaz.'
        % compSurfText,
        'Her MC_T dosyası kaydedildiği (kompanze edilmiş) haliyle açılır ve polikromatik FFT MTF '
        'hesaplanır: tüm dalga boyları, tüm fieldler, tanjansiyel (T) ve sajital (S) ayrı ayrı, 0\'dan '
        'Nyquist frekansına (%.2f cyc/mm) kadar. Bu sonuç "0 µm" referansıdır ve kompanzatör hatası '
        'olmayan durumu gösterir.' % maxFreq,
        '',
        'ADIM 3 – KOMPANZATÖR HATASI (±δ)',
        'Her hata payı δ (%s µm) için kompanzatör kalınlığı önce +δ, sonra -δ kaydırılır ve her iki '
        'durumda yalnızca on-axis fieldin MTF\'i hesaplanır. On-axis fieldin ortalama MTF\'i (T ve S, tüm '
        'frekanslar) daha düşük olan taraf "kötü taraf" kabul edilir. Kompanzatör bu kötü taraftaki '
        'değere getirilir ve tüm fieldlerin MTF\'i bu konumda hesaplanır; o dosya için bu sonuç '
        'kullanılır. Böylece her dosyada en kötü durum (worst case) alınmış olur.' % errListText,
        'Her dosyada hangi tarafın (+δ veya -δ) uygulandığı Excel\'deki "Worse Side" sayfasında, toplam '
        'dosya sayıları ise özet tablosunda ve her MTF sayfasının başlığında verilir.',
        'Hata eklendikten sonra hiçbir optimizasyon yapılmaz; MTF doğrudan hatalı kompanzatör konumunda '
        'hesaplanır. Kod her değişiklikten sonra değerin sisteme gerçekten uygulandığını kontrol eder.',
        'Not: Kötü taraf on-axis fielde göre seçildiği için bazı kenar fieldlerde diğer taraf daha kötü '
        'olabilir. Hesaptan sonra kompanzatör dosyanın kendi değerine geri alınır; diskteki dosyalar '
        'değiştirilmez.',
        '',
        'ADIM 4 – İSTATİSTİK: ORTALAMA VE YIELD MTF',
        'Her hata payı için tüm geçerli dosyaların MTF\'leri her frekansta ayrı ayrı istatistiğe sokulur:',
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
        'üzerindeki detaylar dedektör tarafından doğru örneklenemez (aliasing); bu yüzden MTF yalnızca '
        'Nyquist\'e kadar hesaplanır.' % (pixelPitch_um, maxFreq),
        '•  Nyquist\'teki MTF: Sistemin, dedektörün çözebileceği en ince detayı ne kadar kontrastla '
        'ilettiğini gösterir. Küçük hedeflerin ve ince çizgilerin seçilebilirliği buna bağlıdır.',
        '•  Nyquist/2\'deki MTF: Orta frekanslardaki kontrastı, yani görüntünün genel keskinliğini ve '
        'algılanan netliğini temsil eder.',
        'Kompanzatör hatası esas olarak odak kayması (defocus) üretir. Defocus yüksek frekansları daha çok '
        'etkilediği için Nyquist\'teki MTF genellikle Nyquist/2\'dekinden daha hızlı düşer.',
        '',
        'KOMPANZATÖR HATA PAYI NASIL BELİRLENİR?',
        '1.  MTF şartını belirle, örneğin: "%90 yield\'de Nyquist\'te MTF ≥ 0.15".',
        '2.  Özet sayfasındaki tabloda ve MTF sayfalarında, hata payı büyüdükçe MTF\'in bu şartın altına '
        'indiği ilk hata payını bul. Şartı hâlâ sağlayan en büyük hata payı, izin verilebilecek en büyük '
        'kompanzatör hatasıdır. İki hata payı arasında doğrusal değişim kabul edilebilir.',
        '3.  Güvenlik payı bırak: bulunan değerin biraz altını spesifikasyon olarak seç (diğer hata '
        'kaynakları ve modelleme belirsizlikleri için).',
        '4.  Bu değeri mekanizmanın gerçek kabiliyetiyle (motor adımı, boşluk, odak ayarı hassasiyeti, '
        'sıcaklık) karşılaştır. Mekanizma bu hassasiyeti sağlayamıyorsa mekanizma ya da optik tasarım '
        '(odak derinliği) iyileştirilmelidir.',
        '',
        'MTF EĞRİSİ SAYFALARI NASIL OKUNUR?',
        'Her hata payı için bir sayfa vardır. Üstteki grafik tüm fieldlerin, alttaki grafik '
        'on-axis fieldin %d%% yield MTF eğrisini gösterir. Düz çizgi tanjansiyel (T), kesikli çizgi '
        'sajital (S); siyah çizgi diffraction limit, yani aberasyonsuz ideal sistemin teorik üst '
        'sınırıdır. Eğriler diffraction limitine ne kadar yakınsa performans o kadar iyidir.' % reportYield,
        'Hata payı arttıkça eğrilerin aşağı inmesi beklenir. Aynı fieldde T ve S eğrilerinin birbirinden '
        'ayrılması astigmatizma / field curvature etkisini gösterir. Sayfa başlığında, o hata payında '
        'kaç dosyaya +δ ve kaç dosyaya -δ uygulandığı yazar.',
    ]

    explainFig1 = zc.text_page('1. ANALİZ YÖNTEMİ', explain1, 'Arial', 10)
    explainFig2 = zc.text_page('2. NYQUIST FREKANSI, HATA PAYI VE MTF SAYFALARI', explain2, 'Arial', 10)

    # --- Assemble pages: frame, header and page numbers; PNG of the plot pages; PDF
    allFigs = [summaryFig, explainFig1, explainFig2] + levelFigs
    pngler = [(levelFigs[lev], os.path.join(outFolder, 'MTF_Yield%d_CompError_%gum.png'
                                            % (reportYield, levelErrors_um[lev]))) for lev in range(nLevels)]
    zc.pdf_yaz(allFigs, os.path.join(outFolder, 'Compensator_Report.pdf'),
               'Kompanzatör Hatası – MTF Analizi  |  %s' % nominalName, pngler=pngler)

    print('\nResults saved to:\n%s' % outFolder)


if __name__ == '__main__':
    main()
