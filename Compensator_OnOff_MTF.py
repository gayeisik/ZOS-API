"""KOMPANZATÖRÜN KATKISI - KOMPANZATÖRLÜ / KOMPANZATÖRSÜZ MTF (ZOS-API, Python)

NE YAPAR
  Aynı Monte Carlo dosyalarında MTF'i iki durumda hesaplar ve karşılaştırır:
    - KOMPANZATÖRLÜ  : dosyanın kendi hali (Zemax kompanzatörü optimize etmiş)
    - KOMPANZATÖRSÜZ : aynı dosya, kompanzatör nominal konumuna geri alınmış
  Böylece toleransların toplam zararı, kompanzatörün geri kazandırdığı kısım
  ve kompanzasyondan sonra kalan kayıp ayrı ayrı görülür. Örneğin MC yalnızca
  afokal grubun toleranslarıyla koşulduysa, afokal gruptan gelen hatanın ne
  kadarının kompanzatörle düzeltildiği gösterilir.

NASIL ÇALIŞIR
  1. Klasör seçilir. Adı "MC_" ile başlamayan .zmx dosyası nominal tasarımdır.
     Ondan afokal mod, |EFL|, on-axis field (0,0), nominal MTF ve
     kompanzatörün NOMİNAL kalınlığı okunur (kompanzatör = tek variable
     kalınlık; bulunamazsa tolerans editöründeki COMP satırı).
  2. Her MC_T dosyası açılır. Kompanzatör o dosyanın içinde ayrı bulunur:
     kalınlığı variable olan tek yüzey. (Toleranslama MC dosyalarına coordinate
     break eklediği için yüzey numaraları nominal dosyadan farklıdır.) Variable
     kalınlık sayısı 1 değilse dosya hata verir ve analize katılmaz.
  3. Dosyanın kendi haliyle MTF hesaplanır (kompanzatörlü).
  4. Kompanzatör kalınlığı nominal değere getirilir, değerin uygulandığı
     kontrol edilir ve MTF yeniden hesaplanır (kompanzatörsüz). Optimizasyon
     yapılmaz. Sonra kompanzatör dosyanın kendi değerine geri alınır; diskteki
     dosyalar değişmez.
  İki durum aynı bozulmuş sistemden çıktığı için dosyalar birebir eşleşir;
  ikinci bir Monte Carlo koşusuna ve sabit seed'e gerek yoktur.

HESAPLAR
  MTF: polikromatik FFT MTF, tüm dalga boyları, tüm fieldler, T ve S ayrı,
       0'dan Nyquist'e kadar. Nyquist = 1000 / (2 × piksel aralığı[µm]) [cyc/mm]
  Afokal dosyalarda frekans ekseni ν[cyc/mm] = ν[cyc/mrad] × 1000 / |EFL|.
  Kompanzatör hareketi = MC dosyasındaki kalınlık − nominal kalınlık.
  Dosya başına en kötü MTF = tüm fieldlerin T ve S MTF'inin en düşüğü.
  Yield %X MTF = dosyaların en az %X'inin sağladığı MTF (her frekansta ayrı).
  Geri kazanım (%) = (yield_kompanzatörlü − yield_kompanzatörsüz) /
                     (nominal − yield_kompanzatörsüz) × 100
    %100: kompanzatör toleransların zararını tamamen geri kazandırıyor.
    %0  : kompanzatör hiçbir şey kazandırmıyor.

AYARLAR (User settings)
  filePrefix, pixelPitch_um, nFreqPoints, yieldLevels, reportYield,
  keyFreqFrac, nFilesMax

ÇIKTILAR (seçilen klasörde "KOMPANZATÖR KATKI ANALİZİ" klasörüne)
  Compensator_OnOff_Report.pdf : A4; özet ve sonuçlar, yöntem, yorum, grafikler
  *.png                        : grafik sayfaları
  Compensator_OnOff_Results.xlsx : dosya bazında sonuçlar, yield eğrileri
  Compensator_OnOff_RawData.mat  : her dosyanın iki durumdaki ham MTF eğrileri

MATLAB sürümü: ../Compensator_OnOff_MTF.m
"""

import os
import time

import numpy as np
import pandas as pd
from scipy.io import savemat

import zos_common as zc

# ===================== User settings =====================
filePrefix = 'MC_T'              # only files starting with this are used
pixelPitch_um = 15               # detector pixel pitch (um)
nFreqPoints = 100                # number of frequency steps from 0 to maxFreq
yieldLevels = [50, 80, 90, 95]   # yield levels (%)
reportYield = 90                 # yield level used in the plots and the summary
keyFreqFrac = [0.5, 1.0]         # summary frequencies as fractions of Nyquist (first one is used in the plots)
nFilesMax = None                 # use only the first N MC files (e.g. 20 for a quick test); None = all
# FFT MTF sample size: S_64x64 (zc.mtf_hesapla)
# Nominal file: the .zmx file in the folder whose name does NOT start with "MC_"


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

    # ---- Compute MTF of every MC file with and without compensation
    freqGrid = np.linspace(0, maxFreq, nFreqPoints + 1)
    nFreq = freqGrid.size

    fileNames = list(files)
    status = [''] * nFiles
    MTF_T_on = MTF_S_on = None       # nFiles x nFreq x nFields, compensated (file as saved)
    MTF_T_off = MTF_S_off = None     # nFiles x nFreq x nFields, compensator at nominal
    compSurfUsed = np.full(nFiles, np.nan)    # compensator surface found in each MC file
    compThickness = np.full(nFiles, np.nan)   # compensated thickness of each MC file
    fieldLabels = []
    nFields = 0
    paraxialEFL = np.nan
    freqScale = 1.0                  # Zemax frequency -> cyc/mm (1000/|EFL| for afocal files)
    checkPrinted = False

    print('Computing MTF for %d files (with and without compensation)...' % nFiles)
    wb = zc.WaitBar('Computing MTF...', 'Compensator On/Off Analysis')

    try:
        TheSystem = TheApplication.PrimarySystem

        # ---- Nominal file: afocal check, EFL, on-axis field, nominal MTF and compensator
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

        onAxisField = zc.find_on_axis_field(TheSystem)   # 1-based
        oa = onAxisField - 1

        nomSurf, nomSource = findNominalCompensator(TheSystem)
        tNominal = zc.get_compensator(TheSystem, nomSurf)
        nomComment = str(TheSystem.LDE.GetSurfaceAt(nomSurf).Comment)
        print('Nominal compensator: thickness of surface %d %s = %.6f (%s)'
              % (nomSurf, nomComment, tNominal, nomSource))

        nomT, nomS, _, dT, dS = zc.mtf_hesapla(TheSystem, maxFreq, freqGrid, freqScale, True, 0)
        if dT is not None:
            diffT, diffS = dT, dS
            diffSource = 'OpticStudio FFT MTF'
        else:
            diffT = zc.analytic_diff_limit(TheSystem, freqGrid)
            diffS = diffT.copy()
            diffSource = 'Analytical (circular aperture, working F/#)'

        print('Nyquist frequency: %.4f cyc/mm (pixel pitch %.2f um)' % (maxFreq, pixelPitch_um))

        tStart = time.time()

        for k, name in enumerate(files):
            try:
                # Load optical system
                if not TheSystem.LoadFile(os.path.join(folderPath, name), False):
                    raise RuntimeError('OpticStudio could not load this file.')

                # Compensator of THIS file (numbers differ from the nominal file)
                surfNo = zc.find_variable_thickness(TheSystem)
                compSurfUsed[k] = surfNo
                t0 = zc.get_compensator(TheSystem, surfNo)
                compThickness[k] = t0

                # 1) Compensated: the file as saved by the Monte Carlo analysis
                Ton, Son, labels, _, _ = zc.mtf_hesapla(TheSystem, maxFreq, freqGrid, freqScale, False, 0)

                # 2) Not compensated: same file, compensator back at its nominal value
                zc.set_compensator(TheSystem, surfNo, tNominal)
                Toff, Soff, _, _, _ = zc.mtf_hesapla(TheSystem, maxFreq, freqGrid, freqScale, False, 0)
                zc.set_compensator(TheSystem, surfNo, t0)

                # First successful file defines the number of fields
                if nFields == 0:
                    nFields = Ton.shape[1]
                    if nomT.shape[1] != nFields:
                        raise RuntimeError('Number of fields (%d) differs from nominal file (%d).'
                                           % (nFields, nomT.shape[1]))
                    MTF_T_on = np.full((nFiles, nFreq, nFields), np.nan)
                    MTF_S_on = MTF_T_on.copy()
                    MTF_T_off = MTF_T_on.copy()
                    MTF_S_off = MTF_T_on.copy()
                    fieldLabels = list(labels)
                elif Ton.shape[1] != nFields or Toff.shape[1] != nFields:
                    raise RuntimeError('Number of fields differs from first file (%d).' % nFields)

                MTF_T_on[k], MTF_S_on[k] = Ton, Son
                MTF_T_off[k], MTF_S_off[k] = Toff, Soff

                if np.isnan(np.concatenate([Ton.ravel(), Son.ravel(), Toff.ravel(), Soff.ravel()])).any():
                    raise RuntimeError('MTF data contains invalid values.')

                # Check output for the first file
                if not checkPrinted:
                    comment = str(TheSystem.LDE.GetSurfaceAt(surfNo).Comment)
                    print('\nCheck on %s: compensator = thickness of surface %d %s' % (name, surfNo, comment))
                    print('  compensated value %.6f, nominal value %.6f, travel %+.4f' % (t0, tNominal, t0 - tNominal))
                    print('  on-axis mean MTF: with compensation %.4f, without %.4f\n'
                          % (np.mean(np.concatenate([Ton[:, oa], Son[:, oa]])),
                             np.mean(np.concatenate([Toff[:, oa], Soff[:, oa]]))))
                    checkPrinted = True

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

    def clip(x):   # clip small interpolation overshoots
        return np.clip(x, 0, 1)

    Ton, Son = clip(MTF_T_on[valid]), clip(MTF_S_on[valid])
    Toff, Soff = clip(MTF_T_off[valid]), clip(MTF_S_off[valid])
    nomT, nomS = clip(nomT), clip(nomS)
    diffT, diffS = clip(diffT), clip(diffS)
    travel = compThickness[valid] - tNominal

    fieldLabels = [l if l else 'Field %d' % (f + 1) for f, l in enumerate(fieldLabels)]

    print('Valid files: %d / %d (computation time: %.1f s)' % (nValid, nFiles, time.time() - tStart))

    # ---- Statistics
    # Per file and frequency: worst MTF over all fields and both directions, and on-axis
    worstOn = np.minimum(Ton.min(axis=2), Son.min(axis=2))     # nValid x nFreq
    worstOff = np.minimum(Toff.min(axis=2), Soff.min(axis=2))
    axisOn = np.minimum(Ton[:, :, oa], Son[:, :, oa])
    axisOff = np.minimum(Toff[:, :, oa], Soff[:, :, oa])
    nomWorst = np.minimum(nomT.min(axis=1), nomS.min(axis=1))  # nFreq
    nomAxis = np.minimum(nomT[:, oa], nomS[:, oa])

    # Yield curves of every field (for the per-field plots)
    ry = yieldLevels.index(reportYield)
    yT_on = np.column_stack([zc.yield_value(Ton[:, :, f], reportYield) for f in range(nFields)])
    yS_on = np.column_stack([zc.yield_value(Son[:, :, f], reportYield) for f in range(nFields)])
    yT_off = np.column_stack([zc.yield_value(Toff[:, :, f], reportYield) for f in range(nFields)])
    yS_off = np.column_stack([zc.yield_value(Soff[:, :, f], reportYield) for f in range(nFields)])

    # Yield and mean curves of the worst field and the on-axis field
    def curve(d):
        return {'mean': d.mean(axis=0), 'yield': np.vstack([zc.yield_value(d, y) for y in yieldLevels])}

    cWorstOn, cWorstOff = curve(worstOn), curve(worstOff)
    cAxisOn, cAxisOff = curve(axisOn), curve(axisOff)

    # Summary at the key frequencies
    keyFreqs = [f * maxFreq for f in keyFreqFrac]
    keyIdx = [int(np.argmin(np.abs(freqGrid - kf))) for kf in keyFreqs]
    keyNames = ['%g x Nyquist' % f for f in keyFreqFrac]

    def recovery(yOn, yOff, nom):
        return 100 * (yOn - yOff) / max(nom - yOff, np.finfo(float).eps)

    nKey = len(keyIdx)
    sumWorst = np.zeros((nKey, 6))   # nominal, mean on, mean off, yield on, yield off, recovery
    sumAxis = np.zeros((nKey, 6))
    for q, i in enumerate(keyIdx):
        sumWorst[q] = [nomWorst[i], cWorstOn['mean'][i], cWorstOff['mean'][i],
                       cWorstOn['yield'][ry, i], cWorstOff['yield'][ry, i],
                       recovery(cWorstOn['yield'][ry, i], cWorstOff['yield'][ry, i], nomWorst[i])]
        sumAxis[q] = [nomAxis[i], cAxisOn['mean'][i], cAxisOff['mean'][i],
                      cAxisOn['yield'][ry, i], cAxisOff['yield'][ry, i],
                      recovery(cAxisOn['yield'][ry, i], cAxisOff['yield'][ry, i], nomAxis[i])]

    print('\n%d%% yield MTF, worst field (T/S):' % reportYield)
    print('%-16s %9s %9s %9s %11s' % ('Frequency', 'Nominal', 'With', 'Without', 'Recovery'))
    for q in range(nKey):
        print('%-16s %9.4f %9.4f %9.4f %10.1f%%' % (keyNames[q], sumWorst[q, 0], sumWorst[q, 3],
                                                   sumWorst[q, 4], sumWorst[q, 5]))
    print('Compensator travel: mean %+.4f, std %.4f, max |travel| %.4f (lens units)'
          % (travel.mean(), zc.std1(travel), np.abs(travel).max()))

    # ---- Output folder: "KOMPANZATÖR KATKI ANALİZİ"
    outFolder = zc.klasor_olustur(os.path.join(folderPath, 'KOMPANZATÖR KATKI ANALİZİ'))

    # ---- Plot pages (A4 portrait, two plots per page, every plot the same size)
    colOn = (0, 0.45, 0.74)
    colOff = (0.85, 0.33, 0.10)
    k1 = keyIdx[0]                   # frequency used in the per-file plots
    k1Name = keyNames[0]

    # Page: comparison of the yield curves (worst field top, on-axis bottom)
    cmpFig = zc.new_a4_page()
    zc.add_page_title(cmpFig, 'Kompanzatörlü ve kompanzatörsüz MTF (%d dosya)' % nValid)
    pairs = [(cWorstOn, cWorstOff, nomWorst, 'Worst field (T/S)'),
             (cAxisOn, cAxisOff, nomAxis, 'On-axis field (worse of T/S)')]
    for p in range(2):
        cOn, cOff, nom, ttl = pairs[p]
        ax = zc.a4_eksen(cmpFig, zc.PLOT_POS[p])
        ax.plot(freqGrid, diffT, 'k:', lw=1.2, label='Diff. limit')
        ax.plot(freqGrid, nom, 'k-', lw=1.5, label='Nominal')
        ax.plot(freqGrid, cOn['yield'][ry], '-', color=colOn, lw=2, label='With comp. %d%% yield' % reportYield)
        ax.plot(freqGrid, cOff['yield'][ry], '-', color=colOff, lw=2, label='Without comp. %d%% yield' % reportYield)
        ax.plot(freqGrid, cOn['mean'], '--', color=colOn, lw=1.2, label='With comp. mean')
        ax.plot(freqGrid, cOff['mean'], '--', color=colOff, lw=1.2, label='Without comp. mean')
        ax.set_xlim(0, maxFreq)
        ax.set_ylim(0, 1)
        ax.set_xlabel('Spatial frequency (cyc/mm)', fontsize=9)
        ax.set_ylabel('Modulus of the OTF', fontsize=9)
        ax.set_title(ttl, fontsize=10)
        ax.grid(True, alpha=0.3)
        zc.place_legend(ax, 3)

    # Page: per-file comparison at the first key frequency
    fileFig = zc.new_a4_page()
    zc.add_page_title(fileFig, 'Dosya bazında karşılaştırma (%s)' % k1Name)

    ax = zc.a4_eksen(fileFig, zc.PLOT_POS[0])
    lim = [0, max(worstOn[:, k1].max(), worstOff[:, k1].max(), nomWorst[k1]) * 1.05]
    ax.plot(lim, lim, 'k-', lw=1, label='No change (y = x)')
    ax.plot(worstOff[:, k1], worstOn[:, k1], '.', color=colOn, markersize=8, label='MC file')
    ax.plot(nomWorst[k1], nomWorst[k1], 'kp', markersize=12, markerfacecolor='y', label='Nominal')
    ax.set_xlim(lim)
    ax.set_ylim(lim)
    ax.set_xlabel('MTF without compensation (worst field)', fontsize=9)
    ax.set_ylabel('MTF with compensation (worst field)', fontsize=9)
    ax.set_title('Each point is one MC file (%s)' % k1Name, fontsize=10)
    ax.grid(True, alpha=0.3)
    zc.place_legend(ax, 3)

    ax = zc.a4_eksen(fileFig, zc.PLOT_POS[1])
    ax.plot(travel, worstOn[:, k1] - worstOff[:, k1], '.', color=colOn, markersize=8, label='MC file')
    ax.set_xlabel('Compensator travel (lens units)', fontsize=9)
    ax.set_ylabel('MTF gained by compensation', fontsize=9)
    ax.set_title('MTF gain vs compensator travel (%s, worst field)' % k1Name, fontsize=10)
    ax.grid(True, alpha=0.3)
    zc.place_legend(ax, 1)

    # Pages: report-yield MTF of all fields, with and without compensation
    stateFigs = [
        zc.mtf_sayfasi('%d%% yield MTF – kompanzatörlü (%d dosya)' % (reportYield, nValid), freqGrid, diffT, diffS,
                       yT_on, yS_on, fieldLabels, onAxisField, maxFreq),
        zc.mtf_sayfasi('%d%% yield MTF – kompanzatörsüz (%d dosya)' % (reportYield, nValid), freqGrid, diffT, diffS,
                       yT_off, yS_off, fieldLabels, onAxisField, maxFreq)]

    # ---- Export Excel
    outputFile = os.path.join(outFolder, 'Compensator_OnOff_Results.xlsx')
    ByFile = pd.DataFrame({'FileName': fileNames, 'CompSurface': compSurfUsed, 'CompThickness': compThickness,
                           'CompTravel': compThickness - tNominal, 'Status': status})
    for q in range(nKey):
        tag = 'N%03d' % round(100 * keyFreqFrac[q])
        colOnVals = np.full(nFiles, np.nan)
        colOnVals[valid] = worstOn[:, keyIdx[q]]
        colOffVals = np.full(nFiles, np.nan)
        colOffVals[valid] = worstOff[:, keyIdx[q]]
        ByFile['WorstMTF_with_' + tag] = colOnVals
        ByFile['WorstMTF_without_' + tag] = colOffVals
        ByFile['Gain_' + tag] = colOnVals - colOffVals

    Summary = pd.DataFrame({
        'Frequency': keyNames + keyNames,
        'Field': ['Worst field'] * nKey + ['On-axis'] * nKey,
        'Nominal': np.r_[sumWorst[:, 0], sumAxis[:, 0]],
        'Mean_with': np.r_[sumWorst[:, 1], sumAxis[:, 1]],
        'Mean_without': np.r_[sumWorst[:, 2], sumAxis[:, 2]],
        'Yield%d_with' % reportYield: np.r_[sumWorst[:, 3], sumAxis[:, 3]],
        'Yield%d_without' % reportYield: np.r_[sumWorst[:, 4], sumAxis[:, 4]],
        'Recovery_pct': np.r_[sumWorst[:, 5], sumAxis[:, 5]]})

    Curves = pd.DataFrame({'Frequency_cyc_mm': freqGrid, 'Nominal_worst': nomWorst,
                           'Nominal_axis': nomAxis, 'DiffLimit_T': diffT})
    for y, lvl in enumerate(yieldLevels):
        Curves['Worst_Yield%d_with' % lvl] = cWorstOn['yield'][y]
        Curves['Worst_Yield%d_without' % lvl] = cWorstOff['yield'][y]
        Curves['Axis_Yield%d_with' % lvl] = cAxisOn['yield'][y]
        Curves['Axis_Yield%d_without' % lvl] = cAxisOff['yield'][y]
    Curves['Worst_Mean_with'] = cWorstOn['mean']
    Curves['Worst_Mean_without'] = cWorstOff['mean']
    Curves['Axis_Mean_with'] = cAxisOn['mean']
    Curves['Axis_Mean_without'] = cAxisOff['mean']

    FieldInfo = pd.DataFrame({'Field': np.arange(1, nFields + 1), 'Description': fieldLabels})
    zc.excel_yaz(outputFile, [('By File', ByFile), ('Summary', Summary), ('Yield Curves', Curves),
                              ('Field Info', FieldInfo)])

    # Raw per-file MTF curves for further analysis
    savemat(os.path.join(outFolder, 'Compensator_OnOff_RawData.mat'), {
        'freqGrid': freqGrid.reshape(-1, 1), 'MTF_T_on': MTF_T_on, 'MTF_S_on': MTF_S_on,
        'MTF_T_off': MTF_T_off, 'MTF_S_off': MTF_S_off, 'nomT': nomT, 'nomS': nomS,
        'diffT': diffT.reshape(-1, 1), 'diffS': diffS.reshape(-1, 1),
        'fileNames': zc.hucre_dizisi(fileNames), 'status': zc.hucre_dizisi(status),
        'compSurfUsed': compSurfUsed.reshape(-1, 1), 'compThickness': compThickness.reshape(-1, 1),
        'tNominal': float(tNominal), 'fieldLabels': zc.hucre_dizisi(fieldLabels),
        'pixelPitch_um': float(pixelPitch_um), 'maxFreq': float(maxFreq), 'nominalName': nominalName,
        'nominalAfocal': nominalAfocal, 'paraxialEFL': float(paraxialEFL)})

    # ---- PDF report (A4): summary, explanation pages, plot pages
    if nominalAfocal:
        afocalText = ('Evet – MTF cyc/mrad olarak hesaplandı, 1000/|EFL| ile cyc/mm\'ye çevrildi (|EFL| = %.4f mm)'
                      % paraxialEFL)
    else:
        afocalText = 'Hayır'
    compSurfText = ', '.join('%d' % s for s in np.unique(compSurfUsed[valid]))

    # --- Page: summary
    summaryLines = [
        'Tarih:                %s' % zc.simdi(),
        'Klasör:               %s' % folderPath,
        'Nominal dosya:        %s' % nominalName,
        'MC dosyaları:         %s*  (geçerli: %d / %d)' % (filePrefix, nValid, nFiles),
        'Afokal mod:           %s' % afocalText,
        'Kompanzatör:          nominal dosyada yüzey %d, nominal kalınlık %.6f' % (nomSurf, tNominal),
        '                      MC dosyalarında yüzey %s (tek variable kalınlık)' % compSurfText,
        'Piksel aralığı:       %.2f µm   Nyquist: %.2f cyc/mm' % (pixelPitch_um, maxFreq),
        'Diffraction limit:    %s' % diffSource,
        '',
        '%d%% YIELD MTF – EN KÖTÜ FIELD (T/S)' % reportYield,
    ]
    header = '%-15s%10s%12s%12s%12s' % ('Frekans', 'Nominal', 'Komp. var', 'Komp. yok', 'Geri kaz.')
    summaryLines += [header, '-' * len(header)]
    for q in range(nKey):
        summaryLines.append('%-15s%10.4f%12.4f%12.4f%11.1f%%' % (keyNames[q], sumWorst[q, 0], sumWorst[q, 3],
                                                                sumWorst[q, 4], sumWorst[q, 5]))
    summaryLines += ['', '%d%% YIELD MTF – ON-AXIS FIELD (T/S\'nin kötüsü)' % reportYield, header, '-' * len(header)]
    for q in range(nKey):
        summaryLines.append('%-15s%10.4f%12.4f%12.4f%11.1f%%' % (keyNames[q], sumAxis[q, 0], sumAxis[q, 3],
                                                                sumAxis[q, 4], sumAxis[q, 5]))
    summaryLines += [
        '',
        'Geri kaz. = (komp. var - komp. yok) / (nominal - komp. yok): toleransların zararının',
        '            kompanzatörle geri kazanılan yüzdesi.',
        '',
        'KOMPANZATÖR HAREKETİ (MC değeri - nominal değer, lens birimi)',
        '  ortalama %+.4f   std %.4f   en büyük |hareket| %.4f' % (travel.mean(), zc.std1(travel), np.abs(travel).max()),
        '',
        'FIELDLER',
    ]
    summaryLines += ['  F%d: %s' % (f + 1, l) for f, l in enumerate(fieldLabels)]

    failed = [n for n, v in zip(fileNames, valid) if not v]
    if failed:
        summaryLines += ['', 'Hesaplanamayan dosyalar (%d):' % len(failed)]
        shown = failed[:8]
        summaryLines += ['  ' + n for n in shown]
        if len(failed) > len(shown):
            summaryLines.append('  ... ve %d dosya daha (Excel, By File sayfası)' % (len(failed) - len(shown)))

    summaryFig = zc.text_page('KOMPANZATÖRÜN KATKISI – MTF ANALİZ RAPORU', summaryLines, 'Courier New', 8.5)

    # --- Explanation pages
    explain1 = [
        'AMAÇ',
        'Bu analiz, kompanzatörün toleranslardan gelen hatanın ne kadarını düzelttiğini gösterir. Aynı Monte '
        'Carlo dosyalarında MTF iki durumda hesaplanır: kompanzatör ayarlıyken ve kompanzatör hiç '
        'oynatılmamış (nominal konumunda) iken. Monte Carlo yalnızca afokal grubun toleranslarıyla '
        'koşulduysa sonuç, afokal gruptan gelen hatanın objektifteki kompanzatörle ne kadar düzeltilebildiğini '
        'doğrudan gösterir. Bu karşılaştırma odak hatasıyla sınırlı değildir; toleransların ürettiği tüm '
        'aberasyonlar (odak, koma, astigmatizma, küresel) içindedir.',
        '',
        'ADIM 1 – NOMİNAL DOSYA',
        'Klasörde adı MC_ ile başlamayan dosya nominal tasarımdır (bu analizde: %s). Bu dosyadan '
        'afokal mod, on-axis field, nominal MTF ve kompanzatörün nominal kalınlığı (%.6f) okunur.'
        % (nominalName, tNominal),
        '',
        'ADIM 2 – İKİ DURUMDA MTF',
        'Her MC dosyası, Zemax Monte Carlo analizinin rastgele bozduğu ve kompanzatörünü optimize ettiği '
        'bir sistemdir. Her dosyada:',
        '•  Kompanzatörlü: dosyanın kendi haliyle MTF hesaplanır.',
        '•  Kompanzatörsüz: kompanzatör kalınlığı nominal değere geri alınır ve MTF yeniden hesaplanır. '
        'Bu, aynı bozulmuş sistemin kompanzatör hiç ayarlanmamış halidir. Optimizasyon yapılmaz.',
        'Kompanzatör her MC dosyasında kalınlığı variable olan tek yüzey olarak bulunur; toleranslama MC '
        'dosyalarına coordinate break eklediği için yüzey numaraları nominal dosyadan farklıdır. İki durum aynı '
        'dosyadan çıktığı için birebir eşleşir; ikinci bir Monte Carlo koşusuna gerek yoktur. Diskteki '
        'dosyalar değiştirilmez.',
        'MTF: polikromatik FFT MTF, tüm dalga boyları, tüm fieldler, T ve S ayrı, 0\'dan Nyquist\'e '
        '(%.2f cyc/mm) kadar.' % maxFreq,
        '',
        'ADIM 3 – İSTATİSTİK',
        '•  En kötü field: her dosyada, her frekansta tüm fieldlerin T ve S MTF\'inin en düşüğü. Sistemin en '
        'zayıf noktasını temsil eder.',
        '•  On-axis: on-axis fieldin T ve S MTF\'inin düşüğü.',
        '•  Yield %%%d MTF: dosyaların en az %%%d\'inin sağladığı MTF. Her frekansta ayrı hesaplanır; '
        'tek bir sistemin eğrisi değildir.' % (reportYield, reportYield),
        '•  Geri kazanım = (kompanzatörlü − kompanzatörsüz) / (nominal − kompanzatörsüz) × 100. Toleransların '
        'yaptığı zararın yüzde kaçının kompanzatörle geri kazanıldığını gösterir.',
    ]

    explain2 = [
        'SONUÇLAR NASIL YORUMLANIR?',
        '•  Kompanzatörsüz yield nominalden çok düşük, kompanzatörlü yield nominale yakın (geri kazanım '
        'yüksek): toleransların hatası ağırlıklı olarak odak türündendir ve kompanzatör bunu düzeltiyor.',
        '•  Her iki yield de düşük (geri kazanım düşük): hata ağırlıklı olarak kompanzatörün düzeltemediği '
        'aberasyonlardan (koma, astigmatizma, küresel) geliyor. Toleransları sıkılaştırmak ya da başka bir '
        'ayar (yanal ayar, clocking) düşünmek gerekir.',
        '•  Her iki yield de nominale yakın: toleranslar zaten zararsız; kompanzatöre bu toleranslar için '
        'ihtiyaç yok.',
        '•  Kompanzatörlü yield ile nominal arasındaki fark, kompanzasyondan sonra kalan kayıptır ve '
        'kompanzatörün düzeltemediği kısmı gösterir.',
        'Geri kazanım, kompanzatörsüz yield nominale çok yakınsa (zarar çok küçükse) anlamsızlaşır; o durumda '
        'yield değerlerinin kendisine bakılmalıdır.',
        '',
        'GRAFİKLER NASIL OKUNUR?',
        '•  Kompanzatörlü ve kompanzatörsüz MTF: Üstte en kötü field, altta on-axis. Siyah düz çizgi '
        'nominal, siyah noktalı çizgi diffraction limit. Mavi kompanzatörlü, turuncu kompanzatörsüz; kalın düz '
        'çizgi %%%d yield, kesikli çizgi ortalama. Mavi ile turuncu arasındaki fark kompanzatörün katkısıdır; '
        'mavi ile siyah arasındaki fark kalan kayıptır.' % reportYield,
        '•  Dosya bazında karşılaştırma (üst): Her nokta bir MC dosyası. Yatay eksen kompanzatörsüz, dikey eksen '
        'kompanzatörlü MTF. Siyah çizginin (y = x) üstündeki noktalar kompanzatörün iyileştirdiği dosyalardır; '
        'çizgiden ne kadar uzaksa kazanç o kadar büyüktür. Yıldız nominal sistemdir.',
        '•  Kazanç – kompanzatör hareketi (alt): Kompanzatör ne kadar çok hareket etmek zorunda kaldıysa kazanç '
        'o kadar büyükse, kompanzatörün düzelttiği şey odak türü hatadır (afokallik bozulması). Noktalar '
        'hareketten bağımsız dağılmışsa kazancın kaynağı başka bir etkidir.',
        '•  Son iki sayfa: %%%d yield MTF eğrileri, kompanzatörlü ve kompanzatörsüz. Üstte tüm fieldler, '
        'altta on-axis. Düz çizgi T, kesikli çizgi S, siyah diffraction limit.' % reportYield,
        '',
        'BU ANALİZİN GÖSTERMEDİKLERİ',
        '•  Sonuç, Monte Carlo\'ya konan toleranslara bağlıdır. Yalnızca afokal grubun toleranslarıyla koşulduysa '
        'sadece afokal grup hakkında konuşur; objektifin toleransları ve gruplar arası hizalama ayrıca ele alınmalıdır.',
        '•  Kompanzatör hareketinin mekanik stroğa sığıp sığmadığı burada değerlendirilmez; hareket değerleri '
        'özet sayfasında ve Excel\'de verilir.',
        '•  Sıcaklık değişimi ve kompanzatörün ayar hatası bu analizde yoktur.',
    ]

    explainFig1 = zc.text_page('1. ANALİZ YÖNTEMİ', explain1, 'Arial', 10)
    explainFig2 = zc.text_page('2. SONUÇLARIN YORUMU', explain2, 'Arial', 10)

    # --- Assemble pages: frame, header and page numbers; PNG of the plot pages; PDF
    plotFigs = [cmpFig, fileFig] + stateFigs
    plotNames = ['Compensator_OnOff_Yield', 'Compensator_OnOff_PerFile',
                 'MTF_Yield%d_with_comp' % reportYield, 'MTF_Yield%d_without_comp' % reportYield]
    allFigs = [summaryFig, explainFig1, explainFig2] + plotFigs
    zc.pdf_yaz(allFigs, os.path.join(outFolder, 'Compensator_OnOff_Report.pdf'),
               'Kompanzatörün Katkısı – MTF Analizi  |  %s' % nominalName,
               pngler=[(f, os.path.join(outFolder, n + '.png')) for f, n in zip(plotFigs, plotNames)])

    print('\nResults saved to:\n%s' % outFolder)


def findNominalCompensator(TheSystem):
    """NOMINAL dosyanin kompanzatoru: tek degisken kalinlik; tam bir tane yoksa
    Tolerance Data Editor'deki COMP operandi."""
    found = zc.degisken_kalinlik_bul(TheSystem.LDE)
    if len(found) == 1:
        return found[0], 'only variable thickness'

    comp = []
    try:
        tde = TheSystem.TDE
        for i in range(1, tde.NumberOfOperands + 1):
            op = tde.GetOperandAt(i)
            if zc.ad(op.Type).upper() == 'COMP' and float(op.Param2) == 0:
                comp.append(int(op.Param1))
    except Exception:
        pass
    if len(comp) == 1:
        return comp[0], 'COMP operand'

    raise RuntimeError('Compensator of the nominal file could not be identified: %d variable thicknesses, '
                       '%d thickness COMP operands. Make the compensator the only variable thickness.'
                       % (len(found), len(comp)))


if __name__ == '__main__':
    main()
