function sonuc = CT_Lens_Modeli(ozelAyar)
%% TOMOGRAFİDEN LENS MODELİ TAHMİNİ (MATLAB)
% NE YAPAR
%   Bir objektifin X-ışını tomografi (CT) görüntülerinden her merceğin eğrilik
%   yarıçaplarını (R1, R2), merkez kalınlığını, çapını ve mercekler arası
%   boşlukları çıkarır. Ölçek, ölçüsü bilinen bir referans mercekten bulunur;
%   diğer merceklerin tümü aynı ölçekle mm'ye çevrilir. Sonuç 3D çizilir.
%
% NASIL ÇALIŞIR
%   1. Veri seçilir:
%        - Kesit yığını : klasörde .tif/.png/.jpg/.bmp veya .dcm dosyaları, çok
%                         sayfalı .tif ya da .raw/.vol (rawSize, rawType gerekir)
%        - Tek görüntü  : optik ekseni içeren tek bir kesit (ekran görüntüsü olabilir)
%        - Demo         : ölçüleri bilinen sentetik objektif; sonucu gerçekle karşılaştırır
%   2. Optik eksen üzerinde iki nokta tıklanır (yığında iki ayrı kesitte).
%      Eksen sonra mercek kenarlarından otomatik olarak düzeltilir.
%   3. Her merceğin içine, önden arkaya sırayla, BİR kez tıklanır; Enter'a basılır.
%      Yapıştırılmış (cemented) merceklerde her eleman için ayrı tıklanır.
%   4. Eksenden geçen kesitlerde (yığında nSections adet) her merceğin sınırı
%      piksel altı hassasiyetle bulunur ve yüzeylere küre oturtulur.
%   5. Referans merceğin bilinen ölçüsünden ölçek hesaplanır.
%
% HESAPLAR
%   Sınır   = mercek gri değeri ile komşu malzemenin gri değerinin tam ortası.
%   Yüzey   : z(r) = z0 + t*r + c*r^2 / (1 + sqrt(1 - c^2*r^2)),  R = 1/c
%             (t: küçük eğim/kaçıklık; aykırı noktalar elenir).
%   Ölçek   = bilinen ölçü[mm] / ölçülen değer[piksel]. Birden fazla ölçü
%             verilirse belirsizliklerine göre ağırlıklı ortalama alınır.
%   +/-     : yığında kesitler arası standart sapma, tek görüntüde fit
%             belirsizliği. Ölçek hatası dahil DEĞİLDİR.
%   İşaret  : Zemax ile aynı (eğrilik merkezi sağdaysa R > 0).
%
% SINIRLAR
%   - Cam türü CT'den kesin belirlenemez. "Gri" sütunu yalnızca referansa göre
%     bağıl X-ışını zayıflatmasıdır; kırılma indisi değildir.
%   - Tek görüntü optik eksenden GEÇMELİDİR; yoksa çap ve R küçük çıkar.
%   - "Asferik?" yalnızca bir uyarıdır; asferik katsayı hesaplanmaz.
%   - Işığın kırıldığı yöntemlerde (OCT, optik görüntü) sonuçlar geçerli değildir.
%
% ÇIKTILAR (verinin yanındaki "CT LENS ANALİZİ" klasörüne)
%   Mercekler.csv     : mercek başına R1, R2, kalınlık, çap, belirsizlikler
%   Yuzeyler.csv      : Lens Data Editor sırasıyla yüzey listesi (R, kalınlık, yarıçap)
%   Kesit_Kontrol.png : bulunan yüzeylerin CT kesiti üzerine çizimi (MUTLAKA KONTROL EDİN)
%   Model_3D.png      : 3D mercek modeli
%   Tiklamalar.mat    : tıklanan noktalar (reuseClicks = true ile tekrar kullanılır)

%% User settings
ayar.inputPath   = '';        % '' = sor; klasör / dosya yolu ya da 'demo'
% Referans mercek: bilinen ölçüleri mm olarak girin, bilinmeyenleri [] bırakın
ayar.refLens     = 1;         % referans merceğin tıklama sırası
ayar.refD        = [];        % çap (mm)
ayar.refCT       = [];        % merkez kalınlığı (mm)
ayar.refR1       = [];        % ön yüzey yarıçapı (mm, işareti önemsiz)
ayar.refR2       = [];        % arka yüzey yarıçapı (mm, işareti önemsiz)
% Veri
ayar.voxelSize   = [];        % [x y z] mm; bilinmiyorsa []. x: sütun, y: satır, z: kesitler arası.
                              % Kesit aralığı piksel boyundan farklıysa ORANI mutlaka girin
ayar.stackAxis   = 'slices';  % optik eksene en yakın yön: 'slices', 'rows' (dikey), 'cols' (yatay)
ayar.downsample  = 1;         % 2 = her yönde yarı çözünürlük (büyük veri / az bellek için)
ayar.rawSize     = [];        % .raw/.vol için [nx ny nz]
ayar.rawType     = 'uint16';  % .raw/.vol veri tipi (little-endian, başlıksız)
% Analiz
ayar.nSections   = 8;         % yığında kullanılan, eksenden geçen kesit sayısı
ayar.smoothSigma = 1.0;       % yumuşatma (piksel); gürültülü veride artırın
ayar.grayTol     = 0.18;      % mercek gri değerinden izin verilen bağıl sapma
ayar.fitFraction = 0.93;      % yüzeyin fit edilen kısmı (kenar/pah dışarıda kalır)
ayar.reuseClicks = false;     % true: Tiklamalar.mat varsa tekrar tıklama istemez
ayar.showPlots   = true;

if nargin > 0
    adlar = fieldnames(ozelAyar);
    for i = 1:numel(adlar)
        if ~isfield(ayar, adlar{i}), error('Bilinmeyen ayar: %s', adlar{i}); end
        ayar.(adlar{i}) = ozelAyar.(adlar{i});
    end
end

%% Veri
sonuc = [];
if isempty(ayar.inputPath)
    ayar.inputPath = veriSor();
    if isempty(ayar.inputPath), return; end
end
gercek = [];
tik = [];
if strcmpi(ayar.inputPath, 'demo')
    [V, vox, tik, gercek] = demoObjektif();
    kayitYeri = pwd;
    if isempty(ayar.refD) && isempty(ayar.refCT) && isempty(ayar.refR1) && isempty(ayar.refR2)
        ayar.refD = gercek(ayar.refLens).D;
    end
else
    [V, vox, kayitYeri] = veriOku(ayar);
end
if ~isempty(ayar.voxelSize)
    vox = ayar.voxelSize(:)' * ayar.downsample;
    if numel(vox) == 1, vox = vox * [1 1 1]; end
end
voxBiliniyor = ~isempty(vox);
if ~voxBiliniyor, vox = [1 1 1]; end
if numel(vox) == 2, vox(3) = vox(1); end

yigin = size(V, 3) > 1;
if yigin && ~strcmpi(ayar.inputPath, 'demo')
    switch lower(ayar.stackAxis)
        case 'slices'
        case 'rows', V = permute(V, [3 2 1]); vox = vox([1 3 2]);
        case 'cols', V = permute(V, [1 3 2]); vox = vox([3 2 1]);
        otherwise, error('stackAxis: ''slices'', ''rows'' veya ''cols'' olmalı.');
    end
end
% Tüm hesaplar "piksel" biriminde: 1 piksel = x yönündeki voksel boyu
oran = vox / vox(1);

ciktiKlasoru = fullfile(kayitYeri, 'CT LENS ANALİZİ');
if ~exist(ciktiKlasoru, 'dir'), mkdir(ciktiKlasoru); end
tikDosya = fullfile(ciktiKlasoru, 'Tiklamalar.mat');

%% Eksen ve mercek seçimi
if isempty(tik) && ayar.reuseClicks && exist(tikDosya, 'file')
    k = load(tikDosya);
    if ~isequal(k.boyut, size(V)) || max(abs(k.oran - oran)) > 1e-6
        error('Tiklamalar.mat başka bir veri veya ayar için. reuseClicks = false yapın.');
    end
    tik = k.tik;
end
if isempty(tik)
    tik = tiklat(V, oran, yigin, ayar);
    boyut = size(V); %#ok<NASGU>
    save(tikDosya, 'tik', 'boyut', 'oran');
end
eksen = tik.eksen;                 % eksen.p: başlangıç, eksen.d: birim yön (piksel)
nMercek = numel(tik.z);
if nMercek < 1, error('Hiç mercek seçilmedi.'); end
if ayar.refLens > nMercek, error('refLens = %d, ama %d mercek seçildi.', ayar.refLens, nMercek); end

if yigin
    acilar = (0:ayar.nSections-1) * pi / ayar.nSections;
else
    acilar = 0;
end

%% Ölçüm: eksen, mercek kenarlarından iki kez düzeltilir
zTik = tik.z;
for tur = 1:3
    olcum = [];
    for s = 1:numel(acilar)
        [S, r, z] = kesitAl(V, oran, eksen, acilar(s));
        if s == 1, S1 = S; r1 = r; z1 = z; end
        o = mercekleriOlc(S, r, z, zTik, ayar);
        olcum = [olcum; o]; %#ok<AGROW>  % satır: kesit, sütun: mercek
    end
    if tur < 3
        [eksen, dz] = ekseniDuzelt(eksen, olcum, acilar, yigin);
        zTik = zTik - dz;
    end
end

%% Kesitleri birleştir (piksel)
M = birlestir(olcum);
[~, sira] = sort([M.z1]);
if ~isequal(sira, 1:nMercek)
    error('Mercekler önden arkaya sırayla tıklanmalı.');
end

%% Ölçek
[olcek, olcekHata, olcekNotu] = olcekBul(M, ayar, vox(1), voxBiliniyor);

%% Sonuçlar (mm)
L = struct([]);
griRef = M(ayar.refLens).gri;
for k = 1:nMercek
    m = M(k);
    L(k).no   = k;
    [L(k).R1, L(k).R1_hata] = yaricap(m.c1, m.c1s, olcek);
    [L(k).R2, L(k).R2_hata] = yaricap(m.c2, m.c2s, olcek);
    L(k).CT   = (m.z2 - m.z1) * olcek;      L(k).CT_hata = m.cts * olcek;
    L(k).D    = m.D * olcek;                L(k).D_hata  = m.Ds * olcek;
    L(k).z1   = (m.z1 - M(1).z1) * olcek;   L(k).z2      = (m.z2 - M(1).z1) * olcek;
    L(k).gri  = m.gri / griRef;
    L(k).not  = '';
    if m.asf(1), L(k).not = [L(k).not 'S1 asferik? ']; end
    if m.asf(2), L(k).not = [L(k).not 'S2 asferik? ']; end
    if ~m.capGuvenli, L(k).not = [L(k).not 'Cap belirsiz (komsu parcadan ayrilamadi) ']; end
end
Y = yuzeyListesi(L, M, olcek);

raporla(L, Y, olcek, olcekHata, olcekNotu, gercek);
csvYaz(L, Y, ciktiKlasoru);

sonuc.mercekler   = L;
sonuc.yuzeyler    = Y;
sonuc.pikselBoyu  = olcek;
sonuc.gercek      = gercek;

%% Çizimler
if ayar.showPlots
    f1 = kesitCiz(S1, r1, z1, olcum(1, :), olcek, M(1).z1);
    print(f1, fullfile(ciktiKlasoru, 'Kesit_Kontrol.png'), '-dpng', '-r200');
    f2 = modelCiz(L);
    print(f2, fullfile(ciktiKlasoru, 'Model_3D.png'), '-dpng', '-r200');
    if yigin, hacimCiz(V, oran, olcek, min([M.gri]) / 2); end
end
fprintf('\nÇıktılar: %s\n', ciktiKlasoru);
end

% ==================== VERİ OKUMA ====================
function yol = veriSor()
yol = '';
s = questdlg('Hangi veri analiz edilecek?', 'CT Lens Modeli', ...
    'Kesit yığını (klasör)', 'Tek dosya', 'Demo', 'Kesit yığını (klasör)');
switch s
    case 'Kesit yığını (klasör)'
        k = uigetdir(pwd, 'Kesit görüntülerinin klasörü');
        if ~isequal(k, 0), yol = k; end
    case 'Tek dosya'
        [f, k] = uigetfile({'*.tif;*.tiff;*.png;*.jpg;*.jpeg;*.bmp;*.raw;*.vol;*.dcm', 'CT verisi'}, 'CT dosyası');
        if ~isequal(f, 0), yol = fullfile(k, f); end
    case 'Demo'
        yol = 'demo';
end
end

function [V, vox, kayitYeri] = veriOku(ayar)
yol = ayar.inputPath;
vox = [];
a = ayar.downsample;
if exist(yol, 'dir')
    kayitYeri = yol;
    d = dir(yol);
    adlar = {d(~[d.isdir]).name};
    uygun = ~cellfun(@isempty, regexpi(adlar, '\.(tiff?|png|jpe?g|bmp|dcm|ima)$', 'once'));
    adlar = adlar(uygun);
    if isempty(adlar), error('Klasörde uygun görüntü bulunamadı: %s', yol); end
    uz = cell(size(adlar));
    for i = 1:numel(adlar), [~, ~, uz{i}] = fileparts(lower(adlar{i})); end
    if numel(unique(uz)) > 1
        error('Klasörde farklı türde görüntüler var (%s). Yalnızca kesitleri bırakın.', strjoin(unique(uz), ', '));
    end
    dosyalar = fullfile(yol, dogalSirala(adlar));
    if any(strcmp(uz{1}, {'.dcm', '.ima'}))
        [dosyalar, vox] = dicomSirala(dosyalar);
    end
    dosyalar = dosyalar(1:a:end);
    for i = 1:numel(dosyalar)
        g = griOku(dosyalar{i}, 1);
        if i == 1
            boy = size(g);
            V = zeros([numel(1:a:boy(1)), numel(1:a:boy(2)), numel(dosyalar)], class(g));
        elseif ~isequal(size(g), boy)
            error('Kesit boyutları farklı: %s', dosyalar{i});
        end
        V(:, :, i) = kucult(g, a);
    end
elseif exist(yol, 'file')
    [kayitYeri, ~, u] = fileparts(yol);
    if isempty(kayitYeri), kayitYeri = pwd; end
    switch lower(u)
        case {'.raw', '.vol'}
            if numel(ayar.rawSize) ~= 3, error('.raw/.vol için rawSize = [nx ny nz] girin.'); end
            fid = fopen(yol, 'r', 'l');
            ham = fread(fid, prod(ayar.rawSize), ['*' ayar.rawType]);
            fclose(fid);
            if numel(ham) ~= prod(ayar.rawSize), error('Dosya boyu rawSize/rawType ile uyuşmuyor.'); end
            V = permute(reshape(ham, ayar.rawSize), [2 1 3]);
            V = V(1:a:end, 1:a:end, 1:a:end);
        case {'.tif', '.tiff'}
            n = numel(imfinfo(yol));
            for i = 1:a:n
                g = kucult(griOku(yol, i), a);
                if i == 1, V = zeros([size(g), numel(1:a:n)], class(g)); end
                V(:, :, (i - 1) / a + 1) = g;
            end
        otherwise
            V = kucult(griOku(yol, 1), a);
    end
else
    error('Bulunamadı: %s', yol);
end
if ~isempty(vox), vox = vox * a; end
end

function g = griOku(dosya, sayfa)
[~, ~, u] = fileparts(lower(dosya));
if any(strcmp(u, {'.dcm', '.ima'}))
    g = dicomread(dosya);                       % Image Processing Toolbox gerekir
else
    if sayfa > 1, [g, harita] = imread(dosya, sayfa); else, [g, harita] = imread(dosya); end
    if ~isempty(harita)                         % paletli görüntü -> gri
        gri = mean(harita, 2) * 255;
        g = reshape(gri(double(g(:)) + double(~isfloat(g))), size(g));
    end
end
if size(g, 3) > 1, g = mean(double(g(:, :, 1:min(3, size(g, 3)))), 3); end
if isa(g, 'double'), g = single(g); end
end

function g = kucult(g, a)
if a == 1, return; end
sinif = class(g);
g = conv2(double(g), ones(a) / a^2, 'same');
g = cast(g(1:a:end, 1:a:end), sinif);
end

function adlar = dogalSirala(adlar)
% "k2" < "k10" olacak şekilde sıralar
anahtar = regexprep(lower(adlar), '(\d+)', '000000000000$1');
anahtar = regexprep(anahtar, '0*(\d{12})(?!\d)', '$1');
[~, i] = sort(anahtar);
adlar = adlar(i);
end

function [dosyalar, vox] = dicomSirala(dosyalar)
n = numel(dosyalar);
no = zeros(n, 1); konum = nan(n, 3);
for i = 1:n
    b = dicominfo(dosyalar{i});
    if isfield(b, 'InstanceNumber') && ~isempty(b.InstanceNumber), no(i) = double(b.InstanceNumber); else, no(i) = i; end
    if isfield(b, 'ImagePositionPatient') && numel(b.ImagePositionPatient) == 3
        konum(i, :) = b.ImagePositionPatient(:)';
    end
end
[~, s] = sort(no);
dosyalar = dosyalar(s); konum = konum(s, :);
vox = [];
if isfield(b, 'PixelSpacing') && numel(b.PixelSpacing) == 2
    dz = NaN;
    if n > 1, dz = median(sqrt(sum(diff(konum).^2, 2))); end
    if ~(dz > 0) && isfield(b, 'SliceThickness') && ~isempty(b.SliceThickness), dz = b.SliceThickness; end
    if ~(dz > 0), dz = b.PixelSpacing(1); end
    vox = [b.PixelSpacing(2), b.PixelSpacing(1), dz];
end
end

% ==================== TIKLAMA ====================
function tik = tiklat(V, oran, yigin, ayar)
boy = [size(V, 2), size(V, 1), size(V, 3)] .* oran;     % x, y, z (piksel)
if yigin
    e.p = [boy(1)/2, boy(2)/2, 0]; e.d = [0 0 1];
    ad = {'1/2: x-z kesiti', '2/2: y-z kesiti'};
    ac = [0 pi/2];
    kay = zeros(2, 2);
    for i = 1:2
        [S, r, z] = kesitAl(V, oran, e, ac(i));
        f = goster(S, r, z, [ad{i} ' - optik eksen üzerinde uzak iki nokta tıklayın']);
        [zt, rt] = ginput(2);
        close(f);
        if numel(zt) < 2 || abs(diff(zt)) < 1, error('Eksen için iki farklı nokta gerekli.'); end
        p = polyfit(zt, rt, 1);
        kay(i, :) = p;
    end
    d = [kay(1, 1), kay(2, 1), 1];
    tik.eksen.p = e.p + [kay(1, 2), kay(2, 2), 0];
    tik.eksen.d = d / norm(d);
else
    f = figure('Name', 'Eksen', 'Color', 'w');
    imagesc(single(V)); axis image; colormap(gray(256));
    title('Optik eksen üzerinde iki nokta: önce ÖN taraf, sonra ARKA taraf');
    [x, y] = ginput(2);
    close(f);
    if numel(x) < 2, error('Eksen için iki nokta gerekli.'); end
    d = [diff(x) * oran(1), diff(y) * oran(2), 0];
    if norm(d) < 1, error('Eksen için iki farklı nokta gerekli.'); end
    tik.eksen.p = [x(1) * oran(1), y(1) * oran(2), 0];
    tik.eksen.d = d / norm(d);
end
[S, r, z] = kesitAl(V, oran, tik.eksen, 0);
f = goster(yumusat(S, ayar.smoothSigma), r, z, ...
    'Her merceğin içine eksen yakınında BİR kez tıklayın (soldan sağa), sonra Enter');
hold on; plot(z([1 end]), [0 0], 'y--');
zt = ginput();
close(f);
tik.z = sort(zt(:, 1))';
end

function f = goster(S, r, z, baslik)
f = figure('Name', 'CT kesiti', 'Color', 'w');
imagesc(z, r, S); axis image; colormap(gray(256));
xlabel('z (piksel)'); ylabel('r (piksel)'); title(baslik);
end

% ==================== KESİT ====================
function [S, r, z] = kesitAl(V, oran, e, aci)
% Optik ekseni içeren kesit: satırlar r, sütunlar z (1 piksel adım)
if size(V, 3) > 1
    u = cross([0 1 0], e.d); u = u / norm(u);           % ~x yönü
    v = cross(e.d, u);                                  % ~y yönü
    n = cos(aci) * u + sin(aci) * v;
    sinir = [size(V, 2), size(V, 1), size(V, 3)] .* oran;
    z = 0:ceil(sinir(3) / e.d(3));
    rm = floor(max(sinir(1:2)) / 2);
else
    n = [-e.d(2), e.d(1), 0];
    sinir = [size(V, 2) * oran(1), size(V, 1) * oran(2)];
    kose = [0 0; sinir(1) 0; 0 sinir(2); sinir] - repmat(e.p(1:2), 4, 1);
    z = floor(min(kose * e.d(1:2)')):ceil(max(kose * e.d(1:2)'));
    rm = ceil(max(abs(kose * n(1:2)')));
end
r = -rm:rm;
[Z, R] = meshgrid(z, r);
X = (e.p(1) + Z * e.d(1) + R * n(1)) / oran(1);
Y = (e.p(2) + Z * e.d(2) + R * n(2)) / oran(2);
K = (e.p(3) + Z * e.d(3) + R * n(3)) / oran(3);
if size(V, 3) == 1, K = ones(size(X)); end
S = ornekle(V, X, Y, K);
end

function S = ornekle(V, X, Y, K)
% Üç doğrusal aradeğerleme (tüm hacmi double'a çevirmeden). Dışarısı = en düşük gri.
[ny, nx, nz] = size(V);
ic = X >= 1 & X <= nx & Y >= 1 & Y <= ny & K >= 1 & K <= nz;
x = X(ic); y = Y(ic); k = K(ic);
x0 = min(floor(x), max(nx - 1, 1)); y0 = min(floor(y), max(ny - 1, 1)); k0 = min(floor(k), max(nz - 1, 1));
fx = x - x0; fy = y - y0; fk = k - k0;
d = zeros(size(x));
for a = 0:1
    for b = 0:1
        for c = 0:1
            if c == 1 && nz == 1, continue; end
            w = abs(1 - a - fx) .* abs(1 - b - fy) .* abs(1 - c - fk);
            d = d + w .* double(V(y0 + b + (x0 + a - 1) * ny + (k0 + c - 1) * ny * nx));
        end
    end
end
S = zeros(size(X));
if ~isempty(d), S(:) = min(d); end
S(ic) = d;
end

function S = yumusat(S, sigma)
if sigma <= 0, return; end
n = ceil(3 * sigma);
g = exp(-(-n:n).^2 / (2 * sigma^2)); g = g / sum(g);
agirlik = conv2(g, g, ones(size(S)), 'same');
S = conv2(g, g, S, 'same') ./ agirlik;
end

% ==================== MERCEK SINIRI VE FİT ====================
function o = mercekleriOlc(S, r, z, zTik, ayar)
Sf = yumusat(S, ayar.smoothSigma);
i0 = find(r == 0);
n = numel(zTik);
gri = zeros(1, n); j0 = zeros(1, n);
for k = 1:n
    [~, j0(k)] = min(abs(z - zTik(k)));
    parca = Sf(max(1, i0-4):min(end, i0+4), max(1, j0(k)-2):min(end, j0(k)+2));
    gri(k) = median(parca(:));
end
sirali = sort(Sf(:));
zemin = sirali(max(1, round(0.02 * numel(sirali))));
for k = 1:n
    tol = ayar.grayTol * abs(gri(k) - zemin);
    for j = [k-1, k+1]                      % yapıştırılmış komşudan ayırmak için
        if j >= 1 && j <= n
            fark = abs(gri(k) - gri(j));
            ara = min(mean(Sf(max(1, i0-2):min(end, i0+2), min(j0(k), j0(j)):max(j0(k), j0(j))), 1));
            if ara < zemin + 0.7 * (min(gri(k), gri(j)) - zemin), continue; end   % arada hava var
            if fark > 0.04 * abs(gri(k) - zemin), tol = min(tol, 0.45 * fark); end
        end
    end
    o(k) = tekMercek(Sf, r, z, i0, j0(k), gri(k), tol, zemin, k, ayar); %#ok<AGROW>
end
end

function o = tekMercek(S, r, z, i0, j0, g0, tol, zemin, no, ayar)
nr = numel(r); nz = numel(z);
zs = nan(nr, 2);                            % her satırda sol ve sağ sınır
uc = [NaN NaN]; ucTamam = [false false];
yonler = [-1 1];
bas = satirAraligi(S(i0, :), g0, tol, [j0 j0]);
if isempty(bas)
    error('Mercek %d: tıklanan yerde homojen bölge yok. Tıklamayı ya da grayTol/smoothSigma ayarını değiştirin.', no);
end
for y = 1:2
    g = g0; ab = bas; donuk = [false false]; nSizma = 0;
    i = i0;
    if y == 2, i = i0 + 1; end
    son = i0;
    while i >= 1 && i <= nr
        yeni = satirAraligi(S(i, :), g, tol, ab);
        if isempty(yeni), break; end
        % Komşu parçaya (yuva, ara halka) sızan taraf dondurulur
        sizdi = abs(yeni - ab) > 6 | yeni == 1 | yeni == nz;
        donuk = donuk | sizdi;
        if all(donuk), nSizma = Inf; break; end
        nSizma = nSizma + any(donuk);
        yeni(donuk) = ab(donuk);
        if diff(yeni) < 2, break; end
        ab = yeni; son = i;
        for t = 1:2
            if ~donuk(t), zs(i, t) = kenar(S(i, :), ab(t), 2*t - 3, g, zemin, z); end
        end
        satir = S(i, ab(1):ab(2));          % kupalaşma (beam hardening) takibi
        g = 0.95 * g + 0.05 * min(max(median(satir), g0 - tol), g0 + tol);
        i = i + yonler(y);
    end
    % Çap: mercek ortasındaki sütunda yanal sınır
    jm = round(mean(ab));
    pencere = max(1, jm-1):min(nz, jm+1);
    [uc(y), ucTamam(y)] = kenar(mean(S(:, pencere), 2)', son, yonler(y), g, zemin, r);
    ucTamam(y) = ucTamam(y) && nSizma <= 3;  % aynı grideki komşu parçaya sızma: çap güvenilmez
end
o.gri = g0;
o.rAlt = uc(1); o.rUst = uc(2);
o.D = uc(2) - uc(1);
o.capGuvenli = all(ucTamam);
yari = ayar.fitFraction * min(abs(uc));
sec = abs(r(:)) <= yari;
for t = 1:2
    ok = sec & isfinite(zs(:, t));
    if nnz(ok) < 8, error('Mercek %d: yüzey %d için yeterli nokta yok.', no, t); end
    o.yuzey(t) = kureFit(r(ok)', zs(ok, t), yari);
end
o.no = no;
end

function ab = satirAraligi(satir, g, tol, onceki)
% Önceki satırın aralığıyla en çok örtüşen, gri değeri uygun kesintisiz aralık
m = abs(satir - g) <= tol;
d = diff([0 m 0]);
a = find(d == 1); b = find(d == -1) - 1;
i = 1;                                      % 1-2 piksellik gürültü deliklerini kapat
while i < numel(a)
    if a(i+1) - b(i) <= 3 && all(abs(satir(b(i)+1:a(i+1)-1) - g) <= 2 * tol)
        b(i) = []; a(i+1) = [];
    else
        i = i + 1;
    end
end
ort = min(b, onceki(2)) - max(a, onceki(1));
[en, i] = max(ort);
if isempty(en) || en < 0, ab = []; else, ab = [a(i) b(i)]; end
end

function [x, tamam] = kenar(p, i, yon, g, zemin, eks)
% i'den yon'e doğru, mercek ile dış malzeme grisinin ortasını geçtiği nokta
idx = i + yon * (0:39);                     % bulanık kenar geniş olabilir
idx = idx(idx >= 1 & idx <= numel(p));
d = p(idx) - g;
% Dış malzeme = karşılaşılan İLK malzeme (dar hava aralığının arkasındaki
% metal yuva değil): sapmanın ilk tepe noktasında durulur
ilk = find(abs(d) > 0.15 * abs(g), 1);
if isempty(ilk), [~, ilk] = max(abs(d)); end
fark = d * sign(d(ilk));
e = ilk; dar = false;
for n = ilk+1:numel(fark)
    if fark(n) > fark(e), e = n; elseif fark(n) < fark(e) - 0.05 * abs(g), dar = true; break; end
    if n - ilk >= 4 && fark(n) - fark(n-4) < 0.04 * fark(e), break; end   % dış malzemenin düzlüğü
end
yarim = fark(e) / 2;
% Dar hava aralığı bulanıklık yüzünden tam karanlık görünmez; hava grisi esas alınır
if dar && d(ilk) < 0 && fark(e) > 0.55 * (g - zemin), yarim = (g - zemin) / 2; end
tamam = fark(e) > 0.1 * abs(g);
j = find(fark(1:e) >= yarim, 1);
if isempty(j) || j == 1
    x = eks(idx(1));
else
    w = (yarim - fark(j-1)) / (fark(j) - fark(j-1));
    x = eks(idx(j-1)) + w * (eks(idx(j)) - eks(idx(j-1)));
end
end

function f = kureFit(r, z, yari)
% p = [z0 t c]; ardından r^4 terimi eklenerek asferiklik denenir
ok = true(size(r));
p = polyfit(r, z, 2); p = [p(3); p(2); 2 * p(1)];
for it = 1:25
    [zm, J] = kureModel(p, r);
    e = z - zm;
    dp = J(ok, :) \ e(ok);
    p = p + dp;
    p(3) = max(min(p(3), 0.98 / max(abs(r))), -0.98 / max(abs(r)));
    e = z - kureModel(p, r);
    s = 1.4826 * median(abs(e - median(e(ok))));
    okYeni = abs(e) <= max(3.5 * s, 0.15);
    if nnz(okYeni) < 8, okYeni = ok; end
    bitti = isequal(okYeni, ok) && max(abs(dp)) < 1e-9;
    ok = okYeni;
    if bitti, break; end
end
[zm, J] = kureModel(p, r);
e = z - zm;
s2 = sum(e(ok).^2) / max(1, nnz(ok) - 3);
C = inv(J(ok, :)' * J(ok, :)) * s2;
f.z0 = p(1); f.t = p(2); f.c = p(3);
f.cs = 2 * sqrt(C(3, 3));                   % x2: komşu satırların hataları bağımsız değil
f.zs = 2 * sqrt(C(1, 1));
f.rms = sqrt(mean(e(ok).^2));
f.r = r; f.z = z; f.ok = ok; f.yari = yari;
% Asferiklik: küreye dik r^4 bileşeninin yüzey kenarındaki büyüklüğü (piksel)
q = (r / yari).^4;
qd = q(ok) - J(ok, :) * (J(ok, :) \ q(ok));
a4 = (qd' * e(ok)) / (qd' * qd);
f.asfPV = a4 * (max(qd) - min(qd));
f.asfS = 2 * sqrt(s2 / (qd' * qd)) * (max(qd) - min(qd));
end

function [zm, J] = kureModel(p, r)
k = sqrt(max(1 - p(3)^2 * r.^2, 1e-6));
zm = p(1) + p(2) * r + p(3) * r.^2 ./ (1 + k);
if nargout > 1, J = [ones(size(r)), r, r.^2 ./ (k .* (1 + k))]; end
end

function [e, dz] = ekseniDuzelt(e, olcum, acilar, yigin)
% Mercek kenarlarının orta noktalarından geçen doğru yeni eksen olur
A = []; b = []; nM = size(olcum, 2);
for s = 1:size(olcum, 1)
    for k = 1:nM
        o = olcum(s, k);
        if ~o.capGuvenli, continue; end
        zk = (o.yuzey(1).z0 + o.yuzey(2).z0) / 2;
        A = [A; cos(acilar(s)) * [1 zk], sin(acilar(s)) * [1 zk]]; %#ok<AGROW>
        b = [b; (o.rAlt + o.rUst) / 2]; %#ok<AGROW>
    end
end
dz = 0;
if isempty(b), return; end
sut = 1:4;
if ~yigin, sut = 1:2; end
zler = A(:, 2);
if ~yigin || numel(acilar) > 1
    ilk = zeros(1, nM);
    for k = 1:nM, ilk(k) = olcum(1, k).yuzey(1).z0; end
    % Tek mercekte eğim güvenilir değildir; yalnızca kaydırma yapılır
    if nM < 2 || max(ilk) - min(ilk) < 5 || numel(unique(round(zler))) < 2, sut = sut(mod(sut, 2) == 1); end
end
if rank(A(:, sut)) < numel(sut), return; end
x = zeros(4, 1); x(sut) = A(:, sut) \ b;
if yigin
    u = cross([0 1 0], e.d); u = u / norm(u);
    v = cross(e.d, u);
else
    u = [-e.d(2), e.d(1), 0]; v = [0 0 0];
end
p = e.p + x(1) * u + x(3) * v;
d = e.d + x(2) * u + x(4) * v; d = d / norm(d);
if yigin                                    % başlangıç yine z = 0 düzleminde
    dz = p(3) / d(3);
    p = p - dz * d; dz = -dz;
end
e.p = p; e.d = d;
end

function M = birlestir(olcum)
nS = size(olcum, 1);
for k = 1:size(olcum, 2)
    o = olcum(:, k);
    c = zeros(nS, 2); z0 = c; cs = c; zs = c; asf = c; asfS = c;
    for s = 1:nS
        for t = 1:2
            y = o(s).yuzey(t);
            c(s, t) = y.c; z0(s, t) = y.z0; cs(s, t) = y.cs; zs(s, t) = y.zs;
            asf(s, t) = y.asfPV; asfS(s, t) = y.asfS;
        end
    end
    D = [o.D]'; guvenli = [o.capGuvenli]';
    m.capGuvenli = mean(guvenli) >= 0.5;
    if any(guvenli), D = D(guvenli); end
    m.D = median(D);
    m.c1 = mean(c(:, 1)); m.c2 = mean(c(:, 2));
    m.z1 = mean(z0(:, 1)); m.z2 = mean(z0(:, 2));
    if nS > 1
        m.c1s = std(c(:, 1)); m.c2s = std(c(:, 2));
        m.cts = std(z0(:, 2) - z0(:, 1));
        m.Ds = max(std(D), 0.2);
        asfH = std(asf);
    else
        m.c1s = cs(1); m.c2s = cs(2);
        m.cts = hypot(zs(1), zs(2));
        m.Ds = 0.5;
        asfH = asfS;
    end
    m.gri = median([o.gri]);
    % Uyarı: küreden sapma hem 0.3 pikselden büyük hem de anlamlı olmalı
    m.asf = abs(mean(asf, 1)) > max(0.3, 4 * asfH);
    M(k) = m; %#ok<AGROW>
end
end

% ==================== ÖLÇEK VE SONUÇ ====================
function [olcek, hata, notu] = olcekBul(M, ayar, vox, voxBiliniyor)
m = M(ayar.refLens);
ad = {'çap', 'kalınlık', 'R1', 'R2'};
bilinen = {ayar.refD, ayar.refCT, ayar.refR1, ayar.refR2};
piksel = [m.D, m.z2 - m.z1, 1 / abs(m.c1), 1 / abs(m.c2)];
bagil = [m.Ds / m.D, max(m.cts, 0.2) / (m.z2 - m.z1), m.c1s / abs(m.c1), m.c2s / abs(m.c2)];
bagil = max(bagil, 1e-4);
v = find(~cellfun(@isempty, bilinen));
notu = {};
if isempty(v)
    if ~voxBiliniyor
        error(['Ölçek bulunamıyor: refD, refCT, refR1 veya refR2 ayarlarından en az birini ' ...
               '(ya da voxelSize) mm olarak girin.']);
    end
    olcek = vox; hata = NaN;
    notu{end+1} = 'Referans ölçü verilmedi; veri dosyasındaki/ayardaki voksel boyu kullanıldı.';
    return;
end
if any(v == 1) && ~m.capGuvenli
    notu{end+1} = 'UYARI: referans merceğin çapı yuvadan net ayrılamadı; kalınlık veya R ile ölçekleyin.';
end
b = zeros(size(v));
for i = 1:numel(v), b(i) = abs(bilinen{v(i)}) / piksel(v(i)); end
w = 1 ./ bagil(v).^2;
olcek = sum(w .* b) / sum(w);
hata = 1 / sqrt(sum(w));
for i = 1:numel(v)
    notu{end+1} = sprintf('Referans %-9s -> %.5f mm/piksel (+/- %%%.2f)', ad{v(i)}, b(i), 100 * bagil(v(i))); %#ok<AGROW>
end
sapma = abs(b / olcek - 1);
if any(sapma > max(0.01, 3 * bagil(v)))
    notu{end+1} = 'UYARI: referans ölçüler birbiriyle tutarsız. Referans mercek, kesit veya voksel oranı yanlış olabilir.';
end
if voxBiliniyor
    fark = 100 * (olcek / vox - 1);
    notu{end+1} = sprintf('Verideki voksel boyu %.5f mm; referans ölçeği ile fark %%%.2f', vox, fark);
end
end

function [R, h] = yaricap(c, cs, olcek)
if abs(c) < 2 * cs, R = Inf; h = NaN;       % düzlemden ayırt edilemiyor
else, R = olcek / c; h = olcek * cs / c^2;
end
end

function Y = yuzeyListesi(L, M, olcek)
% Lens Data Editor sırası; yapıştırılmış yüzeyler tek satır
Y = struct('R', {}, 'kalinlik', {}, 'yariCap', {}, 'ortam', {});
n = numel(L); atla = false;
for k = 1:n
    yc = L(k).D / 2;
    if ~atla
        Y(end+1) = struct('R', L(k).R1, 'kalinlik', L(k).CT, 'yariCap', yc, 'ortam', sprintf('CAM %d', k)); %#ok<AGROW>
    end
    atla = false; bosluk = 0; R2 = L(k).R2;
    if k < n
        bosluk = (M(k+1).z1 - M(k).z2) * olcek;
        h = min(M(k).D, M(k+1).D) / 2;
        kenarFark = (M(k+1).z1 - M(k).z2) + (M(k+1).c1 - M(k).c2) * h^2 / 2;
        atla = abs(M(k+1).z1 - M(k).z2) < 1.5 && abs(kenarFark) < 2;
    end
    if atla
        c = (M(k).c2 + M(k+1).c1) / 2;
        R2 = yaricap(c, max(M(k).c2s, M(k+1).c1s), olcek);
        Y(end+1) = struct('R', R2, 'kalinlik', L(k+1).CT, 'yariCap', max(yc, L(k+1).D / 2), 'ortam', sprintf('CAM %d', k+1)); %#ok<AGROW>
    else
        Y(end+1) = struct('R', R2, 'kalinlik', bosluk, 'yariCap', yc, 'ortam', 'HAVA'); %#ok<AGROW>
    end
end
end

function raporla(L, Y, olcek, olcekHata, notu, gercek)
fprintf('\n================ ÖLÇEK ================\n');
for i = 1:numel(notu), fprintf('%s\n', notu{i}); end
fprintf('Kullanılan ölçek: %.5f mm/piksel', olcek);
if isfinite(olcekHata), fprintf(' (+/- %%%.2f)', 100 * olcekHata); end
fprintf('\n\n============== MERCEKLER (mm) ==============\n');
fprintf('%3s %18s %18s %16s %16s %6s\n', 'No', 'R1', 'R2', 'Kalınlık', 'Çap', 'Gri');
for k = 1:numel(L)
    l = L(k);
    fprintf('%3d %18s %18s %16s %16s %6.2f  %s\n', l.no, yaz(l.R1, l.R1_hata), yaz(l.R2, l.R2_hata), ...
        yaz(l.CT, l.CT_hata), yaz(l.D, l.D_hata), l.gri, l.not);
end
fprintf('\n======== YÜZEY LİSTESİ (LDE sırası, mm) ========\n');
fprintf('%3s %11s %10s %10s  %s\n', 'No', 'R', 'Kalınlık', 'Yarı çap', 'Ortam');
for i = 1:numel(Y)
    fprintf('%3d %11.3f %10.3f %10.3f  %s\n', i, Y(i).R, Y(i).kalinlik, Y(i).yariCap, Y(i).ortam);
end
if ~isempty(gercek)
    fprintf('\n===== DEMO: GERÇEĞE GÖRE HATA (%%) =====\n%3s %8s %8s %8s %8s\n', 'No', 'R1', 'R2', 'Kalınlık', 'Çap');
    for k = 1:numel(L)
        g = gercek(k); l = L(k);
        fprintf('%3d %8.2f %8.2f %8.2f %8.2f\n', k, 100*(g.R1/l.R1 - 1)*-1, 100*(g.R2/l.R2 - 1)*-1, ...
            100*(l.CT/g.CT - 1), 100*(l.D/g.D - 1));
    end
end
end

function s = yaz(v, h)
if isinf(v), s = 'düz'; else, s = sprintf('%.3f +/-%.3f', v, h); end
end

function csvYaz(L, Y, klasor)
fid = fopen(fullfile(klasor, 'Mercekler.csv'), 'w');
if fid < 0, error('Mercekler.csv yazılamadı (dosya Excel''de açık olabilir).'); end
fprintf(fid, 'Mercek,R1_mm,R1_hata,R2_mm,R2_hata,Kalinlik_mm,Kalinlik_hata,Cap_mm,Cap_hata,OnYuzey_z_mm,ArkaYuzey_z_mm,BagilGri,Not\n');
for l = L
    fprintf(fid, '%d,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.4f,%.3f,%s\n', l.no, l.R1, l.R1_hata, ...
        l.R2, l.R2_hata, l.CT, l.CT_hata, l.D, l.D_hata, l.z1, l.z2, l.gri, l.not);
end
fclose(fid);
fid = fopen(fullfile(klasor, 'Yuzeyler.csv'), 'w');
if fid < 0, error('Yuzeyler.csv yazılamadı (dosya Excel''de açık olabilir).'); end
fprintf(fid, 'Yuzey,R_mm,Kalinlik_mm,YariCap_mm,Ortam\n');
for i = 1:numel(Y)
    fprintf(fid, '%d,%.4f,%.4f,%.4f,%s\n', i, Y(i).R, Y(i).kalinlik, Y(i).yariCap, Y(i).ortam);
end
fclose(fid);
end

% ==================== ÇİZİM ====================
function r = renk(k)
p = [0.20 0.47 0.85; 0.93 0.55 0.14; 0.20 0.65 0.45; 0.75 0.35 0.65; 0.55 0.45 0.80; 0.80 0.65 0.15];
r = p(mod(k - 1, size(p, 1)) + 1, :);
end

function f = kesitCiz(S, r, z, o, olcek, zBas)
f = figure('Name', 'Kesit kontrol', 'Color', 'w', 'Position', [60 60 1000 700]);
imagesc((z - zBas) * olcek, r * olcek, S); axis image; colormap(gray(256)); hold on;
for k = 1:numel(o)
    for t = 1:2
        y = o(k).yuzey(t);
        rr = linspace(o(k).rAlt, o(k).rUst, 200)';
        plot((kureModel([y.z0; y.t; y.c], rr) - zBas) * olcek, rr * olcek, '-', 'Color', renk(k), 'LineWidth', 1.5);
    end
    zo = (o(k).yuzey(1).z0 + o(k).yuzey(2).z0) / 2;
    text((zo - zBas) * olcek, 0, sprintf('%d', k), 'Color', renk(k), 'FontWeight', 'bold', ...
        'FontSize', 14, 'HorizontalAlignment', 'center');
end
xlabel('z (mm)'); ylabel('r (mm)');
title('Bulunan yüzeyler: çizgiler cam sınırıyla çakışmalı');
end

function f = modelCiz(L)
% Mercekler çeyreği kesilmiş olarak çizilir; fareyle döndürülebilir
f = figure('Name', '3D lens modeli', 'Color', 'w', 'Position', [100 100 1000 700]);
hold on;
fi = linspace(pi, 2.5 * pi, 91);                    % kesik çeyrek kameraya bakar
for k = 1:numel(L)
    l = L(k); h = l.D / 2;
    ro = linspace(0, h, 40);
    za = l.z1 + sag(l.R1, ro); zb = l.z2 + sag(l.R2, ro);
    parca = {za, ro; [za(end) zb(end)], [h h]; zb, ro}; % ön yüzey, kenar, arka yüzey
    for t = 1:3
        surf(repmat(parca{t, 1}', 1, numel(fi)), parca{t, 2}' * cos(fi), parca{t, 2}' * sin(fi), ...
            'FaceColor', renk(k), 'EdgeColor', 'none');
    end
    prf = [ro, fliplr(ro)]; prz = [za, fliplr(zb)];     % kesim yüzü
    for a = fi([1 end])
        patch(prz, prf * cos(a), prf * sin(a), renk(k), 'EdgeColor', renk(k) * 0.5);
    end
    text((l.z1 + l.z2) / 2, 0, 1.12 * h, sprintf('%d', k), 'FontWeight', 'bold', 'HorizontalAlignment', 'center');
end
dMax = max([L.D]);
plot3([-0.1 * dMax, L(end).z2 + 0.1 * dMax], [0 0], [0 0], 'k-.');
axis equal; grid on; view(-35, 22);
xlabel('z (mm)'); ylabel('x (mm)'); zlabel('y (mm)');
title('Tahmin edilen lens modeli');
camlight headlight; lighting gouraud;
rotate3d on;
end

function s = sag(R, r)
if isinf(R), s = zeros(size(r)); return; end
s = r.^2 / R ./ (1 + sqrt(max(1 - (r / R).^2, 0)));
end

function hacimCiz(V, oran, olcek, esik)
% Ham CT hacminin yarısı kesilmiş eş-yüzeyi
a = max(1, ceil(max(size(V)) / 160));
yarisi = 1:a:floor(size(V, 1) / 2);
W = double(V(yarisi, 1:a:end, 1:a:end));
if min(size(W)) < 2, return; end
W = convn(W, ones(3, 3, 3) / 27, 'same');
[X, Y, Z] = meshgrid((0:size(W, 2)-1) * a * oran(1) * olcek, (0:size(W, 1)-1) * a * oran(2) * olcek, ...
    (0:size(W, 3)-1) * a * oran(3) * olcek);
figure('Name', 'Ham CT hacmi', 'Color', 'w', 'Position', [140 140 1000 700]);
g = isosurface(X, Y, Z, W, esik);
g.vertices = g.vertices(:, [3 1 2]);                % optik eksen yatay çizilsin
patch(g, 'FaceColor', [0.65 0.72 0.80], 'EdgeColor', 'none');
k = isocaps(X, Y, Z, W, esik, 'above', 'ymax');
k.vertices = k.vertices(:, [3 1 2]);
patch(k, 'FaceColor', 'interp', 'EdgeColor', 'none');
colormap(gray(256)); axis equal; grid on; view(-35, 30);
xlabel('z (mm)'); ylabel('x (mm)'); zlabel('y (mm)'); title('Ham CT hacmi (yarı kesit)');
camlight headlight; lighting gouraud; rotate3d on;
end

% ==================== DEMO ====================
function [V, vox, tik, G] = demoObjektif()
% Eğik ve kaçık duran 4 elemanlı sentetik objektif (2-3 yapıştırılmış) + metal yuva
px = 0.15;                                          % mm
G = struct('R1', {30, 22, -18, -14}, 'R2', {-45, -18, 60, -20}, 'CT', {5, 6, 2, 2.5}, ...
           'D', {20, 16, 16, 14}, 'gri', {1000, 1050, 1450, 1150});
z1 = [4, 11, 17, 24];                               % ön yüzey konumları (mm)
ny = 180; nx = 180; nz = 210;
eks.p = [93.4, 88.2, 0]; eks.d = [0.03 -0.02 1]; eks.d = eks.d / norm(eks.d);
[X, Y, Z] = meshgrid(1:nx, 1:ny, 1:nz);
dx = X - eks.p(1); dy = Y - eks.p(2);
s = dx * eks.d(1) + dy * eks.d(2) + Z * eks.d(3);
rho = sqrt(max(dx.^2 + dy.^2 + Z.^2 - s.^2, 0)) * px;
s = s * px;
dolu = @(d) min(max(d / px + 0.5, 0), 1);           % kısmi hacim etkisi
V = zeros(ny, nx, nz);
for k = 1:numel(G)
    g = G(k);
    d1 = isaretli(s, rho, z1(k), g.R1);
    d2 = isaretli(s, rho, z1(k) + g.CT, g.R2);
    V = V + g.gri * dolu(d1) .* dolu(-d2) .* dolu(g.D / 2 - rho);
end
V = V + 3000 * dolu(rho - 10.6) .* dolu(12 - rho);  % metal yuva
g = [0.25 0.5 0.25];
V = convn(convn(convn(V, g, 'same'), g', 'same'), reshape(g, 1, 1, 3), 'same');
if exist('OCTAVE_VERSION', 'builtin'), randn('seed', 1); else, rng(1); end %#ok<RAND>
V = uint16(max(V + 100 + 40 * randn(size(V)), 0));
vox = [];
tik.eksen.p = eks.p + [2 -2 0];                     % kasıtlı hatalı eksen tıklaması
tik.eksen.d = [0.02 -0.01 1] / norm([0.02 -0.01 1]);
tik.z = (z1 + [G.CT] / 2) / px;
end

function d = isaretli(s, rho, z0, R)
% Küresel yüzeye işaretli uzaklık (sağ taraf > 0)
d = sign(R) * (abs(R) - sqrt((s - z0 - R).^2 + rho.^2));
uzak = abs(s - z0) > abs(R);                        % kürenin arka yarısı
d(uzak) = s(uzak) - z0;
end
