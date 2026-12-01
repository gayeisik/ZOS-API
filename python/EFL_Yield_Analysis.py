"""YIELD'E GÖRE EFL ANALİZİ (ZOS-API, Python)

NE YAPAR
  EFL dağılımını tüm Monte Carlo dosyalarından değil, MTF'e göre belirlenen
  yield kümesinden çıkarır. Örneğin %90 yield için: MTF'i en iyi olan %90
  dosya seçilir (MTF'i en kötü %10 dışarıda bırakılır) ve EFL dağılımı ile
  istatistikleri yalnızca bu dosyalardan hesaplanır. Karşılaştırma için tüm
  dosyaların dağılımı da verilir.

NASIL ÇALIŞIR
  1. Klasör seçilir; adı filePrefix ("MC_T") ile başlayan .zmx dosyaları bulunur.
  2. Her dosya için iki değer gerekir: EFL ve bir MTF ölçütü.
     useSavedResults = True ise ve klasörde önceki analizlerin sonuçları
     varsa onlar kullanılır (OpticStudio açılmaz, saniyeler sürer):
       - MTF : "MTF ANALİZİ/MTF_RawData.mat"   (MTF_Yield_Analysis çıktısı)
       - EFL : "EFL ANALİZİ/EFL_Results.xlsx"  (EFL_Batch_Analysis çıktısı)
     Eksik olan değer OpticStudio ile hesaplanır: EFL için EFFL operandı, MTF
     için polikromatik FFT MTF (tüm dalga boyları, tüm fieldler, T ve S).
     Nominal dosya (adı "MC_" ile başlamayan .zmx) afokal moddaysa MTF
     frekansı  ν[cyc/mm] = ν[cyc/mrad] × 1000 / |EFL|  ile çevrilir.
  3. Dosyalar MTF ölçütüne göre sıralanır ve en iyi %yieldPct seçilir.

HESAPLAR
  Nyquist frekansı = 1000 / (2 × piksel aralığı[µm])  [cyc/mm]
  MTF ölçütü (dosya başına tek sayı) = mtfFreqFrac × Nyquist frekansında,
    seçilen fieldlerin (mtfFields; boş = tüm fieldler) tanjansiyel ve sajital
    MTF değerlerinin EN DÜŞÜĞÜ. Yani dosyanın en kötü field ve yöndeki MTF'i.
  Yield eşiği = dosyaların en az %yieldPct'inin sağladığı (eşit veya üstünde
    kaldığı) MTF ölçütü değeri. Ölçütü bu eşiğe eşit veya üstünde olan
    dosyalar yield kümesidir.
  EFL istatistikleri (sayı, ortalama, medyan, standart sapma, min, max) hem
    tüm geçerli dosyalar hem de yield kümesi için hesaplanır.

AYARLAR (User settings)
  filePrefix, pixelPitch_um, yieldPct, mtfFreqFrac, mtfFields, useSavedResults

ÇIKTILAR (seçilen klasörde "EFL ANALİZİ - %90 YIELD" klasörüne)
  EFL_Yield_Histogram.png : tüm dosyaların ve yield kümesinin EFL histogramı
  EFL_Yield_Results.xlsx  : "EFL by File" (dosya adı, EFL, MTF ölçütü, sıra,
                            yield kümesinde mi), "Statistics", "Settings"
  Konsol                  : eşik değeri ve iki kümenin EFL istatistikleri

NOT
  MTF_RawData.mat Python sürümüyle (MTF_Yield_Analysis.py) üretildiyse doğrudan
  okunur. MATLAB sürümünün kaydettiği dosyadaki metin dizileri (string) scipy
  ile okunamaz; bu durumda MTF OpticStudio ile yeniden hesaplanır.

MATLAB sürümü: ../EFL_Yield_Analysis.m
"""

import os
import time

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

import zos_common as zc

# ===================== User settings =====================
filePrefix = 'MC_T'      # only files starting with this are used
pixelPitch_um = 15       # detector pixel pitch (um)
yieldPct = 90            # yield level (%): best yieldPct % of the files by MTF are kept
mtfFreqFrac = 0.5        # MTF criterion frequency as a fraction of Nyquist (0.5 = Nyquist/2)
mtfFields = []           # fields used for the criterion; [] = all fields, e.g. [1] = field 1 only
useSavedResults = True   # True: use MTF_RawData.mat / EFL_Results.xlsx if they exist in the folder
# FFT MTF sample size: S_64x64 (computeFileMtf)


def main():
    zc.stil_ayarla()

    # ---- Select folder
    folderPath = zc.uigetdir('Select Zemax folder')
    if folderPath is None:
        return

    files = zc.mc_dosyalari(folderPath, filePrefix)
    if not files:
        zc.hata_cik('No ZMX files starting with "%s" found.' % filePrefix)
    nFiles = len(files)
    fileNames = list(files)
    lowerNames = [f.lower() for f in fileNames]

    EFL_mm = np.full(nFiles, np.nan)
    mtfMetric = np.full(nFiles, np.nan)   # worst-field MTF at the criterion frequency
    mtfFreq = np.nan                      # criterion frequency (cyc/mm)
    mtfSource = ''
    eflSource = ''

    # ---- Saved results of earlier analyses (no OpticStudio needed)
    mtfMatFile = os.path.join(folderPath, 'MTF ANALİZİ', 'MTF_RawData.mat')
    eflXlsFile = os.path.join(folderPath, 'EFL ANALİZİ', 'EFL_Results.xlsx')

    if useSavedResults and os.path.isfile(mtfMatFile):
        try:
            from scipy.io import loadmat
            saved = loadmat(mtfMatFile)
            savedNames = zc.mat_metin_listesi(saved['fileNames'])
            savedStatus = zc.mat_metin_listesi(saved['status'])
            freqGrid = np.asarray(saved['freqGrid'], float).ravel()
            savedNyquist = float(np.ravel(saved['maxFreq'])[0]) if 'maxFreq' in saved else float(freqGrid.max())
            mtfFreq = mtfFreqFrac * savedNyquist

            MT = np.asarray(saved['MTF_T'], float)
            MS = np.asarray(saved['MTF_S'], float)
            if MT.ndim == 2:              # single field: MATLAB drops the last dimension
                MT, MS = MT[:, :, None], MS[:, :, None]
            # MTF at the criterion frequency: nSavedFiles x nFields
            savedT = np.array([[zc.interp1(freqGrid, MT[i, :, f], mtfFreq) for f in range(MT.shape[2])]
                               for i in range(MT.shape[0])])
            savedS = np.array([[zc.interp1(freqGrid, MS[i, :, f], mtfFreq) for f in range(MS.shape[2])]
                               for i in range(MS.shape[0])])
            savedMetric = fileMetric(savedT, savedS, mtfFields)
            savedMetric[np.array(savedStatus) != 'OK'] = np.nan

            loc = {n.lower(): i for i, n in enumerate(savedNames)}
            for k, n in enumerate(lowerNames):
                if n in loc:
                    mtfMetric[k] = savedMetric[loc[n]]
            mtfSource = 'MTF_RawData.mat'
            print('MTF: %d / %d files read from %s' % (np.isfinite(mtfMetric).sum(), nFiles, mtfMatFile))

            if 'pixelPitch_um' in saved:
                savedPitch = float(np.ravel(saved['pixelPitch_um'])[0])
                if savedPitch != pixelPitch_um:
                    zc.uyari('Saved MTF data was computed for a pixel pitch of %g um (Nyquist %.2f cyc/mm), '
                             'not %g um. The saved Nyquist frequency is used.'
                             % (savedPitch, savedNyquist, pixelPitch_um))
        except Exception as e:
            zc.uyari('MTF_RawData.mat could not be read (%s); the MTF is computed with OpticStudio.' % e)
            mtfMetric[:] = np.nan
            mtfFreq = np.nan

    if useSavedResults and os.path.isfile(eflXlsFile):
        EFLTable = zc.excel_oku(eflXlsFile, 'EFL by File')
        eflVals = pd.to_numeric(EFLTable['EFL_mm'], errors='coerce').to_numpy(float)
        okRows = (EFLTable['Status'].astype(str).to_numpy() == 'OK') & np.isfinite(eflVals)
        loc = {str(n).lower(): i for i, n in enumerate(EFLTable['FileName'])}
        for k, n in enumerate(lowerNames):
            if n in loc and okRows[loc[n]]:
                EFL_mm[k] = eflVals[loc[n]]
        eflSource = 'EFL_Results.xlsx'
        print('EFL: %d / %d files read from %s' % (np.isfinite(EFL_mm).sum(), nFiles, eflXlsFile))

    needMtf = bool(np.any(~np.isfinite(mtfMetric)))
    needEfl = bool(np.any(~np.isfinite(EFL_mm)))

    # ---- Compute what is missing with OpticStudio
    if needMtf or needEfl:
        # If the MTF has to be computed, it is computed for ALL files so that every
        # file uses the same frequency and settings.
        if needMtf:
            mtfMetric[:] = np.nan
            mtfFreq = mtfFreqFrac * 1000 / (2 * pixelPitch_um)   # fraction of Nyquist (cyc/mm)
            mtfSource = 'OpticStudio FFT MTF'
        if needEfl:
            eflSource = 'OpticStudio EFFL'

        # Nominal file (name does not start with "MC_"): afocal check for the MTF frequency
        freqScale = 1.0   # Zemax frequency -> cyc/mm (1000/|EFL| for afocal files)
        nominalName = ''
        if needMtf:
            nominalName = zc.nominal_sec(folderPath)
            if nominalName is None:
                return

        TheApplication = zc.baglan()

        ne = ' and '.join((['EFL'] if needEfl else []) + (['MTF'] if needMtf else []))
        print('Computing %s for %d files...' % (ne, nFiles))
        wb = zc.WaitBar('Computing...', 'EFL Yield Analysis')

        try:
            TheSystem = TheApplication.PrimarySystem

            if needMtf:
                if not TheSystem.LoadFile(os.path.join(folderPath, nominalName), False):
                    raise RuntimeError('OpticStudio could not load the nominal file: %s' % nominalName)

                if bool(TheSystem.SystemData.Aperture.AFocalImageSpace):
                    # EFL is read in the file's own (afocal) mode
                    nominalEFL = zc.effl(TheSystem)
                    if not np.isfinite(nominalEFL) or nominalEFL == 0:
                        raise RuntimeError('Could not compute the EFL of the nominal file: %s' % nominalName)
                    freqScale = 1000 / abs(nominalEFL)   # afocal MTF is in cyc/mrad
                    print('Nominal file %s is in afocal mode, |EFL| = %.4f mm' % (nominalName, abs(nominalEFL)))
                else:
                    print('Nominal file %s is not in afocal mode.' % nominalName)

            tStart = time.time()

            for k, name in enumerate(files):
                try:
                    if not TheSystem.LoadFile(os.path.join(folderPath, name), False):
                        raise RuntimeError('OpticStudio could not load this file.')
                    if needEfl and not np.isfinite(EFL_mm[k]):
                        EFL_mm[k] = zc.effl(TheSystem)
                    if needMtf:
                        T, S = computeFileMtf(TheSystem, mtfFreq, freqScale)
                        mtfMetric[k] = fileMetric(T[None, :], S[None, :], mtfFields)[0]
                except Exception as ME:
                    print('ERROR: %s - %s' % (name, ME))
                wb.guncelle((k + 1) / nFiles, 'Computing... %d / %d' % (k + 1, nFiles))

            print('Computation time: %.1f s' % (time.time() - tStart))
        finally:
            wb.kapat()
            zc.kapat(TheApplication)

    # ---- Valid files and yield set
    valid = np.isfinite(EFL_mm) & np.isfinite(mtfMetric)
    nValid = int(valid.sum())
    if nValid == 0:
        zc.hata_cik('No file has both a valid EFL and a valid MTF.')

    # Yield threshold: the MTF value that at least yieldPct % of the valid files meet or exceed
    sortedMetric = -np.sort(-mtfMetric[valid])
    threshold = sortedMetric[max(1, int(np.ceil(yieldPct / 100 * nValid))) - 1]

    inYield = valid & (mtfMetric >= threshold)
    nYield = int(inYield.sum())

    # Rank by MTF (1 = best) among the valid files
    mtfRank = np.full(nFiles, np.nan)
    validIdx = np.flatnonzero(valid)
    order = np.argsort(-mtfMetric[valid], kind='stable')
    mtfRank[validIdx[order]] = np.arange(1, nValid + 1)

    # ---- Statistical summary
    statNames = ['Count', 'Mean', 'Median', 'Std', 'Min', 'Max']

    def calcStats(x):
        return [x.size, np.mean(x), np.median(x), zc.std1(x), np.min(x), np.max(x)]

    allStats = calcStats(EFL_mm[valid])
    yieldStats = calcStats(EFL_mm[inYield])

    fieldText = 'all fields' if not mtfFields else 'field(s) ' + ', '.join(str(f) for f in mtfFields)

    print('\nMTF criterion: worst MTF (T/S) of %s at %.2f cyc/mm (%g x Nyquist)' % (fieldText, mtfFreq, mtfFreqFrac))
    print('Yield %g %%: MTF criterion >= %.4f  ->  %d of %d valid files' % (yieldPct, threshold, nYield, nValid))

    print('\n%-8s %16s %16s' % ('EFL', 'All files', '%g%% yield' % yieldPct))
    print('%-8s %16d %16d' % (statNames[0], allStats[0], yieldStats[0]))
    for i in range(1, len(statNames)):
        print('%-8s %13.4f mm %13.4f mm' % (statNames[i], allStats[i], yieldStats[i]))

    # ---- Output folder: "EFL ANALİZİ - %90 YIELD"
    outFolder = zc.klasor_olustur(os.path.join(folderPath, 'EFL ANALİZİ - %%%g YIELD' % yieldPct))

    # ---- Histogram: EFL distribution of all files and of the yield set (same bins)
    fig, ax = plt.subplots(num='EFL Distribution - Yield', figsize=(9, 5.2))
    binEdges = np.histogram_bin_edges(EFL_mm[valid], bins='auto')
    zc.histogram(ax, EFL_mm[valid], binEdges, color=(0.75, 0.75, 0.75), label='All files (%d)' % nValid)
    zc.histogram(ax, EFL_mm[inYield], binEdges, color=(0, 0.45, 0.74), alpha=0.85,
                 label='%g%% yield (%d)' % (yieldPct, nYield))
    ax.set_xlabel('Effective Focal Length (mm)')
    ax.set_ylabel('Number of optical systems')
    ax.set_title('EFL distribution - %g%% yield by MTF at %g x Nyquist (%s)' % (yieldPct, mtfFreqFrac, fieldText))
    ax.legend(loc='best')
    ax.grid(True, alpha=0.3)

    imageFile = os.path.join(outFolder, 'EFL_Yield_Histogram.png')
    zc.resim_kaydet(fig, imageFile)

    # ---- Export Excel
    outputFile = os.path.join(outFolder, 'EFL_Yield_Results.xlsx')
    Results = pd.DataFrame({'FileName': fileNames, 'EFL_mm': EFL_mm, 'MTF_criterion': mtfMetric,
                            'MTF_rank': mtfRank, 'InYieldSet': inYield})
    Stats = pd.DataFrame({'Statistic': statNames, 'EFL_mm_AllFiles': allStats, 'EFL_mm_YieldSet': yieldStats})
    Settings = pd.DataFrame({
        'Parameter': ['Yield level (%)', 'MTF criterion frequency (cyc/mm)', 'Fraction of Nyquist',
                      'MTF criterion threshold', 'Valid files', 'Files in yield set'],
        'Value': [yieldPct, mtfFreq, mtfFreqFrac, threshold, nValid, nYield]})
    Sources = pd.DataFrame({'Parameter': ['MTF criterion fields', 'MTF source', 'EFL source'],
                            'Value': [fieldText, mtfSource, eflSource]})
    zc.excel_yaz(outputFile, [('EFL by File', Results), ('Statistics', Stats),
                              ('Settings', Settings), ('Sources', Sources)])

    print('\nHistogram saved to:\n%s' % imageFile)
    print('Results saved to:\n%s' % outputFile)
    plt.show()


def fileMetric(T, S, fieldList):
    """Her dosyanin en kotu MTF'i: secilen fieldlerin T ve S MTF'inin en dusugu.
    T, S: nDosya x nField. fieldList = [] tum fieldleri kullanir (numaralar 1'den)."""
    T = np.asarray(T, float)
    S = np.asarray(S, float)
    if fieldList:
        if any(f < 1 or f > T.shape[1] for f in fieldList):
            raise RuntimeError('mtfFields contains a field number outside 1..%d.' % T.shape[1])
        idx = [f - 1 for f in fieldList]
        T, S = T[:, idx], S[:, idx]
    return np.min(np.hstack([T, S]), axis=1)


def computeFileMtf(TheSystem, mtfFreq, freqScale):
    """Mevcut sistemin tek frekanstaki (cyc/mm) polikromatik FFT MTF'i, tum fieldler.
    T, S: (nField,) tanjansiyel, sajital."""
    mtf = TheSystem.Analyses.New_FftMtf()
    try:
        settings = zc.fft_mtf_ayar(mtf)
        settings.MaximumFrequency = 1.5 * mtfFreq / freqScale   # cyc/mrad if afocal
        settings.SampleSize = zc.ZOSAPI.Analysis.SampleSizes.S_64x64
        settings.Wavelength.UseAllWavelengths()
        settings.Field.UseAllFields()
        try:
            settings.ShowDiffractionLimit = False
        except Exception:
            pass

        mtf.ApplyAndWaitForCompletion()
        results = mtf.GetResults()
        seriler = [results.GetDataSeries(i) for i in range(results.NumberOfDataSeries)]
        # Skip a diffraction limit series, if OpticStudio returns one
        seriler = [ds for ds in seriler if 'diff' not in str(ds.Description).lower()]

        T = np.full(len(seriler), np.nan)
        S = T.copy()
        for f, ds in enumerate(seriler):
            x, y = zc.seri_xy(ds)
            x = x * freqScale   # cyc/mm
            T[f] = zc.interp1(x, y[:, 0], mtfFreq)
            S[f] = zc.interp1(x, y[:, 1], mtfFreq) if y.shape[1] > 1 else T[f]
        return T, S
    finally:
        mtf.Close()


if __name__ == '__main__':
    main()
