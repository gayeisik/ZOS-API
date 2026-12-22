"""NARCISSUS ANALIZI - GELISMIS (ZOS-API, Python)

Narcissus.zpl'in fiziksel modelini koruyan, zayif noktalari duzeltilmis surum.
Multi-config lenslerde analizi HER CONFIG ICIN ayri yapar ve tum sonuclari tek
bir A4 PDF raporda toplar (birebir surum: Narcissus_Birebir.py).

Model:
    NITD = [dedektore soguk donen pay x ghost yolunun gecirgenligi]
           x [L(T_govde) - L(T_dedektor)] / [nominal gecirgenlik x dL/dT(T_ortam)]

Orijinale gore duzeltmeler
 1. Soguk donus orani Vignetting Plot metninden okunmaz; ghost sisteminde goz
    bebegi izgarasi boyunca isin izlenerek hesaplanir (metin formatina ve
    vig_set.cfg'ye bagimlilik yok).
 2. Gecirgenlik her alan noktasi ve her isin icin polarizasyonlu izlemeyle
    (x ve y polarizasyon ortalamasi) hesaplanir; kaplamanin aciya bagliligi girer.
 3. Bant isimasi Planck fonksiyonunun sayisal integrali, dL/dT analitik turev,
    CODATA sabitleri.
 4. Her dalga boyu bir alt-bant; dalga boylari siralanir. Istege bagli dedektor
    spektral tepkisi ve atmosfer gecirgenligi.
 5. Ghost dosyalari adlarindan (GHsss000) yuzey numarasina eslenir; eksik dosya
    uyari verir, 99'dan fazla yuzey desteklenir.
 6. i/ibar birincil dalga boyunda; YNI, YNIP operandindan.
 7. Coordinate break kontrolu; FPA haritasi alan biriminde.

KISITLAR: dedektorden ortama tasarim, donel simetri, tek yansima. Tasarim
hazirligi (stop = yuzey 1, dummy/CB silme) ve ghost dosyalari kodla yapilir
(ghostKaynagi='otomatik'; ayrinti narcissus_ortak.py'nin basinda).
Arayuz: Narcissus_Arayuz.py.

CIKTI
  Her config klasorunde (tek config'te lens klasorunde):
    NarcAnalysis Results (gelismis).txt, NarcAnalysis_nitd.csv, narc_gelismis_1..6_*.png
  <lens klasoru>/NARCISSUS/Narcissus_Rapor_Gelismis.pdf   (tum configler)
"""

from __future__ import annotations

import csv
import datetime
import math
import os
import re

import numpy as np

import narcissus_ortak as nc
import zos_common as zc

# ===================== KULLANICI AYARLARI =====================
ayar = dict(
    mod='standalone',        # 'standalone': dosyayi arka planda acar | 'extension': acik OpticStudio
    dosya=r'C:\Tasarimlar\IR_lens.zmx',   # sadece 'standalone' icin
    ghostKaynagi='otomatik', # 'otomatik': tasarim hazirligi + ghost dosyalari kodla uretilir
                             # 'mevcut'  : Ghost Focus Generator ile elle uretilmis dosyalar kullanilir
    ghostKaplama='I.99',     # ghost yansitici kaplamasi (makaledeki ayar; I.99 = %1 yansitma)
    aperturCevir=False,      # True: ghost dosyalarinda yari caplar dairesel aperture cevrilir. Makro zinciri
                             # (hazirlik makrosu + GFG) bunu yapmaz; tasarimdaki aperturler aynen kalir
    kaplamaAta=None,         # kaplamasiz lens yuzeylerine atanacak kaplama (ornek 'I.99'); None = atama, uyar
    dedektorSonYuzey=0,      # dedektor tarafinin (pencere, filtre) son yuzeyi, LDE no; stop'tan sonraysa o yuzeye
                             # kadar silinir. 0 = yalnizca stop'tan onceki yuzeyler silinir
    yariCapYeniden=True,     # True (makro gibi): yari caplar isin demetinden (CA) yeniden hesaplanir, configlerin
                             # en buyugu alinir. False: tasarimdaki fixed (or. uretilebilirlik paylı) caplar korunur
    esdegerHava=True,        # silinen yuzeylerin kalinliklari t/n (esdeger hava) eklenir: odak ve WFNO korunur.
                             # False = geometrik toplam (fiziksel boy korunur, camlar silinince sistem defokus olur)
    configler=None,          # None = tum configler; ornek [1, 3] ya da 2
    govde=300.0,             # govde sicakligi [K]: sayi, config basina liste ya da 'MCE' (config'in sistem sicakligi)
    dedektor=80.0,           # dedektor sicakligi [K]: sayi ya da config basina liste
    ortam=300.0,             # ortam sicakligi [K]: sayi, liste ya da 'MCE'
    alanSayisi=21,           # alan ornek sayisi (0 .. tam alan)
    isinYogunlugu=21,        # goz bebegi izgarasi (n x n, daire icindekiler)
    tepki=None,              # dedektor tepkisi, Wavelength Data sirasiyla; ornek [0.8, 1, 1, 0.9]
    tauAtm=1.0,              # atmosfer gecirgenligi
    bant=None,               # bant sinirlari (lo, hi) [um]; None = en kucuk / en buyuk dalga boyu
    kopyalariYenile=False,   # True: ghost dosyasi olmayan configlerin kopyalarini yeniden yaz
    grafikGoster=False,      # True: her config'in 6 grafigini ekranda da ac
)

# ======================================================================================
# 1) Radyometri (ZOS-API'den bağımsız)
# ======================================================================================

H = 6.62607015e-34       # J s
C = 2.99792458e8         # m/s
KB = 1.380649e-23        # J/K
C2 = H * C / KB          # m K


def planck(lam_um: np.ndarray, T: float) -> np.ndarray:
    """Spektral ışıma L_lambda [W / (m^2 sr um)]."""
    lam = np.asarray(lam_um, dtype=float) * 1e-6
    if T <= 0:
        return np.zeros_like(lam)
    x = C2 / (lam * T)
    with np.errstate(over="ignore"):
        return 2 * H * C ** 2 / lam ** 5 / np.expm1(x) * 1e-6


def dplanck_dT(lam_um: np.ndarray, T: float) -> np.ndarray:
    """dL_lambda/dT [W / (m^2 sr um K)], analitik."""
    lam = np.asarray(lam_um, dtype=float) * 1e-6
    x = C2 / (lam * T)
    with np.errstate(over="ignore", invalid="ignore"):
        # dB/dT = B * x e^x/(e^x-1) / T  =  B * x / (1-e^-x) / T
        val = planck(lam_um, T) * x / (-np.expm1(-x)) / T
    return np.nan_to_num(val)


def band_integral(func, lo_um: float, hi_um: float, T: float, n: int = 2001) -> float:
    """[lo, hi] aralığında Simpson integrali."""
    if hi_um <= lo_um:
        return 0.0
    if n % 2 == 0:
        n += 1
    lam = np.linspace(lo_um, hi_um, n)
    y = func(lam, T)
    h = (hi_um - lo_um) / (n - 1)
    return float(h / 3 * (y[0] + y[-1] + 4 * y[1:-1:2].sum() + 2 * y[2:-1:2].sum()))


def sub_band_edges(wl_sorted: np.ndarray, band: tuple[float, float] | None = None) -> np.ndarray:
    """Her dalga boyu için alt-bant sınırları. Varsayılan dış sınırlar en küçük ve en büyük
    dalga boyu (orijinal macronun bandıyla aynı); 'band' verilirse o kullanılır."""
    wl = np.asarray(wl_sorted, dtype=float)
    lo, hi = (wl[0], wl[-1]) if band is None else band
    if len(wl) == 1:
        if band is None:
            raise ValueError("Tek dalga boyu var: --band ile bant sınırlarını verin.")
        return np.array([lo, hi])
    mids = 0.5 * (wl[1:] + wl[:-1])
    return np.concatenate([[lo], mids, [hi]])


def sub_band_radiometry(edges: np.ndarray, h_temp: float, d_temp: float, a_temp: float):
    """Her alt-bant için ΔL = L(T_h)-L(T_d) ve G = dL/dT(T_a)."""
    dL = np.array([band_integral(planck, edges[k], edges[k + 1], h_temp)
                   - band_integral(planck, edges[k], edges[k + 1], d_temp)
                   for k in range(len(edges) - 1)])
    G = np.array([band_integral(dplanck_dT, edges[k], edges[k + 1], a_temp)
                  for k in range(len(edges) - 1)])
    return dL, G


def nitd_spectral(ret: np.ndarray, t_nom: np.ndarray, dL: np.ndarray, G: np.ndarray,
                  response: np.ndarray | None = None, tau_atm: float = 1.0) -> np.ndarray:
    """
    ret   : [yüzey, dalga, alan]  ghost yolunda dedektöre soğuk dönen geçirgenlik-ağırlıklı pay
    t_nom : [dalga, alan]          nominal sistemin göz bebeği ortalamalı geçirgenliği
    dL, G : [dalga]                alt-bant ΔL ve dL/dT
    NITD[s, f] = Σ_k R_k ret[s,k,f] ΔL_k  /  (τ_atm Σ_k R_k t_nom[k,f] G_k)
    Tek dalga boyu ve şef ışın için orijinal formüle (vig x T_gh/T_nom x ΔL/G) indirgenir.
    """
    R = np.ones(len(dL)) if response is None else np.asarray(response, dtype=float)
    num = np.einsum("skf,k->sf", ret, R * dL)
    den = tau_atm * np.einsum("kf,k->f", t_nom, R * G)
    return num / den[None, :]


def references(nitd: np.ndarray):
    total = nitd.sum(axis=0)
    off_axis = total - total.min()
    on_axis = off_axis[0] - off_axis
    return total, off_axis, on_axis


def fpa_map(field_vals: np.ndarray, profile: np.ndarray, n: int = 201):
    """Radyal profilden kare FPA haritası; karenin köşegeni tam alana (field_vals[-1]) karşılık gelir."""
    rmax = field_vals[-1]
    half = rmax / math.sqrt(2)
    x = np.linspace(-half, half, n)
    X, Y = np.meshgrid(x, x)
    R = np.hypot(X, Y)
    return x, np.interp(R, field_vals, profile)


# ======================================================================================
# 2) Ghost dosyaları ve göz bebeği ızgarası
# ======================================================================================

GHOST_RE = re.compile(r"^GH(\d{3})(\d{3})\.(ZMX|ZOS)$", re.IGNORECASE)


def find_ghost_files(folder: str) -> dict[int, str]:
    """Tek yansımalı ghost dosyaları: GHsss000.zmx/.zos -> {yüzey: yol}. ZMX tercih edilir."""
    found: dict[int, str] = {}
    for name in sorted(os.listdir(folder)):
        m = GHOST_RE.match(name)
        if not m or int(m.group(2)) != 0:
            continue
        s = int(m.group(1))
        if s in found and found[s].upper().endswith(".ZMX"):
            continue
        found[s] = os.path.join(folder, name)
    return dict(sorted(found.items()))


def pupil_grid(n: int):
    """Birim daire içindeki n x n kare ızgara noktaları (eşit alan ağırlıklı)."""
    g = np.linspace(-1, 1, n)
    PX, PY = np.meshgrid(g, g)
    m = PX ** 2 + PY ** 2 <= 1 + 1e-12
    return PX[m], PY[m]


# ======================================================================================
# 3) OpticStudio ile isin izleme
# ======================================================================================


def pupil_throughput(system, Z, wave_ids, hy, px, py):
    """Her (dalga, alan) icin goz bebegi boyunca:
      frac[k,f]  : vignetting'e ugramadan gecen isin orani
      meanI[k,f] : (gecen isinlarin polarizasyonsuz yogunlugu toplami) / (gonderilen isin sayisi)"""
    nk, nf, npup = len(wave_ids), len(hy), len(px)
    rays = [(w, 0.0, h, x, y) for w in wave_ids for h in hy for x, y in zip(px, py)]
    to = nc.nsur(system)
    err, vig = nc.trace_unpol(system, Z, rays, to)
    inten = nc.trace_pol_intensity(system, Z, rays, to)
    ok = ((err == 0) & (vig == 0)).reshape(nk, nf, npup)
    intensity = inten.reshape(nk, nf, npup) * ok
    return ok.mean(axis=2), intensity.mean(axis=2)


def checks(sys0, Z):
    errors, warns = [], []
    if int(sys0.LDE.StopSurface) != 1:
        errors.append("Durak yuzeyi 1. yuzey olmali (soguk durak).")
    if int(sys0.MCE.NumberOfConfigurations) > 1:
        errors.append("Sistem tek config'e indirilmemis.")
    cb = Z.Editors.LDE.SurfaceType.CoordinateBreak
    for i in range(1, nc.nsur(sys0)):
        if sys0.LDE.GetSurfaceAt(i).Type == cb:
            warns.append("Yuzey %d coordinate break: model donel simetri varsayar, sonuclar yaklasik olur." % i)
    return errors, warns


def run_config(app, Z, sys0, h_temp, d_temp, a_temp, n_fields=21, ray_density=21, response=None, tau_atm=1.0,
               band=None, show=False, out_dir=None):
    for name, T, lo, hi in (("govde", h_temp, 150, 500), ("dedektor", d_temp, 0, 250), ("ortam", a_temp, 150, 500)):
        if not (lo <= T <= hi):
            raise nc.NarcissusHata("%s sicakligi %g K makul aralikta degil (%g-%g K)." % (name, T, lo, hi))
    errors, warns = checks(sys0, Z)
    for w in warns:
        print("Uyari:", w)
    if errors:
        raise nc.NarcissusHata(" ".join(errors))

    lens_path = str(sys0.SystemFile)
    folder = nc.lens_dir(sys0)
    out_dir = out_dir or folder
    ghosts = find_ghost_files(folder)
    if not ghosts:
        raise nc.NarcissusHata("%s klasorunde GHsss000.zmx/.zos ghost dosyasi yok." % folder)
    n_sur = nc.nsur(sys0)
    missing = sorted(set(range(2, n_sur)) - set(ghosts))
    notlar = []
    if missing:
        notlar.append("Ghost dosyasi olmayan yuzeyler: %s" % missing)
        print("Uyari:", notlar[-1])
    surfaces = list(ghosts)
    for s in surfaces:
        if not str(sys0.LDE.GetSurfaceAt(s).Coating).strip():
            print("Uyari: yuzey %d icin kaplama tanimli degil (yansitma ciplak Fresnel olur)." % s)

    # --- Dalga boylari (sirali) ve spektral tepki
    wl = np.array(nc.wavelengths(sys0))
    order = np.argsort(wl)
    wl_sorted = wl[order]
    wave_ids = [int(i) + 1 for i in order]
    if response is not None:
        response = np.asarray(response, dtype=float)
        if len(response) != len(wl):
            raise nc.NarcissusHata("tepki eleman sayisi dalga boyu sayisina esit olmali (Wavelength Data sirasiyla).")
        response = response[order]
    try:
        edges = sub_band_edges(wl_sorted, band)
    except ValueError as e:
        raise nc.NarcissusHata(str(e))
    dL, G = sub_band_radiometry(edges, h_temp, d_temp, a_temp)

    # --- Alan ve goz bebegi orneklemesi
    hy = np.linspace(0.0, 1.0, n_fields)
    flds = sys0.SystemData.Fields
    fmax = max(math.hypot(flds.GetField(i).X, flds.GetField(i).Y) for i in range(1, flds.NumberOfFields + 1))
    field_vals = hy * fmax
    ftype = zc.ad(flds.GetFieldType())
    px, py = pupil_grid(ray_density)
    print("%d ghost yuzeyi, %d dalga boyu, %d alan, %d isin/alan izlenecek."
          % (len(surfaces), len(wave_ids), n_fields, len(px)))

    # --- Nominal sistem
    frac_nom, t_nom = pupil_throughput(sys0, Z, wave_ids, hy, px, py)
    if np.any(t_nom <= 0):
        raise nc.NarcissusHata("Nominal sistemde bazi alanlarda hic isin gecmiyor.")

    # --- Ghost sistemleri
    ret = np.zeros((len(surfaces), len(wave_ids), n_fields))
    frac = np.zeros_like(ret)
    for j, s in enumerate(surfaces):
        with nc.SistemAc(app, ghosts[s]) as gs:
            frac[j], ret[j] = pupil_throughput(gs, Z, wave_ids, hy, px, py)
        print("  yuzey %d: soguk donus (merkez) = %.4f" % (s, frac[j, :, 0].mean()))

    nitd = nitd_spectral(ret, t_nom, dL, G, response, tau_atm)
    total, off_axis, on_axis = references(nitd)

    # --- Teshis: YNI (YNIP, marjinal isin) ve i/ibar (RAID, birincil dalga boyu)
    pw = nc.primary_wave(sys0)
    yni = np.array([nc.operand(sys0, Z, "YNIP", s, pw, 0, 0, 0, 1) for s in surfaces])
    i_ibar = []
    for s in surfaces:
        a_on = nc.operand(sys0, Z, "RAID", s, pw, 0, 0, 0, 1)
        a_off = nc.operand(sys0, Z, "RAID", s, pw, 0, 1, 0, 0)
        i_ibar.append(a_on / a_off if a_off != 0 else float("inf"))
    i_ibar = np.array(i_ibar)

    x, harita = fpa_map(field_vals, on_axis)
    notlar += ["Bant: %.4f - %.4f um, alt-bant sinirlari: %s" % (edges[0], edges[-1],
                                                                 ", ".join("%.3f" % e for e in edges)),
               "Atmosfer gecirgenligi: %g   Spektral tepki: %s" % (
                   tau_atm, "sabit" if response is None else ", ".join("%g" % v for v in response)),
               "Nominal gecirgenlik (merkez, dalga ort.): %.4f" % t_nom[:, 0].mean(),
               "Alan tipi: %s, maksimum alan: %g" % (ftype, fmax)]
    result = dict(surfaces=surfaces, field_vals=field_vals, field_type=ftype, field_label="Alan (%s)" % ftype,
                  hy=hy, wl=wl_sorted, edges=edges, dL=dL, G=G, t_nom=t_nom, frac_nom=frac_nom, ret=ret, frac=frac,
                  nitd=nitd, total=total, off_axis=off_axis, on_axis=on_axis, yni=yni, i_ibar=i_ibar,
                  temps=(h_temp, d_temp, a_temp), tau_atm=tau_atm, response=response, lens=lens_path,
                  fpa=(harita, (x[0], x[-1], x[0], x[-1])), notlar=notlar)
    write_outputs(result, out_dir)
    plot_all(result, show=show, save_dir=out_dir)
    return result


# ======================================================================================
# 4) Ciktilar
# ======================================================================================


def write_outputs(r, out_dir):
    h, d, a = r["temps"]
    S = r["surfaces"]
    txt = os.path.join(out_dir, "NarcAnalysis Results (gelismis).txt")
    L = ["Narcissus Analysis (gelişmiş sürüm)", "", f"File: {r['lens']}", f"Date: {datetime.datetime.now():%c}", "",
         f"Bant: {r['edges'][0]:.4f} - {r['edges'][-1]:.4f} um, alt-bant sınırları: "
         + ", ".join(f"{e:.4f}" for e in r["edges"]),
         f"Gövde / dedektör / ortam [K]: {h:g} / {d:g} / {a:g}",
         f"Atmosfer geçirgenliği: {r['tau_atm']:g}",
         f"Spektral tepki: {'sabit' if r['response'] is None else ', '.join(f'{x:g}' for x in r['response'])}",
         f"Alan tipi: {r['field_type']}, maksimum alan: {r['field_vals'][-1]:g}",
         f"Nominal geçirgenlik (merkez, dalga ort.): {r['t_nom'][:, 0].mean():.4f}", ""]
    L.append("Yüzey   YNI(paraxial)   i/ibar   maks NITD katkısı [K]   merkez soğuk dönüş   merkez etkin R")
    for j, s in enumerate(S):
        fr = r["frac"][j, :, 0].mean()
        reff = (r["ret"][j, :, 0].mean() / fr) if fr > 0 else 0.0
        L.append(f"{s:5d}   {r['yni'][j]:13.6f}   {r['i_ibar'][j]:7.3f}   {r['nitd'][j].max():21.6f}"
                 f"   {fr:18.4f}   {reff:14.6f}")
    L += ["", f"Toplam NITD (off-axis ref.) maks: {r['off_axis'].max():.6f} K",
          f"Toplam NITD (on-axis ref.) aralık: {r['on_axis'].min():.6f} .. {r['on_axis'].max():.6f} K", ""]
    with open(txt, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")

    csv_path = os.path.join(out_dir, "NarcAnalysis_nitd.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["field", "Hy"] + [f"S{s}" for s in S] + ["total", "offAxis_ref", "onAxis_ref"]
                   + [f"coldReturn_S{s}" for s in S])
        for k in range(len(r["hy"])):
            w.writerow([r["field_vals"][k], r["hy"][k]] + list(r["nitd"][:, k])
                       + [r["total"][k], r["off_axis"][k], r["on_axis"][k]] + list(r["frac"][:, :, k].mean(axis=1)))
    print(f"Sonuçlar yazıldı: {txt}\n                  {csv_path}")


def plot_all(r, show=True, save_dir=None):
    import matplotlib
    if not show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fv, nitd, S = r["field_vals"], r["nitd"], r["surfaces"]
    h, d, a = r["temps"]
    comm = f"T_gövde={h:g} K, T_dedektör={d:g} K, T_ortam={a:g} K"
    xl = f"Alan ({r['field_type']})"
    figs = []

    fig, ax = plt.subplots(figsize=(9, 6))
    for j, s in enumerate(S):
        ax.plot(fv, nitd[j], label=f"S{s}")
    ax.set(title="Yüzey NITD katkıları (off-axis ref.)\n" + comm, xlabel=xl, ylabel="NITD [K]")
    ax.legend(loc="center left", bbox_to_anchor=(1, 0.5)); ax.grid(alpha=.3)
    nc.uc_basamak(ax.yaxis)
    figs.append(("1_surface_nitd_offaxis", fig))

    on = nitd[:, :1] - nitd
    fig, ax = plt.subplots(figsize=(9, 6))
    for j, s in enumerate(S):
        ax.plot(fv, on[j], label=f"S{s}")
    ax.set(title="Yüzey NITD katkıları (on-axis ref.)\n" + comm, xlabel=xl, ylabel="NITD [K]")
    ax.legend(loc="center left", bbox_to_anchor=(1, 0.5)); ax.grid(alpha=.3)
    nc.uc_basamak(ax.yaxis)
    figs.append(("2_surface_nitd_onaxis", fig))

    fig = plt.figure(figsize=(9, 6))
    ax = fig.add_subplot(projection="3d")
    X, Y = np.meshgrid(fv, np.arange(len(S)), indexing="xy")
    ax.plot_surface(X, Y, nitd, cmap="viridis")
    ax.set(title="Yüzey NITD katkıları", xlabel=xl, ylabel="yüzey", zlabel="NITD [K]")
    ax.set_yticks(range(len(S))); ax.set_yticklabels([f"S{s}" for s in S])
    nc.uc_basamak(ax.zaxis)
    figs.append(("3_surface_nitd_3d", fig))

    fig, ax = plt.subplots(figsize=(9, 6))
    im = ax.imshow(nitd, origin="lower", aspect="auto", cmap="jet",
                   extent=(fv[0], fv[-1], -0.5, len(S) - 0.5))
    ax.set_yticks(range(len(S))); ax.set_yticklabels([f"S{s}" for s in S])
    nc.uc_basamak(fig.colorbar(im, ax=ax, label="NITD [K]").ax.yaxis)
    ax.set(title="Yüzey NITD katkıları (off-axis ref.)", xlabel=xl)
    figs.append(("4_surface_nitd_falsecolor", fig))

    fig, ax = plt.subplots(figsize=(9, 6))
    ax.plot(fv, r["off_axis"], label="off-axis ref.")
    ax.plot(fv, r["on_axis"], label="on-axis ref.")
    ax.set(title="Toplam NITD\n" + comm, xlabel=xl, ylabel="NITD [K]"); ax.legend(); ax.grid(alpha=.3)
    nc.uc_basamak(ax.yaxis)
    figs.append(("5_total_nitd", fig))

    x, m = fpa_map(fv, r["on_axis"])
    fig, ax = plt.subplots(figsize=(7, 6))
    im = ax.imshow(m, cmap="gray_r", origin="lower", extent=(x[0], x[-1], x[0], x[-1]))
    nc.uc_basamak(fig.colorbar(im, ax=ax, label="NITD [K] (on-axis ref.)").ax.yaxis)
    ax.set(title="FPA üzerinde NITD dağılımı (köşegen = tam alan)", xlabel=xl, ylabel=xl)
    figs.append(("6_fpa_nitd", fig))

    for name, f in figs:
        f.tight_layout()
        if save_dir:
            f.savefig(os.path.join(save_dir, f"narc_gelismis_{name}.png"), dpi=120)
    if show:
        plt.show()
    plt.close("all")


YONTEM = [
    "Gelişmiş sürüm: Narcissus.zpl ile aynı fiziksel model, ışın ışın ve spektral hesap.",
    "Her alan noktasında göz bebeği ızgarası boyunca ışın izlenir. Ghost sisteminde vignetting'e uğramadan "
    "dönen ışınların polarizasyonsuz yoğunlukları toplanır (soğuk dönüş x yansıtma x geçirgenlik).",
    "NITD[s,f] = sum_k R_k ret[s,k,f] dL_k / (tau_atm sum_k R_k T_nom[k,f] G_k); k = alt-bant (her dalga boyu), "
    "dL = L(T_gövde)-L(T_dedektör), G = dL/dT @ T_ortam, Planck integrali.",
    "off-axis ref.: toplam - minimum. on-axis ref.: merkez - alan. FPA haritası: radyal profil, köşegen = tam alan.",
    "Multi-config: her config için tek config'lik kopya ve o kopyadan üretilmiş ghost dosyaları kullanılır.",
]


def analiz_tanimi(app, Z, ayar):
    """narcissus_ortak.calistir icin (ad, analiz, baslik, yontem, pdf_adi)."""
    def analiz(s, h, d, a, klasor):
        return run_config(app, Z, s, h, d, a, ayar['alanSayisi'], ayar['isinYogunlugu'], ayar['tepki'],
                              ayar['tauAtm'], ayar['bant'], ayar['grafikGoster'], klasor)
    return ('Gelismis', analiz, 'NARCISSUS ANALİZİ (GELİŞMİŞ)', YONTEM, 'Narcissus_Rapor_Gelismis.pdf')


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
        nc.calistir(app, Z, TheSystem, ayar, [analiz_tanimi(app, Z, ayar)])
    finally:
        zc.kapat(app)


if __name__ == "__main__":
    main()
