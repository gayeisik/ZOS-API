"""GHOST VE TOZ ANALIZI (ZOS-API, Python)

Sahneden dedektore giden isikta iki kacak isik kaynagini inceler; multi-config
lenslerde her config icin ayri yapar ve tum sonuclari tek A4 PDF raporda toplar.
Lens dosyasina dokunmaz. Arayuz: Ghost_Toz_Arayuz.py.

1) GHOST (cift yansima, double bounce)
   Sahneden gelen isik Sj'de yansiyip geri doner, Si'de (i < j) tekrar yansiyip
   dedektore ulasir. Her (i, j) cifti icin eksen uzerindeki paraksiyel marjinal
   isin ghost yolunda izlenir (Ghost Focus Generator'in raporu gibi):
     * ghost odaginin dedektore uzakligi,
     * ghost lekesinin dedektordeki capi,
     * nokta kaynak orani: ghost'un bir pikseldeki isinimi / kaynagin goruntusunun
       pikseldeki isinimi  ~  R_i R_j x min(1, piksel alani / ghost leke alani),
     * yaygin sahne orani: R_i R_j (ghost'un sahneden topladigi isik / sinyal),
     * yari caplarla kesilme: yol boyunca |y| / yari cap en buyugu > 1 ise ghost
       kismen kesilir; orana 1 / (|y|/yari cap)^2 carpani uygulanir (kaba tahmin).
   Yansima: tum cam-hava yuzeylerinde ayni R (GFG gibi); istenirse dedektor
   yuzeyi de R_det ile yansitici sayilir (dedektor-lens ghost'lari).
   Paraksiyel hesap: konik/asferik terimler ve alan disi ghost'lar yoktur; hizli
   tarama icindir (GFG ile ayni yaklasim).

2) TOZ
   Bir yuzeydeki toz tanesi, o yuzeyden gecen isik demetinin (ayak izi) bir
   kismini keser. Dedektorde bir golge olur:
     * kontrast  ~  (toz capi / ayak izi capi)^2  (opak toz, en kotu alan),
     * golgenin dedektordeki capi  ~  ayak izi capi / |m|,
       m = d(bas isin yuksekligi, yuzeyde) / d(dedektordeki yukseklik),
     * esik kontrasti verecek en buyuk toz:  ayak izi capi x sqrt(esik).
   Dedektore yakin yuzeylerde (pencere, filtre, son mercek) ayak izi kucuk oldugu
   icin toz gorunur; goz bebegine yakin yuzeylerde golge tum goruntuye yayilir.
   Ayak izleri gercek isin izlemeyle (goz bebegi izgarasi, birkac alan) bulunur;
   yalnizca dedektore ulasan isinlar sayilir.
   Kizilotesinde opak toz kendi sicakliginda isima yapar: sahneyle ayni
   sicakliktaysa golge zayiflar. Kontrast burada geometrik orandir (en kotu durum).

TASARIM YONU
  'duz' : obje = sahne (sonsuz), goruntu = dedektor.
  'ters': obje = dedektor, yuzey 1 = soguk durak (Narcissus icin kullanilan tasarim).
          Ghost hesabinda yuzey listesi ters cevrilir, sahne sonsuzda kabul edilir.
  'otomatik': obje sonluysa ters, sonsuzsa duz.

CIKTI
  <lens klasoru>/GHOST_TOZ/Ghost_Toz_Rapor.pdf
  <lens klasoru>/GHOST_TOZ/Config_c_ghost.csv, Config_c_toz.csv
"""

from __future__ import annotations

import csv
import math
import os

import numpy as np

import narcissus_ortak as nc
import zos_common as zc

# ===================== KULLANICI AYARLARI =====================
ayar = dict(
    mod='standalone',          # 'standalone' ya da 'extension'
    dosya=r'C:\Lensler\lens.zmx',
    configler=None,            # None = tum configler; ornek [1, 3]
    tasarimYonu='otomatik',    # 'otomatik' | 'duz' | 'ters'
    ghost=True,
    toz=True,
    R=0.01,                    # cam-hava yuzeylerinin yansimasi (I.99 kaplama = 0.01)
    Rdet=0.0,                  # dedektor yuzeyinin yansimasi (0 = dedektor-lens ghost'lari yok)
    piksel_um=15.0,            # piksel araligi [um]
    ghostListe=30,             # raporda listelenecek en kotu ghost sayisi
    alanSayisi=5,              # toz: alan ornek sayisi (eksen .. tam alan, >= 3)
    isinYogunlugu=15,          # toz: goz bebegi izgarasi (n x n)
    tozlar_um=(10, 25, 50, 100),   # toz capi [um]
    tozEsik=0.01,              # gorunurluk esigi (kontrast, 0.01 = %1)
)
# ===============================================================

CIKTI = 'GHOST_TOZ'
BIRIM_MM = {'Millimeters': 1.0, 'Centimeters': 10.0, 'Inches': 25.4, 'Meters': 1000.0}


# =============================================================================
# 1) PARAKSIYEL GHOST HESABI (OpticStudio gerektirmez)
# =============================================================================
def egrilik(r):
    r = float(r)
    return 0.0 if (not math.isfinite(r) or abs(r) < 1e-12 or abs(r) > 1e12) else 1.0 / r


def eleman_listesi(R, T, N, SD, ters):
    """LDE dizilerinden (0..goruntu) sahneden dedektore siralanmis yuzey listesi.
    R yaricap, T kalinlik, N kirilma indisi (yuzeyden sonraki ortam), SD yari cap.
    Her eleman: c, nb (onceki ortam), na (sonraki ortam), t (sonraki elemana ya da
    dedektore uzaklik), sd, lbl (LDE yuzey no)."""
    n_img = len(R) - 1
    E = []
    if not ters:
        for s in range(1, n_img):
            E.append(dict(c=egrilik(R[s]), nb=N[s - 1], na=N[s], t=float(T[s]), sd=float(SD[s]), lbl=s))
    else:
        for s in range(n_img - 1, 0, -1):
            E.append(dict(c=-egrilik(R[s]), nb=N[s], na=N[s - 1], t=float(T[s - 1]), sd=float(SD[s]), lbl=s))
    return E


def _kir(st, e, nb, na):
    y, s, d, n = st
    if abs(na - nb) > 1e-12:
        s = (nb * s - y * (na - nb) * e['c']) / na
    return [y, s, d, na]


def _yansit(st, c):
    y, s, d, n = st
    return [y, -s - 2.0 * y * c, -d, n]


def _git(st, t):
    y, s, d, n = st
    return [y + s * d * t, s, d, n]


def baslangic(E, obje_t=None):
    """Eksen uzerindeki marjinal isin, ilk yuzeyde. obje_t None: sahne sonsuzda."""
    if obje_t is None or not math.isfinite(obje_t) or abs(obje_t) > 1e9:
        return [1.0, 0.0, 1, E[0]['nb']]
    return [float(obje_t), 1.0, 1, E[0]['nb']]


def nominal_iz(E, st0):
    """Duz yol. Donen: (her elemandaki y, dedektordeki durum)."""
    st, ys = list(st0), []
    for e in E:
        ys.append(st[0])
        st = _kir(st, e, e['nb'], e['na'])
        st = _git(st, e['t'])
    return ys, st


def ghost_iz(E, i, j, st0):
    """Si'de (i < j, 0 tabanli) ve Sj'de yansiyan ghost. j == len(E): dedektor yuzeyi.
    Donen: (dedektordeki durum, yol boyunca [(eleman, y)])."""
    st, iz = list(st0), []
    M = len(E)
    for k in range(j):
        iz.append((k, st[0]))
        st = _kir(st, E[k], E[k]['nb'], E[k]['na'])
        st = _git(st, E[k]['t'])
    st = _yansit(st, E[j]['c'] if j < M else 0.0)
    if j < M:
        iz.append((j, st[0]))
    for k in range(j - 1, i, -1):                       # geri: Sj-1 .. Si+1
        st = _git(st, E[k]['t'])
        iz.append((k, st[0]))
        st = _kir(st, E[k], E[k]['na'], E[k]['nb'])
    st = _git(st, E[i]['t'])
    iz.append((i, st[0]))
    st = _yansit(st, E[i]['c'])
    st = _git(st, E[i]['t'])
    for k in range(i + 1, M):                           # tekrar ileri: Si+1 .. dedektor
        iz.append((k, st[0]))
        st = _kir(st, E[k], E[k]['nb'], E[k]['na'])
        st = _git(st, E[k]['t'])
    return st, iz


def ghost_analizi(E, stop_lbl, R=0.01, Rdet=0.0, piksel=0.015, obje_t=None):
    """Tum cift yansima ghost'lari. piksel: lens biriminde piksel araligi.
    Donen: (ghost listesi (nokta kaynak oranina gore azalan), nominal bilgisi)."""
    if not E:
        raise nc.NarcissusHata('Yuzey yok.')
    st0 = baslangic(E, obje_t)
    ys, st_det = nominal_iz(E, st0)
    k_stop = next((k for k, e in enumerate(E) if e['lbl'] == stop_lbl), None)
    if k_stop is None or abs(ys[k_stop]) < 1e-15 or E[k_stop]['sd'] <= 0:
        raise nc.NarcissusHata('Durak yuzeyinde marjinal isin yuksekligi bulunamadi.')
    olcek = E[k_stop]['sd'] / abs(ys[k_stop])
    nom = dict(olcek=olcek, odak_hatasi=(-st_det[0] / st_det[1]) if abs(st_det[1]) > 1e-15 else float('nan'),
               leke=2 * abs(st_det[0]) * olcek,
               fsayi=1.0 / (2 * abs(st_det[1] * olcek)) if abs(st_det[1]) > 1e-15 else float('inf'))
    Rk = [R if abs(e['na'] - e['nb']) > 1e-6 else 0.0 for e in E] + [Rdet]
    M = len(E)
    sonuc = []
    for j in range(1, M + 1):
        if Rk[j] <= 0:
            continue
        for i in range(j):
            if Rk[i] <= 0:
                continue
            st, iz = ghost_iz(E, i, j, st0)
            y, s = st[0] * olcek, st[1] * olcek
            D = 2 * abs(y)
            odak = -y / s if abs(s) > 1e-15 else float('inf')
            oran = max(abs(yy * olcek) / E[k]['sd'] for k, yy in iz if E[k]['sd'] > 0) if iz else 0.0
            kes = min(1.0, 1.0 / oran ** 2) if oran > 0 else 1.0
            alan = math.pi * D * D / 4
            nokta = Rk[i] * Rk[j] * min(1.0, piksel * piksel / alan if alan > 0 else 1.0) * kes
            sonuc.append(dict(i=E[i]['lbl'], j=(E[j]['lbl'] if j < M else 'DED'), odak=odak, leke=D,
                              nokta=nokta, yaygin=Rk[i] * Rk[j] * kes, kesilme=oran, ii=i, jj=j))
    sonuc.sort(key=lambda g: -g['nokta'])
    return sonuc, nom


# =============================================================================
# 2) TOZ METRIKLERI (OpticStudio gerektirmez)
# =============================================================================
def toz_metrikleri(D, m, toz_lu, piksel, esik):
    """D: [alan] ayak izi capi (alan esdeger), m: [alan] d(y_bas)/d(y_ded),
    toz_lu: toz caplari (lens birimi), piksel (lens birimi).
    Donen: en kotu alan icin sozluk."""
    D = np.asarray(D, float)
    m = np.asarray(m, float)
    gecerli = np.isfinite(D) & (D > 0)
    if not gecerli.any():
        return None
    k = int(np.argmin(np.where(gecerli, D, np.inf)))
    Dm = D[k]
    golge = Dm / abs(m[k]) if abs(m[k]) > 1e-9 else float('inf')
    return dict(D=Dm, alan=k, m=m[k], golge_piksel=golge / piksel,
                kontrast=[min(1.0, (d / Dm) ** 2) for d in toz_lu], izin=Dm * math.sqrt(esik))


def izgara(n):
    v = np.linspace(-1, 1, n)
    px, py = np.meshgrid(v, v)
    k = px ** 2 + py ** 2 <= 1.0 + 1e-12
    return px[k], py[k]


# =============================================================================
# 3) OPTICSTUDIO
# =============================================================================
def lde_oku(s, Z):
    LDE = s.LDE
    n_img = nc.nsur(s)
    w = nc.primary_wave(s)
    cb = Z.Editors.LDE.SurfaceType.CoordinateBreak
    R, T, N, SD, notlar = [], [], [], [], []
    for k in range(n_img + 1):
        srf = LDE.GetSurfaceAt(k)
        if k > 0 and (srf.Type == cb or nc._tilt_decenter_var(srf)):
            raise nc.NarcissusHata('Yuzey %d: coordinate break / tilt / decenter. Analiz donel simetrik sistem icindir.' % k)
        if nc._ayna(srf.Material):
            raise nc.NarcissusHata('Yuzey %d ayna: analiz kirici sistemler icindir.' % k)
        tip = str(srf.TypeName).upper().replace(' ', '')
        if k > 0 and any(a in tip for a in nc.ASIMETRIK_TIPLER):
            notlar.append('Uyari: yuzey %d tipi "%s"; paraksiyel hesapta yalnizca temel egrilik kullanildi.'
                          % (k, srf.TypeName))
        R.append(float(srf.Radius))
        T.append(float(srf.Thickness))
        SD.append(float(srf.SemiDiameter))
        N.append(float(nc.operand(s, Z, 'INDX', k, w)))
    try:
        birim = zc.ad(s.SystemData.Units.LensUnits)
    except Exception:
        birim = 'Millimeters'
    return dict(R=R, T=T, N=N, SD=SD, stop=int(LDE.StopSurface), n_img=n_img, w=w, notlar=notlar,
                birim=birim, mm=BIRIM_MM.get(birim, 1.0))


def yon_bul(ayar_yon, t0):
    if ayar_yon in ('duz', 'ters'):
        return ayar_yon == 'ters'
    return math.isfinite(t0) and abs(t0) < 1e9


def toz_analizi(s, Z, d, ters, n_alan, n_isin, tozlar_um, piksel_um, esik):
    """Gercek isin izleme ile yuzey basina ayak izi ve toz metrikleri."""
    n_img, w = d['n_img'], d['w']
    um = 1e-3 / d['mm']                                  # 1 um, lens biriminde
    flds = s.SystemData.Fields
    rmax = max(math.hypot(flds.GetField(i).X, flds.GetField(i).Y) for i in range(1, flds.NumberOfFields + 1))
    hy = np.linspace(0.0, 1.0, max(3, int(n_alan)))
    px, py = izgara(int(n_isin))
    yuzeyler = [k for k in range(1, n_img) if abs(d['N'][k] - d['N'][k - 1]) > 1e-6]
    if ters:
        ft = zc.ad(flds.GetFieldType())
        if 'Angle' in ft:
            raise nc.NarcissusHata('Ters tasarimda alan tipi obje yuksekligi olmali (simdiki: %s).' % ft)
        y_ded = hy * rmax
    else:
        y_ded = np.zeros(len(hy))
    D = np.full((len(yuzeyler), len(hy)), np.nan)
    yb = np.zeros((len(yuzeyler), len(hy)))
    for a, h in enumerate(hy):
        isin = [(w, 0.0, h, 0.0, 0.0)] + [(w, 0.0, h, x, y) for x, y in zip(px, py)]
        err, vig, x, y = nc.trace_xy(s, Z, isin, n_img)
        if not ters:
            y_ded[a] = y[0]
        gecer = (err == 0) & (vig == 0)
        gecer[0] = False
        if gecer.sum() < 3:
            continue
        for b, k in enumerate(yuzeyler):
            e2, v2, xk, ykk = nc.trace_xy(s, Z, isin, k)
            yb[b, a] = ykk[0]
            g = gecer & (e2 == 0)
            if g.sum() < 3:
                continue
            dx, dy = np.ptp(xk[g]), np.ptp(ykk[g])
            D[b, a] = math.sqrt(dx * dy) if dx > 0 and dy > 0 else max(dx, dy)
    satirlar = []
    for b, k in enumerate(yuzeyler):
        m = np.gradient(yb[b], y_ded) if np.ptp(y_ded) > 0 else np.zeros(len(hy))
        mt = toz_metrikleri(D[b], m, [t * um for t in tozlar_um], piksel_um * um, esik)
        if mt is None:
            continue
        mt.update(lbl=k, D_alan=D[b].tolist(), alan_y=float(y_ded[mt['alan']]))
        satirlar.append(mt)
    return dict(satirlar=satirlar, y_ded=y_ded.tolist(), um=um)


def analiz_config(s, Z, ayar, yaz=print):
    d = lde_oku(s, Z)
    t0 = d['T'][0]
    ters = yon_bul(ayar['tasarimYonu'], t0)
    r = dict(ters=ters, birim=d['birim'], mm=d['mm'], notlar=list(d['notlar']), ghostlar=[], nom=None, toz=None)
    yaz('  Tasarim yonu: %s, lens birimi: %s, %d yuzey' % ('ters (obje = dedektor)' if ters else 'duz', d['birim'],
                                                          d['n_img'] + 1))
    piksel_lu = ayar['piksel_um'] * 1e-3 / d['mm']
    if ayar.get('ghost', True):
        E = eleman_listesi(d['R'], d['T'], d['N'], d['SD'], ters)
        stop = 1 if ters else d['stop']
        r['ghostlar'], r['nom'] = ghost_analizi(E, stop, ayar['R'], ayar['Rdet'], piksel_lu,
                                                None if ters else t0)
        nom = r['nom']
        if abs(nom['odak_hatasi']) > 0.05 * max(abs(e['t']) for e in E[-1:]) + 1e-3:
            r['notlar'].append('Uyari: paraksiyel nominal odak dedektorden %.4g uzakta (ters tasarimda goruntu '
                               'sonsuzda degilse ghost konumlari kayar).' % nom['odak_hatasi'])
        yaz('  %d ghost cifti; en kotusu S%s-S%s, nokta kaynak orani %.2e'
            % (len(r['ghostlar']), r['ghostlar'][0]['i'] if r['ghostlar'] else '-',
               r['ghostlar'][0]['j'] if r['ghostlar'] else '-', r['ghostlar'][0]['nokta'] if r['ghostlar'] else 0))
    if ayar.get('toz', True):
        r['toz'] = toz_analizi(s, Z, d, ters, ayar['alanSayisi'], ayar['isinYogunlugu'], ayar['tozlar_um'],
                               ayar['piksel_um'], ayar['tozEsik'])
        yaz('  Toz: %d yuzey' % len(r['toz']['satirlar']))
    return r


# =============================================================================
# 4) CIKTILAR
# =============================================================================
def _sn(lbl):
    return 'Ded.' if lbl == 'DED' else 'S%s' % lbl


def csv_yaz(r, klasor, c, ayar):
    mm = r['mm']
    if r['ghostlar']:
        with open(os.path.join(klasor, 'Config_%d_ghost.csv' % c), 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f, delimiter=';')
            w.writerow(['Si', 'Sj', 'odak_dedektore_mm', 'leke_capi_mm', 'nokta_orani', 'yaygin_orani', 'kesilme'])
            for g in r['ghostlar']:
                w.writerow([g['i'], g['j'], '%.4f' % (g['odak'] * mm), '%.4f' % (g['leke'] * mm),
                            '%.3e' % g['nokta'], '%.3e' % g['yaygin'], '%.3f' % g['kesilme']])
    if r['toz']:
        with open(os.path.join(klasor, 'Config_%d_toz.csv' % c), 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f, delimiter=';')
            w.writerow(['yuzey', 'ayak_izi_mm', 'golge_piksel', 'izin_verilen_toz_um']
                       + ['kontrast_%gum' % t for t in ayar['tozlar_um']])
            for t in r['toz']['satirlar']:
                w.writerow([t['lbl'], '%.4f' % (t['D'] * mm), '%.1f' % t['golge_piksel'],
                            '%.1f' % (t['izin'] / r['toz']['um'])] + ['%.4g' % k for k in t['kontrast']])


def rapor_yaz(sonuclar, pdf_yol, lens_yol, ayar, hatalar=()):
    sayfalar = []
    ozet = ['Lens: %s' % lens_yol, 'Tarih: %s' % zc.simdi(),
            'Analiz edilen configler: %s' % (', '.join(str(r['config']) for r in sonuclar) or '-')]
    for c, m in hatalar:
        ozet.append('Config %s HATA: %s' % (c, m))
    ozet += ['', 'Ayarlar: R = %g, R_dedektor = %g, piksel %g um, toz esigi %%%g, toz caplari %s um'
             % (ayar['R'], ayar['Rdet'], ayar['piksel_um'], 100 * ayar['tozEsik'],
                ', '.join('%g' % t for t in ayar['tozlar_um'])), '']
    ozet += ['Config  yon   en kotu ghost   odak [mm]  leke [mm]  nokta orani   |  en hassas toz yuzeyi  izin [um]',
             '-' * 100]
    for r in sonuclar:
        g = r['ghostlar'][0] if r['ghostlar'] else None
        t = min(r['toz']['satirlar'], key=lambda x: x['izin']) if r['toz'] and r['toz']['satirlar'] else None
        ozet.append('%6d  %-5s %-14s %10s %10s %12s   |  %-20s %9s' % (
            r['config'], 'ters' if r['ters'] else 'duz',
            ('%s-%s' % (_sn(g['i']), _sn(g['j']))) if g else '-',
            ('%.3f' % (g['odak'] * r['mm'])) if g else '-', ('%.3f' % (g['leke'] * r['mm'])) if g else '-',
            ('%.2e' % g['nokta']) if g else '-',
            _sn(t['lbl']) if t else '-', ('%.0f' % (t['izin'] / r['toz']['um'])) if t else '-'))
    ozet += ['', 'YÖNTEM', '',
             'Ghost: cift yansima (Sj sonra Si, i < j), eksen uzerinde paraksiyel marjinal isin. Nokta orani = '
             'R_i R_j x min(1, piksel alani / ghost leke alani) x kesilme carpani: parlak bir nokta kaynagin '
             'ghost\'unun pikseldeki isinimi / kaynagin kendi goruntusunun pikseldeki isinimi. Yaygin oran = '
             'R_i R_j x kesilme: duzgun sahnede ghost / sinyal. Odak: ghost odaginin dedektore uzakligi '
             '(eksi = dedektorden once). Konik/asferik terimler ve alan disi ghost\'lar hesapta yok.',
             'Toz: opak toz tanesinin kestigi demet payi = (toz capi / ayak izi capi)^2, en kotu alan. Ayak izi '
             'gercek isin izlemeyle (dedektore ulasan isinlar, alan esdeger cap). Golge capi = ayak izi / |m|, '
             'm = d(bas isin yuksekligi) / d(dedektordeki yukseklik). Izin verilen toz = ayak izi x sqrt(esik). '
             'Kizilotesinde toz sahneyle ayni sicakliktaysa golge zayiflar; burada geometrik (en kotu) deger.']
    sayfalar.append(zc.text_page('GHOST VE TOZ ANALİZİ - ÖZET', ozet, yazi_tipi='Courier New', punto=8))

    for r in sonuclar:
        c, mm = r['config'], r['mm']
        G = r['ghostlar']
        if G:
            def isi(ax, G=G):
                ii = sorted(set(g['i'] for g in G), key=lambda v: next(g['ii'] for g in G if g['i'] == v))
                jj = sorted(set(g['j'] for g in G), key=lambda v: next(g['jj'] for g in G if g['j'] == v))
                A = np.full((len(jj), len(ii)), np.nan)
                for g in G:
                    A[jj.index(g['j']), ii.index(g['i'])] = math.log10(max(g['nokta'], 1e-12))
                im = ax.imshow(A, cmap='magma', origin='lower', aspect='auto')
                ax.figure.colorbar(im, ax=ax, label='log10(nokta orani)')
                ax.set_xticks(range(len(ii)))
                ax.set_xticklabels([_sn(v) for v in ii], fontsize=7)
                ax.set_yticks(range(len(jj)))
                ax.set_yticklabels([_sn(v) for v in jj], fontsize=7)
                ax.set_xlabel('ikinci yansima Si', fontsize=9)
                ax.set_ylabel('ilk yansima Sj', fontsize=9)
                ax.set_title('Ghost haritasi (nokta kaynak orani)', fontsize=10)
                ax.grid(False)

            def bar(ax, G=G):
                ilk = G[:min(15, len(G))]
                x = np.arange(len(ilk))
                ax.bar(x, [g['nokta'] for g in ilk], color=zc.lines(1)[0], label='nokta orani')
                ax.bar(x, [g['yaygin'] for g in ilk], color='none', edgecolor='k', label='yaygin oran')
                ax.set_yscale('log')
                ax.set_xticks(x)
                ax.set_xticklabels(['%s-%s' % (_sn(g['i']), _sn(g['j'])) for g in ilk], rotation=60, fontsize=7)
                ax.set_title('En kotu ghost\'lar', fontsize=10)
            sayfalar.append(nc._iki_grafik('CONFIG %d - GHOST' % c, isi, bar))
            tab = ['Tasarim yonu: %s. Nominal paraksiyel F/# %.2f, nominal odak hatasi %.4f mm.'
                   % ('ters' if r['ters'] else 'duz', r['nom']['fsayi'], r['nom']['odak_hatasi'] * mm)]
            tab += list(r['notlar'])
            tab += ['', ' Sj   Si   odak [mm]   leke [mm]   nokta orani   yaygin oran   kesilme', '-' * 72]
            for g in G[:int(ayar['ghostListe'])]:
                tab.append('%4s %4s %11.3f %11.3f %13.2e %13.2e %9.2f%s' % (
                    _sn(g['j']), _sn(g['i']), g['odak'] * mm, g['leke'] * mm, g['nokta'], g['yaygin'],
                    g['kesilme'], '  kesilir' if g['kesilme'] > 1 else ''))
            if len(G) > int(ayar['ghostListe']):
                tab.append('... (%d ghost daha; tamami CSV dosyasinda)' % (len(G) - int(ayar['ghostListe'])))
            sayfalar.append(zc.text_page('CONFIG %d - GHOST TABLOSU' % c, tab, yazi_tipi='Courier New', punto=8))
        T = r['toz']['satirlar'] if r['toz'] else []
        if T:
            um = r['toz']['um']

            def ayak(ax, T=T):
                x = np.arange(len(T))
                ax.bar(x, [t['D'] * mm for t in T], color=zc.lines(2)[1])
                ax.set_xticks(x)
                ax.set_xticklabels([_sn(t['lbl']) for t in T], fontsize=7)
                ax.set_ylabel('mm', fontsize=9)
                ax.set_title('Ayak izi capi (en kucuk, alan esdeger)', fontsize=10)

            def izin(ax, T=T):
                x = np.arange(len(T))
                ax.bar(x, [t['izin'] / um for t in T], color=zc.lines(3)[2])
                ax.set_yscale('log')
                ax.set_xticks(x)
                ax.set_xticklabels([_sn(t['lbl']) for t in T], fontsize=7)
                ax.set_ylabel('um', fontsize=9)
                ax.set_title('Izin verilen en buyuk toz (kontrast %%%g)' % (100 * ayar['tozEsik']), fontsize=10)
            sayfalar.append(nc._iki_grafik('CONFIG %d - TOZ' % c, ayak, izin))
            bas = 'Yuzey  ayak izi [mm]  golge [piksel]  izin [um]  ' + '  '.join(
                '%7s' % ('%gum' % t) for t in ayar['tozlar_um'])
            tab = ['Kontrast (%) her toz capi icin; en kotu alan.', '', bas, '-' * len(bas)]
            for t in T:
                golge = ('%14.1f' % t['golge_piksel']) if math.isfinite(t['golge_piksel']) else '%14s' % 'tum alan'
                tab.append('%-6s %13.3f %s %10.0f  %s' % (_sn(t['lbl']), t['D'] * mm, golge, t['izin'] / um,
                                                          '  '.join('%7.3f' % (100 * k) for k in t['kontrast'])))
            sayfalar.append(zc.text_page('CONFIG %d - TOZ TABLOSU' % c, tab, yazi_tipi='Courier New', punto=8))
    ust = 'GHOST VE TOZ ANALİZİ  |  %s' % os.path.basename(lens_yol)
    return zc.pdf_yaz(sayfalar, pdf_yol, ust)


def calistir(app, Z, TheSystem, ayar, yaz=print):
    nominal = str(TheSystem.SystemFile)
    if not nominal or not os.path.isfile(nominal):
        zc.hata_cik('Lens dosyasi kayitli degil. Once dosyayi kaydedin.')
    klasor = zc.klasor_olustur(os.path.join(os.path.dirname(nominal), CIKTI))
    sonuclar, hatalar = [], []
    with nc.SistemAc(app, nominal) as s:
        n_cfg = int(s.MCE.NumberOfConfigurations)
        configler = nc.config_listesi(n_cfg, ayar['configler'])
        yaz('Lens: %s  (%d config, analiz edilecek: %s)' % (nominal, n_cfg, configler))
        for c in configler:
            yaz('\n===== Config %d / %d =====' % (c, n_cfg))
            try:
                s.MCE.SetCurrentConfiguration(c)
                r = analiz_config(s, Z, ayar, yaz)
            except nc.NarcissusHata as e:
                yaz('Config %d atlandi: %s' % (c, e))
                hatalar.append((c, str(e)))
                continue
            r['config'] = c
            csv_yaz(r, klasor, c, ayar)
            sonuclar.append(r)
    if not sonuclar:
        yaz('Analiz edilen config yok; PDF yazilmadi.')
        return None
    pdf = rapor_yaz(sonuclar, os.path.join(klasor, 'Ghost_Toz_Rapor.pdf'), nominal, ayar, hatalar)
    yaz('\nRapor: %s' % pdf)
    return pdf


def main():
    zc.stil_ayarla()
    app = zc.baglan(ayar['mod'], deneme_sayisi=3 if ayar['mod'] == 'extension' else 1)
    Z = zc.ZOSAPI
    try:
        TheSystem = app.PrimarySystem
        if ayar['mod'] == 'standalone':
            yol = ayar['dosya'].replace('"', '').strip()
            if not TheSystem.LoadFile(yol, False):
                zc.hata_cik('Dosya acilamadi: %s' % yol)
        calistir(app, Z, TheSystem, ayar)
    finally:
        zc.kapat(app)


if __name__ == "__main__":
    main()
