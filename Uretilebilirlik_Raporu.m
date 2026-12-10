%% ÜRETİLEBİLİRLİK RAPORU - LENS ÇİZİMLERİ, SAG TABLOSU, CURVATURE (ZOS-API, MATLAB)
% NE YAPAR
%   Seçilen Zemax dosyasındaki her lens için üretim birimine gönderilecek
%   A4 PDF raporu hazırlar:
%     - ISO çizimi (her lens): kesit, clear ve mekanik çaplar, merkez ve kenar
%       kalınlık, yüzey sag'ları; altında yüzey verileri tablosu (R, konik,
%       asferik katsayılar, malzeme)
%     - Sag tablosu (yalnızca asferik / Binary 2 yüzeyler): Zemax "Sag Table"
%       analizinin metin çıktısı (Minimum Volume Removal, BFS değerleri ve
%       Y - Sag - BFS Sag tablosu)
%     - Curvature cross section (yalnızca asferik / Binary 2 yüzeyler):
%       tangential ve sagittal curvature grafikleri
%   DOE (Binary 2 faz) zone tablosu rapora konmaz; DoeSag_v2.zpl çıktısı
%   ayrıca eklenir.
%
% NASIL ÇALIŞIR
%   1. Bir .zmx / .zos dosyası seçilir ve OpticStudio'da açılır (dosya
%      değiştirilmez, kaydedilmez).
%   2. Lensler LDE'den bulunur: malzemesi olan (MIRROR olmayan) her yüzey i
%      bir lensin ön yüzeyi, i+1 arka yüzeyidir (Zemax'ta ISO çiziminde ilk
%      yüzeyi seçip "singlet" demekle aynı). Lens numaraları dosyadaki
%      sıradır.
%   3. Asferik yüzeyler: yüzey tipi Even/Odd/Extended Asphere, Binary 2 vb.
%      ya da konik sabiti sıfırdan farklı Standard yüzey.
%   SEÇİM: selectionDialog = true ise iki pencere açılır: önce rapora
%      girecek lensler (hepsi seçili gelir), sonra seçilen lenslerin
%      yüzeylerinden sag tablosu / curvature istenenler (asferik / Binary 2
%      olanlar seçili gelir; küresel bir yüzey de eklenebilir). Pencere
%      yerine lensFirstSurfaces (lenslerin ön yüzeyleri) ve asphereSurfaces
%      ile liste elle de verilebilir.
%   4. ISO çizimi: ZOS-API analiz pencerelerinin grafiğini resim olarak
%      vermez (OpticStudio arka planda, penceresiz çalışır), bu yüzden çizim
%      ekran görüntüsü değildir; MATLAB'da aynı ölçülerle yeniden çizilir.
%      Yüzey profili SAGY operandıyla (Zemax'ın kendi sag hesabı) okunur.
%      Yüzey clear semi-diameter'a kadar çizilir, oradan mekanik
%      semi-diameter'a kadar düz flanş kabul edilir.
%        Kenar kalınlık = CT + sag_arka(SD_arka) − sag_ön(SD_ön)
%   5. Sag tablosu: Zemax Sag Table analizi, ilgili yüzey, varsayılan yöntem
%      (Minimum Volume Removal). Adım = clear semi-diameter / nSagSteps,
%      sagStepResolution'a yukarı yuvarlanır (tabloda ~10 Y değeri olur).
%      Tablodaki Sag sütunu SAGY ile karşılaştırılır; tutmazsa sayfada uyarı
%      yazılır (yanlış yüzey / ayar uygulanmamış olabilir).
%   6. Curvature cross section: Zemax analizi, ilgili yüzey, varsayılan ayar
%      (Remove: None). Aynı eğriler SAGY profilinden de hesaplanır:
%        tangential k_t = z'' / (1 + z'^2)^(3/2)
%        sagittal   k_s = z' / (r · (1 + z'^2)^(1/2))
%      Grafikte Zemax'ın verisi kullanılır; iki hesap arasındaki fark sayfada
%      yazılır. Zemax verisi alınamazsa MATLAB hesabı çizilir ve belirtilir.
%
% AYARLAR (User settings)
%   selectionDialog, lensFirstSurfaces, asphereSurfaces, nSagSteps, sagStepResolution,
%   nProfilePoints, useDecimalComma, reportTitle
%
% ÇIKTILAR (dosyanın klasöründe "URETILEBILIRLIK RAPORU" klasörüne)
%   <dosya>_Uretilebilirlik.pdf : A4; özet sayfası, her lens için ISO çizimi
%                                 ve asferik yüzeylerin sag tablosu ve
%                                 curvature grafikleri
%   <dosya>_SagTable_S<n>.txt   : Zemax Sag Table metin çıktıları (ham)

clc;
clear;
clear sagAt;   % SAGY column is found again in every run
close all;

%% User settings
selectionDialog   = true;   % true: lensler ve yüzeyler çalışırken pencereden seçilir
                            %       (aşağıdaki iki liste verilmişse pencere açılmaz)
lensFirstSurfaces = [];     % [] = otomatik; ya da lenslerin ön yüzey numaraları, örn. [3 5 9]
asphereSurfaces   = [];     % [] = otomatik; ya da sag/curvature istenen yüzeyler, örn. [4 13]
nSagSteps         = 10;     % sag tablosunda 0'dan clear semi-diameter'a kadar adım sayısı
sagStepResolution = 0.1;    % adım bu değerin katına yukarı yuvarlanır (mm); 0 = yuvarlama yok
nProfilePoints    = 200;    % çizim ve curvature hesabında 0..SD arası nokta sayısı
useDecimalComma   = true;   % rapordaki sayılarda ondalık ayırıcı virgül
reportTitle       = '';     % '' = dosya adı; ör. 'F5.5 TERMAL KAMERA'

setappdata(groot, 'uretDecimalComma', useDecimalComma);

%% Select file
[fileName, filePath] = uigetfile({'*.zmx;*.zos;*.ZMX;*.ZOS', 'Zemax dosyası (*.zmx, *.zos)'}, ...
    'Zemax dosyasını seçin');
if isequal(fileName, 0)
    return;
end
zemaxFile = fullfile(filePath, fileName);
[~, baseName] = fileparts(fileName);
if isempty(reportTitle)
    reportTitle = baseName;
end

outFolder = fullfile(filePath, 'URETILEBILIRLIK RAPORU');
if ~isfolder(outFolder)
    mkdir(outFolder);
end

%% Initialize ZOS-API connection
TheApplication = InitConnection();
if isempty(TheApplication)
    error('Could not connect to OpticStudio.');
end

%% Read lens data and run the analyses
try
    TheSystem = TheApplication.PrimarySystem;
    if ~TheSystem.LoadFile(zemaxFile, false)
        error('OpticStudio could not load the file: %s', fileName);
    end

    lensUnits = 'mm';
    try
        lensUnits = char(TheSystem.SystemData.Units.LensUnits.ToString());
        if ~contains(lower(lensUnits), 'millimeter') && ~strcmpi(lensUnits, 'mm')
            warning('Lens units are %s, not millimeters; the report labels say mm.', lensUnits);
        end
    catch
    end

    surfs = readSurfaces(TheSystem);
    nSurf = numel(surfs);

    % Lenses: front surface i (has a material), back surface i+1
    allFronts = [];
    for i = 1:nSurf - 2
        s = surfs(i + 1);   % surfs(1) is the object surface (surface 0)
        if s.isGlass && s.thickness > 0 && ~s.isCoordBreak
            allFronts(end + 1) = s.no; %#ok<AGROW>
        end
    end
    if isempty(allFronts) && isempty(lensFirstSurfaces)
        error('No lens found in the file (no surface with a material).');
    end

    manualLenses = ~isempty(lensFirstSurfaces);
    if manualLenses
        lensFirstSurfaces = lensFirstSurfaces(:)';
    elseif selectionDialog
        labels = cell(1, numel(allFronts));
        for i = 1:numel(allFronts)
            f = allFronts(i);
            asTxt = '';
            for n = [f f + 1]
                if surfs(n + 1).isAsphere
                    asTxt = [asTxt sprintf('   [asferik S%d]', n)]; %#ok<AGROW>
                end
            end
            labels{i} = sprintf('Lens %d:  S%d / S%d   %-10s  R %s / %s%s', i, f, f + 1, ...
                surfs(f + 1).material, fmtR(surfs(f + 1).radius), fmtR(surfs(f + 2).radius), asTxt);
        end
        [sel, ok] = listdlg('ListString', labels, 'SelectionMode', 'multiple', ...
            'InitialValue', 1:numel(labels), 'ListSize', [520 300], 'Name', 'Lens seçimi', ...
            'PromptString', 'Rapora girecek lensleri seçin (Ctrl / Shift ile çoklu seçim):');
        if ~ok
            error('Selection cancelled.');
        end
        lensFirstSurfaces = allFronts(sel);
    else
        lensFirstSurfaces = allFronts;
    end
    if isempty(lensFirstSurfaces)
        error('No lens selected.');
    end

    % Surfaces for the sag table and curvature
    lensSurfNos = unique([lensFirstSurfaces(:); lensFirstSurfaces(:) + 1])';
    isAs = [surfs(lensSurfNos + 1).isAsphere];
    if ~isempty(asphereSurfaces)
        asphereSurfaces = asphereSurfaces(:)';
    elseif selectionDialog && ~manualLenses
        labels = cell(1, numel(lensSurfNos));
        for i = 1:numel(lensSurfNos)
            n = lensSurfNos(i);
            asTxt = '';
            if isAs(i)
                asTxt = '   (asferik / Binary 2)';
            end
            labels{i} = sprintf('S%d   %-16s  R %s%s', n, surfs(n + 1).typeName, fmtR(surfs(n + 1).radius), asTxt);
        end
        init = find(isAs);
        if isempty(init)
            init = [];
        end
        [sel, ok] = listdlg('ListString', labels, 'SelectionMode', 'multiple', ...
            'InitialValue', init, 'ListSize', [520 300], 'Name', 'Yüzey seçimi', ...
            'PromptString', 'Sag tablosu ve curvature istenen yüzeyleri seçin:');
        if ~ok
            error('Selection cancelled.');
        end
        asphereSurfaces = lensSurfNos(sel);
    else
        asphereSurfaces = lensSurfNos(isAs);
    end
    asphereSurfaces = asphereSurfaces(:)';

    fprintf('File: %s\n', fileName);
    fprintf('Lenses (front surfaces): %s\n', mat2str(lensFirstSurfaces));
    fprintf('Aspheric / Binary 2 surfaces: %s\n', mat2str(asphereSurfaces));

    % Surface profiles (SAGY) of every lens surface
    profiles = struct();
    for sn = lensSurfNos
        sd = surfs(sn + 1).semiDia;
        r = linspace(0, sd, nProfilePoints + 1)';
        h = r(2) - r(1);
        z = sagAt(TheSystem, sn, [r; sd + h]);   % one extra point for the derivative at the edge
        profiles.(sprintf('S%d', sn)) = struct('r', r, 'z', z(1:end - 1), 'zExt', z, 'h', h);
    end

    % Lens data
    nLens = numel(lensFirstSurfaces);
    lenses = struct([]);
    for k = 1:nLens
        f = lensFirstSurfaces(k);
        b = f + 1;
        if b > nSurf - 1
            error('Lens front surface %d has no back surface.', f);
        end
        sF = surfs(f + 1);
        sB = surfs(b + 1);
        pF = profiles.(sprintf('S%d', f));
        pB = profiles.(sprintf('S%d', b));

        L = struct();
        L.no = k;
        if any(allFronts == f)
            L.no = find(allFronts == f, 1);   % lens number in file order
        end
        L.front = sF;
        L.back = sB;
        L.material = sF.material;
        L.ct = sF.thickness;
        L.mechSemiDia = max([sF.mechSemiDia, sB.mechSemiDia, sF.semiDia, sB.semiDia]);
        L.sagFront = pF.z(end);                % sag at the clear semi-diameter
        L.sagBack = pB.z(end);
        L.et = L.ct + L.sagBack - L.sagFront;  % edge thickness at the flats
        L.profFront = pF;
        L.profBack = pB;
        L.asph = intersect([f b], asphereSurfaces);
        lenses = [lenses, L]; %#ok<AGROW>
    end

    % Sag table and curvature of every aspheric surface
    asphData = struct([]);
    for sn = asphereSurfaces
        sd = surfs(sn + 1).semiDia;
        step = sd / nSagSteps;
        if sagStepResolution > 0
            step = ceil(step / sagStepResolution - 1e-9) * sagStepResolution;
        end
        A = struct();
        A.surf = sn;
        A.step = step;
        fprintf('Surface %d: sag table (step %.4g mm) and curvature...\n', sn, step);

        txtFile = fullfile(outFolder, sprintf('%s_SagTable_S%d.txt', baseName, sn));
        [A.sagLines, A.sagNote] = runSagTable(TheSystem, sn, step, txtFile);

        A.calc = curvatureFromProfile(profiles.(sprintf('S%d', sn)));
        [A.apiCurves, A.curvNote] = runCurvature(TheSystem, sn);
        asphData = [asphData, A]; %#ok<AGROW>
    end

catch ME
    CleanupConnection(TheApplication);
    rethrow(ME);
end
CleanupConnection(TheApplication);

%% Build the report pages
figs = gobjects(0);
figs(end + 1) = summaryPage(reportTitle, fileName, lenses, asphereSurfaces, lensUnits);

for k = 1:nLens
    L = lenses(k);
    if isempty(L.asph)
        figs(end + 1) = lensPage(reportTitle, L, []); %#ok<SAGROW>
    else
        A = asphData([asphData.surf] == L.asph(1));
        figs(end + 1) = lensPage(reportTitle, L, A); %#ok<SAGROW>
        for j = 2:numel(L.asph)
            A = asphData([asphData.surf] == L.asph(j));
            figs(end + 1) = asphPage(reportTitle, L, A); %#ok<SAGROW>
        end
    end
end

nPages = numel(figs);
for p = 1:nPages
    addPageFrame(figs(p), [reportTitle '  -  Üretilebilirlik Raporu'], p, nPages);
end

%% Export the PDF
pdfFile = fullfile(outFolder, [baseName '_Uretilebilirlik.pdf']);
if isfile(pdfFile)
    try
        delete(pdfFile);
    catch
    end
end
if isfile(pdfFile)
    pdfFile = fullfile(outFolder, [baseName '_Uretilebilirlik_' char(datetime('now', 'Format', 'yyyyMMdd_HHmmss')) '.pdf']);
    fprintf('The old report is open in another program; new report: %s\n', pdfFile);
end

try
    exportgraphics(figs(1), pdfFile, 'ContentType', 'vector');
    for p = 2:nPages
        exportgraphics(figs(p), pdfFile, 'ContentType', 'vector', 'Append', true);
    end
    fprintf('\nPDF report saved to:\n%s\n', pdfFile);
catch pdfErr
    fprintf('\nMulti-page PDF export failed: %s\n', pdfErr.message);
    if isfile(pdfFile)
        delete(pdfFile);
    end
    for p = 1:nPages
        print(figs(p), fullfile(outFolder, sprintf('%s_Uretilebilirlik_page%d.pdf', baseName, p)), '-dpdf');
    end
    fprintf('Report saved as separate pages in:\n%s\n', outFolder);
end
close(figs);

%% ========================= Local functions =========================

function surfs = readSurfaces(TheSystem)
% Reads the LDE data used by the report for every surface (0..N-1).
lde = TheSystem.LDE;
n = lde.NumberOfSurfaces;
surfs = struct([]);
for i = 0:n - 1
    s = lde.GetSurfaceAt(i);
    d = struct();
    d.no = i;
    d.type = char(s.Type.ToString());
    try
        d.typeName = char(s.TypeName);
    catch
        d.typeName = d.type;
    end
    d.comment = char(s.Comment);
    d.radius = s.Radius;
    d.thickness = s.Thickness;
    d.conic = s.Conic;
    d.semiDia = s.SemiDiameter;
    try
        d.mechSemiDia = s.MechanicalSemiDiameter;
    catch
        d.mechSemiDia = 0;
    end
    d.material = strtrim(char(s.Material));
    d.isCoordBreak = contains(lower(d.type), 'coordinatebreak');
    d.isGlass = ~isempty(d.material) && ~strcmpi(d.material, 'MIRROR');
    t = lower([d.type ' ' d.typeName]);
    d.isAsphere = contains(t, 'asphere') || contains(t, 'aspheric') || contains(t, 'binary') || ...
        contains(t, 'qtype') || contains(t, 'q-type') || contains(t, 'zernike') || ...
        (contains(t, 'standard') && d.conic ~= 0);
    d.params = readParameters(s);
    surfs = [surfs, d]; %#ok<AGROW>
end
end

function pars = readParameters(surf)
% Non-zero parameter columns (aspheric coefficients etc.) with their LDE headers
pars = struct('name', {}, 'value', {});
for k = 1:24
    try
        col = eval(sprintf('ZOSAPI.Editors.LDE.SurfaceColumn.Par%d', k));
        c = surf.GetSurfaceCell(col);
        v = c.DoubleValue;
    catch
        continue;
    end
    if isempty(v) || ~isfinite(v) || v == 0
        continue;
    end
    h = '';
    try
        h = strtrim(char(c.Header));
    catch
    end
    if isempty(h)
        h = sprintf('Par %d', k);
    end
    pars(end + 1) = struct('name', h, 'value', v); %#ok<AGROW>
end
end

function z = sagAt(TheSystem, surfNo, r)
% Sag of a surface at radial coordinates r (along local y) with the SAGY
% operand. The data column that takes the Y coordinate is found once on the
% first curved surface: in the wrong column Y stays 0 and the sag is 0.
persistent col
op = ZOSAPI.Editors.MFE.MeritOperandType.SAGY;
z = zeros(size(r));
if isempty(col)
    ymax = max(abs(r(:)));
    v = [abs(sagyValue(TheSystem, op, surfNo, ymax, 1)), abs(sagyValue(TheSystem, op, surfNo, ymax, 2))];
    if max(v) == 0
        return;                       % flat surface: column cannot be found yet
    end
    [~, col] = max(v);
    fprintf('SAGY: Y coordinate is in data column %d.\n', col);
end
for j = 1:numel(r)
    z(j) = sagyValue(TheSystem, op, surfNo, r(j), col);
end
end

function v = sagyValue(TheSystem, op, surfNo, y, col)
d = zeros(1, 6);
d(col) = y;
v = TheSystem.MFE.GetOperandValue(op, surfNo, 0, d(1), d(2), d(3), d(4), d(5), d(6));
end

function C = curvatureFromProfile(P)
% Tangential and sagittal curvature of a rotationally symmetric surface from
% its sag profile (central differences), mirrored to -SD..SD.
zE = P.zExt(:);
h = P.h;
n = numel(P.r);
zm = [zE(2); zE(1:n - 1)];        % z(r - h), using z(-h) = z(h)
zp = zE(2:n + 1);                 % z(r + h)
z0 = zE(1:n);
d1 = (zp - zm) / (2 * h);
d2 = (zp - 2 * z0 + zm) / h^2;
kt = d2 ./ (1 + d1.^2).^1.5;
ks = d1 ./ (P.r .* sqrt(1 + d1.^2));
ks(1) = kt(1);
C.x = [-flipud(P.r(2:end)); P.r];
C.kt = [flipud(kt(2:end)); kt];
C.ks = [flipud(ks(2:end)); ks];
end

function idm = resolveIdm(names)
idm = [];
for i = 1:numel(names)
    try
        idm = eval(['ZOSAPI.Analysis.AnalysisIDM.' names{i}]);
        return;
    catch
    end
end
error('Analysis type not found in this ZOS-API version: %s', strjoin(names, ' / '));
end

function [lines, note] = runSagTable(TheSystem, surfNo, step, txtFile)
% Runs Zemax's Sag Table on one surface and returns the text from
% "Units are ..." to the end. note: '' if the table matches SAGY, else a warning.
lines = {};
note = '';
try
    an = TheSystem.Analyses.New_Analysis(resolveIdm({'SagTable', 'SurfaceSagTable'}));
    closer = onCleanup(@() an.Close()); %#ok<NASGU>
    s = an.GetSettings();
    setOk = true;
    try
        s.Surface.SetSurfaceNumber(surfNo);
    catch
        setOk = false;
    end
    stepOk = true;
    try
        s.StepSize = step;
    catch
        stepOk = false;
    end
    an.ApplyAndWaitForCompletion();
    res = an.GetResults();
    if isfile(txtFile)
        delete(txtFile);
    end
    res.GetTextFile(txtFile);
    txt = readZemaxText(txtFile);
catch ME
    lines = {'Sag tablosu alınamadı:', ME.message};
    note = 'Zemax Sag Table analizi çalıştırılamadı.';
    return;
end

allLines = regexp(txt, '\r?\n', 'split');
startIdx = find(contains(allLines, 'Units are'), 1);
if isempty(startIdx)
    startIdx = find(contains(allLines, 'Method'), 1);
end
if isempty(startIdx)
    startIdx = 1;
end
lines = allLines(startIdx:end);
while ~isempty(lines) && isempty(strtrim(lines{end}))
    lines(end) = [];
end

% Check: surface number in the text, and the Sag column against SAGY
msgs = {};
m = regexp(txt, 'surface\s+(\d+)', 'tokens', 'once', 'ignorecase');
if ~isempty(m) && str2double(m{1}) ~= surfNo
    msgs{end + 1} = sprintf('Tablo yüzey %s için (istenen %d).', m{1}, surfNo);
end
if ~setOk
    msgs{end + 1} = 'Yüzey ayarı API ile yapılamadı.';
end
if ~stepOk
    msgs{end + 1} = 'Adım (step size) API ile ayarlanamadı; varsayılan adım kullanıldı.';
end
rows = parseNumberRows(lines, 3);
if ~isempty(rows)
    zRef = sagAt(TheSystem, surfNo, rows(:, 1));
    err = max(abs(abs(rows(:, 2)) - abs(zRef)));
    if err > 1e-4 * max(1, max(abs(zRef)))
        msgs{end + 1} = sprintf('Tablodaki sag değerleri SAGY ile tutmuyor (fark %.3g mm).', err);
    end
else
    msgs{end + 1} = 'Tablodan sayısal satır okunamadı.';
end
note = strjoin(msgs, ' ');
end

function txt = readZemaxText(file)
% Zemax text output is usually UTF-16 LE with a BOM
fid = fopen(file, 'r');
if fid < 0
    error('Text output could not be read: %s', file);
end
b = fread(fid, Inf, '*uint8')';
fclose(fid);
if numel(b) >= 2 && b(1) == 255 && b(2) == 254
    b = b(3:end);
    b = b(1:2 * floor(numel(b) / 2));
    txt = char(typecast(b, 'uint16'));
elseif numel(b) >= 3 && all(b(1:3) == [239 187 191])
    txt = native2unicode(b(4:end), 'UTF-8');
else
    txt = native2unicode(b, 'windows-1254');
end
end

function rows = parseNumberRows(lines, nCols)
% Lines made of exactly nCols numbers (decimal comma or point)
rows = zeros(0, nCols);
for i = 1:numel(lines)
    tok = strsplit(strtrim(lines{i}));
    if numel(tok) ~= nCols
        continue;
    end
    v = str2double(strrep(tok, ',', '.'));
    if all(isfinite(v))
        rows(end + 1, :) = v; %#ok<AGROW>
    end
end
end

function [curves, note] = runCurvature(TheSystem, surfNo)
% Runs Zemax's Curvature Cross Section on one surface (default settings,
% remove: none). curves: struct array (label, x, y).
curves = struct('label', {}, 'x', {}, 'y', {});
note = '';
try
    an = TheSystem.Analyses.New_Analysis(resolveIdm({'SurfaceCurvatureCross'}));
    closer = onCleanup(@() an.Close()); %#ok<NASGU>
    s = an.GetSettings();
    try
        s.Surface.SetSurfaceNumber(surfNo);
    catch
        note = 'Yüzey ayarı API ile yapılamadı.';
    end
    an.ApplyAndWaitForCompletion();
    res = an.GetResults();
    ds = res.DataSeries;
    for i = 1:res.NumberOfDataSeries
        d = ds(i);
        x = d.XData.Data.double;
        y = d.YData.Data.double;
        x = x(:);
        if size(y, 1) ~= numel(x)
            y = y.';
        end
        desc = strtrim(char(d.Description));
        labels = {};
        try
            sl = d.SeriesLabels;
            for j = 1:sl.Length
                labels{j} = char(sl(j)); %#ok<AGROW>
            end
        catch
        end
        % One series with the columns 'Y-Coordinate' and 'Curvature'
        % (OpticStudio 2025 R2): only the curve named in the description
        % (Tangential Curvature) is returned
        ic = find(contains(lower(labels), 'coord'), 1);
        iv = find(contains(lower(labels), 'curv'), 1);
        if ~isempty(ic) && ~isempty(iv) && max(ic, iv) <= size(y, 2)
            curves(end + 1) = struct('label', desc, 'x', y(:, ic), 'y', y(:, iv)); %#ok<AGROW>
            continue;
        end
        for j = 1:size(y, 2)
            if j <= numel(labels) && ~isempty(labels{j})
                lab = labels{j};
            else
                lab = desc;
            end
            curves(end + 1) = struct('label', lab, 'x', x, 'y', y(:, j)); %#ok<AGROW>
        end
    end
catch ME
    note = ['Zemax Curvature Cross Section alınamadı: ' ME.message];
end
end

function [x, y, src] = pickCurve(A, kind)
% kind: 'tan' or 'sag'. Zemax data if found, else the MATLAB calculation.
C = A.calc;
if strcmp(kind, 'tan')
    yCalc = C.kt;
else
    yCalc = C.ks;
end
x = C.x;
y = yCalc;
src = 'MATLAB (SAGY profilinden)';
cv = A.apiCurves;
idx = [];
for i = 1:numel(cv)
    lab = lower(cv(i).label);
    if (strcmp(kind, 'tan') && contains(lab, 'tan')) || (strcmp(kind, 'sag') && contains(lab, 'sag'))
        idx = i;
        break;
    end
end
if isempty(idx) && numel(cv) == 2
    idx = 1 + strcmp(kind, 'sag');   % unlabeled: tangential first, sagittal second
end
if ~isempty(idx)
    x = cv(idx).x;
    y = cv(idx).y;
    src = 'Zemax Curvature Cross Section';
    ok = isfinite(y);
    yc = interp1(C.x, yCalc, x(ok), 'linear', NaN);
    rng = max(yCalc) - min(yCalc);
    rel = max(abs(y(ok) - yc), [], 'omitnan') / max(rng, max(abs(yCalc)) * 1e-3);
    if isfinite(rel)
        src = sprintf('%s  (SAGY hesabıyla fark: aralığın %%%.2g''i)', src, 100 * rel);
        if rel > 0.05
            src = [src '  UYARI: farklı yüzey / ayar olabilir'];
        end
    end
end
end

%% ----------------------------- Pages ------------------------------

function fig = summaryPage(reportTitle, fileName, lenses, asphereSurfaces, lensUnits)
fig = newA4Page();
annotation(fig, 'textbox', [0.06 0.86 0.88 0.06], 'String', {reportTitle, 'Üretilebilirlik Raporu'}, ...
    'FontName', 'Arial', 'FontSize', 15, 'FontWeight', 'bold', 'HorizontalAlignment', 'center', ...
    'EdgeColor', 'none', 'Interpreter', 'none');
info = {sprintf('Dosya        : %s', fileName), ...
    sprintf('Tarih        : %s', char(datetime('now', 'Format', 'dd.MM.yyyy HH:mm'))), ...
    sprintf('Birim        : %s', lensUnits), ...
    sprintf('Lens sayısı  : %d', numel(lenses)), ...
    sprintf('Asferik / Binary 2 yüzeyler: %s', strtrim(sprintf('%d  ', asphereSurfaces))), ''};

hdr = sprintf('%-4s %-8s %-10s %11s %11s %9s %9s %9s %9s %9s', ...
    'Lens', 'Yüzey', 'Malzeme', 'R ön', 'R arka', 'CT', 'ET', 'Ø CA ön', 'Ø CA arka', 'Ø Mek.');
rows = {hdr, repmat('-', 1, numel(hdr))};
for k = 1:numel(lenses)
    L = lenses(k);
    rows{end + 1} = sprintf('%-4d %-8s %-10s %11s %11s %9s %9s %9s %9s %9s', L.no, ...
        sprintf('%d-%d', L.front.no, L.back.no), truncate(L.material, 10), ...
        fmtR(L.front.radius), fmtR(L.back.radius), fmt(L.ct, 4), fmt(L.et, 4), ...
        fmt(2 * L.front.semiDia, 3), fmt(2 * L.back.semiDia, 3), fmt(2 * L.mechSemiDia, 3)); %#ok<AGROW>
end
notes = {'', 'Notlar:', ...
    '- R: eğrilik yarıçapı (asferiklerde taban yarıçapı). CT: merkez kalınlık.', ...
    '- ET: kenar kalınlık = CT + sag_arka(SD_arka) - sag_ön(SD_ön) (flanşlarda).', ...
    '- Ø CA: clear aperture (2 x semi-diameter). Ø Mek.: mekanik çap.', ...
    '- Çizimler SAGY profilinden MATLAB ile çizilmiştir; ölçek 1:1 orantılıdır.', ...
    '- Asferik yüzeylerin sag tablosu ve curvature grafikleri ilgili lens sayfasındadır.', ...
    '- DOE (Binary 2) zone tablosu ayrıca eklenir.'};
annotation(fig, 'textbox', [0.06 0.08 0.88 0.76], 'String', [info, rows, notes], ...
    'FontName', 'Courier New', 'FontSize', 8, 'EdgeColor', 'none', 'Interpreter', 'none', ...
    'VerticalAlignment', 'top');
end

function fig = lensPage(reportTitle, L, A) %#ok<INUSL>
fig = newA4Page();
addPageTitle(fig, sprintf('LENS %d  -  %s  -  Yüzey %d / %d', L.no, L.material, L.front.no, L.back.no));

if isempty(A)
    % No aspheric surface: large drawing and the data table
    ax = axes(fig, 'Position', [0.10 0.50 0.80 0.40]);
    drawLens(ax, L);
    dataTable(fig, L, [0.06 0.06 0.88 0.42], 8);
    return;
end

ax = axes(fig, 'Position', [0.05 0.62 0.45 0.29]);
drawLens(ax, L);
sagBox(fig, A, [0.52 0.60 0.44 0.31]);
dataTable(fig, L, [0.06 0.43 0.88 0.17], 6.5);
curvaturePlots(fig, A, [0.12 0.26 0.80 0.13], [0.12 0.07 0.80 0.13]);
end

function fig = asphPage(reportTitle, L, A) %#ok<INUSL>
fig = newA4Page();
addPageTitle(fig, sprintf('LENS %d  -  %s  -  Asferik yüzey %d', L.no, L.material, A.surf));
sagBox(fig, A, [0.08 0.50 0.84 0.40]);
curvaturePlots(fig, A, [0.12 0.29 0.80 0.15], [0.12 0.08 0.80 0.15]);
end

function sagBox(fig, A, pos)
lines = [{sprintf('SAG TABLE  -  Yüzey %d  (adım %s mm)', A.surf, fmt(A.step, 4)), ''}, A.sagLines];
if ~isempty(A.sagNote)
    lines = [lines, {'', ['UYARI: ' A.sagNote]}];
end
fs = 7;
if numel(lines) > 34
    fs = 6;
end
annotation(fig, 'textbox', pos, 'String', lines, 'FontName', 'Courier New', 'FontSize', fs, ...
    'EdgeColor', [0.7 0.7 0.7], 'Interpreter', 'none', 'VerticalAlignment', 'top');
end

function curvaturePlots(fig, A, posT, posS)
kinds = {'tan', 'sag'};
titles = {'Tangential Curvature', 'Sagittal Curvature'};
pos = {posT, posS};
for i = 1:2
    [x, y, src] = pickCurve(A, kinds{i});
    ax = axes(fig, 'Position', pos{i});
    plot(ax, x, y, 'b-', 'LineWidth', 1);
    grid(ax, 'on');
    xlim(ax, [min(x) max(x)]);
    yr = [min(y) max(y)];
    if diff(yr) > 0
        ylim(ax, yr + [-0.05 0.05] * diff(yr));
    end
    set(ax, 'FontName', 'Arial', 'FontSize', 7);
    xlabel(ax, 'Position in Millimeters', 'FontSize', 7);
    ylabel(ax, {'Curvature in', 'inverse Millimeters'}, 'FontSize', 7);
    title(ax, sprintf('%s  -  Yüzey %d', titles{i}, A.surf), 'FontSize', 8, 'Interpreter', 'none');
    note = ['Kaynak: ' src];
    if i == 1 && ~isempty(A.curvNote)
        note = [note '   ' A.curvNote];
    end
    text(ax, 0, -0.30, note, 'Units', 'normalized', 'FontName', 'Arial', 'FontSize', 6, ...
        'Color', [0.35 0.35 0.35], 'Interpreter', 'none', 'VerticalAlignment', 'top');
end
end

function dataTable(fig, L, pos, fs)
% Surface data of the lens in a monospace table
lines = {sprintf('Malzeme: %s    CT: %s    ET: %s    Ø Mek.: %s    (mm)', L.material, ...
    fmt(L.ct, 4), fmt(L.et, 4), fmt(2 * L.mechSemiDia, 4)), ''};
S = [L.front, L.back];
names = {'Ön', 'Arka'};
sags = [L.sagFront, L.sagBack];
for i = 1:2
    s = S(i);
    lines{end + 1} = sprintf('%s yüzey (S%d)  Tip: %s   R: %s   Konik: %s   Ø CA: %s   Sag@CA: %s', ...
        names{i}, s.no, s.typeName, fmtR(s.radius), fmt(s.conic, 6), fmt(2 * s.semiDia, 4), fmt(sags(i), 5)); %#ok<AGROW>
    if ~isempty(s.params)
        p = s.params;
        parts = arrayfun(@(q) sprintf('%s = %s', q.name, fmtE(q.value)), p, 'UniformOutput', false);
        for j = 1:2:numel(parts)
            lines{end + 1} = ['     ' strjoin(parts(j:min(j + 1, end)), '     ')]; %#ok<AGROW>
        end
    end
    if contains(lower(s.type), 'binary')
        lines{end + 1} = '     Binary 2 (DOE) faz katsayıları ve zone tablosu ayrıca eklenir.'; %#ok<AGROW>
    end
end
annotation(fig, 'textbox', pos, 'String', lines, 'FontName', 'Courier New', 'FontSize', fs, ...
    'EdgeColor', 'none', 'Interpreter', 'none', 'VerticalAlignment', 'top');
end

function drawLens(ax, L)
% ISO-style cross section of a singlet: profile from SAGY, flats from the
% clear semi-diameter to the mechanical semi-diameter, with dimensions.
hold(ax, 'on');
axis(ax, 'equal');
axis(ax, 'off');

rm = L.mechSemiDia;
pF = L.profFront;
pB = L.profBack;
zFe = pF.z(end);                % front sag at its clear SD
zBe = L.ct + pB.z(end);         % back surface z at its clear SD

% Outline (upper half, then mirrored)
xF = [zFe; flipud(pF.z); pF.z; zFe];
yF = [rm; flipud(pF.r); -pF.r; -rm];
xB = [zBe; flipud(L.ct + pB.z); L.ct + pB.z; zBe];
yB = [rm; flipud(pB.r); -pB.r; -rm];
k = 'k';
plot(ax, xF, yF, k, 'LineWidth', 1.4);
plot(ax, xB, yB, k, 'LineWidth', 1.4);
plot(ax, [zFe zBe], [rm rm], k, 'LineWidth', 1.4);
plot(ax, [zFe zBe], [-rm -rm], k, 'LineWidth', 1.4);

% Scale for the dimension offsets
D = 2 * rm;
zMin = min([xF; xB]);
zMax = max([xF; xB]);
W = max(zMax - zMin, 0.15 * D);
g = 0.06 * D;                   % offset step
fs = 7;

% Optical axis
plot(ax, [zMin - 0.3 * W, zMax + 0.3 * W], [0 0], '-.', 'Color', [0.3 0.3 0.3], 'LineWidth', 0.5);

% Diameters
dimV(ax, zMin - 0.6 * W, -L.front.semiDia, L.front.semiDia, ['Ø ' fmt(2 * L.front.semiDia, 4)], fs, 'left');
dimV(ax, zMax + 0.6 * W, -L.back.semiDia, L.back.semiDia, ['Ø ' fmt(2 * L.back.semiDia, 4)], fs, 'right');
dimV(ax, zMax + 1.3 * W, -rm, rm, ['Ø ' fmt(2 * rm, 4) ' (mek.)'], fs, 'right');

% Centre thickness (below), edge thickness and sags (above)
dimH(ax, 0, L.ct, -rm - g, ['CT ' fmt(L.ct, 4)], fs, 'below');
plot(ax, [0 0], [0 -rm - g], ':', 'Color', [0.5 0.5 0.5], 'LineWidth', 0.5);
plot(ax, [L.ct L.ct], [0 -rm - g], ':', 'Color', [0.5 0.5 0.5], 'LineWidth', 0.5);
dimH(ax, zFe, zBe, rm + g, ['ET ' fmt(L.et, 4)], fs, 'above');
dimH(ax, 0, zFe, rm + 2.4 * g, ['sag ' fmt(L.sagFront, 5)], fs, 'above');
dimH(ax, L.ct, zBe, rm + 3.8 * g, ['sag ' fmt(L.sagBack, 5)], fs, 'above');
plot(ax, [0 0], [0 rm + 2.4 * g], ':', 'Color', [0.5 0.5 0.5], 'LineWidth', 0.5);
plot(ax, [L.ct L.ct], [0 rm + 3.8 * g], ':', 'Color', [0.5 0.5 0.5], 'LineWidth', 0.5);

% Surface labels
text(ax, zMin - 0.15 * W, -rm - 2.5 * g, sprintf('S%d', L.front.no), 'FontName', 'Arial', 'FontSize', fs, ...
    'HorizontalAlignment', 'center');
text(ax, zMax + 0.15 * W, -rm - 2.5 * g, sprintf('S%d', L.back.no), 'FontName', 'Arial', 'FontSize', fs, ...
    'HorizontalAlignment', 'center');
text(ax, (zMin + zMax) / 2, -rm - 4.2 * g, L.material, 'FontName', 'Arial', 'FontSize', 10, ...
    'FontWeight', 'bold', 'HorizontalAlignment', 'center', 'Interpreter', 'none');

xlim(ax, [zMin - 1.2 * W, zMax + 2.0 * W]);
ylim(ax, [-rm - 5 * g, rm + 5 * g]);
hold(ax, 'off');
end

function dimV(ax, x, y1, y2, label, fs, side)
c = [0 0 0];
plot(ax, [x x], [y1 y2], '-', 'Color', c, 'LineWidth', 0.6);
plot(ax, x, y2, '^', 'Color', c, 'MarkerFaceColor', c, 'MarkerSize', 3);
plot(ax, x, y1, 'v', 'Color', c, 'MarkerFaceColor', c, 'MarkerSize', 3);
if strcmp(side, 'left')
    ha = 'bottom';
else
    ha = 'top';
end
text(ax, x, (y1 + y2) / 2, ['  ' label], 'Rotation', 90, 'FontName', 'Arial', 'FontSize', fs, ...
    'HorizontalAlignment', 'center', 'VerticalAlignment', ha, 'Interpreter', 'none');
end

function dimH(ax, x1, x2, y, label, fs, side)
c = [0 0 0];
plot(ax, [x1 x2], [y y], '-', 'Color', c, 'LineWidth', 0.6);
if x2 >= x1
    m1 = '<'; m2 = '>';
else
    m1 = '>'; m2 = '<';
end
plot(ax, x1, y, m1, 'Color', c, 'MarkerFaceColor', c, 'MarkerSize', 3);
plot(ax, x2, y, m2, 'Color', c, 'MarkerFaceColor', c, 'MarkerSize', 3);
if strcmp(side, 'above')
    va = 'bottom';
else
    va = 'top';
end
text(ax, max(x1, x2), y, ['  ' label], 'FontName', 'Arial', 'FontSize', fs, ...
    'HorizontalAlignment', 'left', 'VerticalAlignment', va, 'Interpreter', 'none');
end

%% ----------------------------- Formatting ------------------------------

function s = fmt(v, nd)
s = sprintf('%.*f', nd, v);
if getappdata(groot, 'uretDecimalComma')
    s = strrep(s, '.', ',');
end
end

function s = fmtE(v)
s = sprintf('%.6E', v);
if getappdata(groot, 'uretDecimalComma')
    s = strrep(s, '.', ',');
end
end

function s = fmtR(r)
if ~isfinite(r) || r == 0
    s = 'Sonsuz';
else
    s = fmt(r, 4);
end
end

function s = truncate(s, n)
if numel(s) > n
    s = s(1:n);
end
end

function fig = newA4Page()
fig = figure('Visible', 'off', 'Color', 'w', 'Units', 'centimeters', ...
    'Position', [1 1 21 29.7], 'PaperUnits', 'centimeters', ...
    'PaperSize', [21 29.7], 'PaperPosition', [0 0 21 29.7]);
end

function addPageTitle(fig, titleText)
% Arial is set explicitly: the default font has no Turkish glyphs in the PDF
annotation(fig, 'textbox', [0.06 0.915 0.88 0.04], 'String', titleText, ...
    'FontName', 'Arial', 'FontSize', 11, 'FontWeight', 'bold', 'HorizontalAlignment', 'center', ...
    'VerticalAlignment', 'middle', 'EdgeColor', 'none', 'Interpreter', 'none');
end

function addPageFrame(fig, headerText, pageNo, nPages)
% Header, footer with page number and an almost-white page border. The
% border keeps the whole A4 page when exportgraphics crops to the content.
ax = axes(fig, 'Position', [0 0 1 1], 'Visible', 'off', 'XLim', [0 1], 'YLim', [0 1]);
hold(ax, 'on');
plot(ax, [0.001 0.999 0.999 0.001 0.001], [0.001 0.001 0.999 0.999 0.001], ...
    '-', 'Color', [0.995 0.995 0.995], 'LineWidth', 0.5);
plot(ax, [0.06 0.94], [0.965 0.965], '-', 'Color', [0.6 0.6 0.6], 'LineWidth', 0.5);
plot(ax, [0.06 0.94], [0.035 0.035], '-', 'Color', [0.6 0.6 0.6], 'LineWidth', 0.5);
text(ax, 0.06, 0.970, headerText, 'FontName', 'Arial', 'FontSize', 8, 'Color', [0.4 0.4 0.4], ...
    'VerticalAlignment', 'bottom', 'Interpreter', 'none');
text(ax, 0.94, 0.030, sprintf('Sayfa %d / %d', pageNo, nPages), 'FontName', 'Arial', 'FontSize', 8, ...
    'Color', [0.4 0.4 0.4], 'HorizontalAlignment', 'right', 'VerticalAlignment', 'top', ...
    'Interpreter', 'none');
hold(ax, 'off');
end

%% ----------------------------- Connection ------------------------------

function app = InitConnection()

import System.Reflection.*;

% Find the installed version of OpticStudio.
zemaxData = winqueryreg('HKEY_CURRENT_USER', 'Software\Zemax', 'ZemaxRoot');
NetHelper = strcat(zemaxData, '\ZOS-API\Libraries\ZOSAPI_NetHelper.dll');
% Note -- uncomment the following line to use a custom NetHelper path
% NetHelper = 'C:\Users\gayeisik\Documents\Zemax\ZOS-API\Libraries\ZOSAPI_NetHelper.dll';

NET.addAssembly(NetHelper);

success = ZOSAPI_NetHelper.ZOSAPI_Initializer.Initialize();
% Note -- uncomment the following line to use a custom initialization path
% success = ZOSAPI_NetHelper.ZOSAPI_Initializer.Initialize('C:\Program Files\Ansys Zemax OpticStudio 2025 R2.04');
if success == 1
    LogMessage(strcat('Found OpticStudio at: ', char(ZOSAPI_NetHelper.ZOSAPI_Initializer.GetZemaxDirectory())));
else
    LogMessage('NOT-Found OpticStudio');
    app = [];
    return;
end

NET.addAssembly(AssemblyName('ZOSAPI_Interfaces'));
NET.addAssembly(AssemblyName('ZOSAPI'));

TheConnection = ZOSAPI.ZOSAPI_Connection();
TheConnection.ConnectionTimeoutSeconds = 20;
app = TheConnection.CreateNewApplication();

if isempty(app)
    HandleError('An unknown connection error occurred!');
end
if ~app.IsValidLicenseForAPI
    HandleError('License check failed!');
end

end

function LogMessage(msg)
disp(msg);
end

function HandleError(error)
ME = MException('zosapi:HandleError', error);
throw(ME);
end

function CleanupConnection(TheApplication)
TheApplication.CloseApplication();
end
