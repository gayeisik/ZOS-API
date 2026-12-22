"""NARCISSUS ANALIZI - BIREBIR (ZOS-API, Python)

Zemax ornek macrosu Narcissus.zpl'in (S. H. Aslan, ASELSAN-MGEO, 2013) BIREBIR
Python cevirisi; multi-config lenslerde analizi HER CONFIG ICIN ayri yapar ve
tum sonuclari tek bir A4 PDF raporda toplar.

Algoritma, fizik sabitleri, yaklasik kara cisim formulu, dalga boyu bandinin
secimi, alan/vignetting okuma sekli, grafikler ve sonuc dosyasi orijinal
macroyla aynidir; bilerek DUZELTILMEMISTIR (duzeltilmis surum:
Narcissus_Gelismis.py). Orijinalden sonucu degistirmeyen farklar:
  * ZPL "readstring ... eoff()" dongusu yerine metin satirlari okunur.
  * Ghost dosyalari ana lense "loadlens" ile degil, ayri sistem olarak acilir.
  * Grafikler matplotlib ile cizilir.

KISITLAR (orijinal macroyla ayni, her config icin gecerli):
 1) Lens dedektorden ortama dogru tasarlanmis olmali.  2) Soguk durak 1. yuzey.
 3) Coordinate break / dummy yuzey yok.  4) Donel simetri.
 5) Tek yansimali ghost dosyalari (yuzey 2'den).
    2, 3 ve 5 kodla saglanir (ghostKaynagi='otomatik'): config basina kopyada
    stop oncesi yuzeyler, dummy ve etkisiz CB'ler silinir; ghost dosyalari
    kodla uretilir. Ayrinti narcissus_ortak.py'nin basinda.
    Arayuz: Narcissus_Arayuz.py.
 6) Dedektor spektral tepkisi sabit, atmosfer gecirgenligi 1, kaplamalar dalga
    boyundan bagimsiz, govde ve dedektor sabit sicaklikta.

CIKTI
  Her config klasorunde (tek config'te lens klasorunde):
    NarcAnalysis Results.txt, narc_1..6_*.png   (orijinal macronun ciktilari)
  <lens klasoru>/NARCISSUS/Narcissus_Rapor_Birebir.pdf   (tum configler)
"""

from __future__ import annotations

import datetime
import math
import os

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
    vigCfg=None,             # nominal lens icin Vignetting Plot ayar dosyasi (orijinaldeki 'vig_set.cfg');
                             # None: lens klasorunde / ust klasorlerde / <Zemax>/Configs'te vig_set.cfg aranir
    vigCfgGhost=None,        # ghost dosyalari icin ayar dosyasi; None: vigCfg ile ayni (makrodaki kaydedilmis
                             # varsayilan ayarin karsiligi)
    kopyalariYenile=False,   # True: ghost dosyasi olmayan configlerin kopyalarini yeniden yaz
    grafikGoster=False,      # True: her config'in 6 grafigini ekranda da ac
)

# ======================================================================================
# 1) ZOS-API'den bağımsız hesaplar (test edilebilir kısım)
# ======================================================================================

# Orijinal macrodaki sabitler (yuvarlanmış halleriyle)
H_ZPL = 6.62 * 10 ** -34
K_ZPL = 1.38 * 10 ** -23
SIGMA_ZPL = 5.67 * 10 ** -12      # W/(cm^2 K^4); oran alındığı için birim sadeleşir
C_ZPL = 3 * 10 ** 8


def _fe_will(x: float, lam_um: float, T: float, apply_corr: bool) -> float:
    """Macrodaki 'fe_will' terimi: kara cisim kesirli fonksiyonu F(0->lambda),
    serinin yalnızca ilk terimi + (lambda*T < 2500 ise) ampirik düzeltme çarpanı."""
    v = 90 / math.pi ** 4 * math.exp(-x) * (1 + x + x ** 2 / 2 + x ** 3 / 6)
    if apply_corr:
        v *= (1 + (lam_um * T - 2500) / 150000)
    return v


def band_radiance_zpl(T: float, wl_first: float, wl_last: float, T_decision: float | None = None) -> float:
    """sigma*T^4/pi * (F(wl_last) - F(wl_first)), macrodaki gibi.
    Düzeltme çarpanı yalnızca  wl_last * T_decision < 2500  ise uygulanır ve karar iki uca
    birden uygulanır. Orijinalde gövde VE dedektör terimleri için karar GÖVDE sıcaklığıyla,
    ortam terimleri için ORTAM sıcaklığıyla verilir (satır 302 ve 332)."""
    if T_decision is None:
        T_decision = T
    tot = SIGMA_ZPL * T ** 4
    if T <= 0:
        return 0.0
    x1 = H_ZPL * C_ZPL / (wl_first * 1e-6) / K_ZPL / T
    xf = H_ZPL * C_ZPL / (wl_last * 1e-6) / K_ZPL / T
    corr = (wl_last * T_decision < 2500)
    f1 = _fe_will(x1, wl_first, T, corr)
    ff = _fe_will(xf, wl_last, T, corr)
    return tot * (ff - f1) / math.pi


def narc_coefficient_zpl(h_temp: float, d_temp: float, a_temp: float,
                         wl_first: float, wl_last: float) -> float:
    """narc_coefficient = [L(T_h) - L(T_d)] / (dL/dT @ T_a), dL/dT = ileri fark, dT = 0.001 K."""
    coef1 = (band_radiance_zpl(h_temp, wl_first, wl_last, T_decision=h_temp)
             - band_radiance_zpl(d_temp, wl_first, wl_last, T_decision=h_temp))
    coef2 = (band_radiance_zpl(a_temp + 0.001, wl_first, wl_last, T_decision=a_temp)
             - band_radiance_zpl(a_temp, wl_first, wl_last, T_decision=a_temp)) / 0.001
    return coef1 / coef2


def nitd_from_data(vig: np.ndarray, trans_rel: np.ndarray, narc_coefficient: float) -> np.ndarray:
    """VEC4 = VEC2 * narc_coefficient * VEC3.  vig: [yüzey, alan], trans_rel: [yüzey]."""
    return vig * narc_coefficient * trans_rel[:, None]


def references(nitd: np.ndarray):
    """Toplam NITD ve iki referans (macrodaki 'offAxis' ve 'onAxis')."""
    total = nitd.sum(axis=0)
    off_axis = total - total.min()
    on_axis = off_axis[0] - off_axis
    return total, off_axis, on_axis


def fpa_map_zpl(on_axis: np.ndarray) -> np.ndarray:
    """Macrodaki 'NITD distribution over FPA' haritası; ZPL'in 1-tabanlı indeksleme ve
    inte() (kesme) davranışı aynen korunmuştur."""
    N = len(on_axis)
    n = int(N / math.sqrt(2))
    size = 2 * n - 1
    v = np.concatenate([[np.nan], on_axis])  # 1-tabanlı
    out = np.zeros((size, size))
    for i in range(1, size + 1):
        for j in range(1, size + 1):
            dr = math.sqrt((i - n) ** 2 + (j - n) ** 2)
            if dr == 0:
                dr = 1
            k = int(dr)
            out[i - 1, j - 1] = (v[k + 1] - v[k]) * (dr - k) + v[k]
    return out


def surface_2d_array(nitd: np.ndarray) -> np.ndarray:
    """Graph 3/4 için dizi: her yüzeyin ON-AXIS referanslı katkısı int_part kez tekrarlanır.
    Boyut: [alan, int_part*yüzey_sayısı] (orijinaldeki nitd_surf_2Darray)."""
    n_surf, n_field = nitd.shape
    int_part = int(n_field / n_surf)
    if int_part == 0:
        print("Uyarı: alan örnek sayısı ghost yüzey sayısından az; orijinal macroda 3D/2D "
              "yüzey grafiği boş kalır. Burada her yüzey için 1 satır kullanılıyor.")
        int_part = 1
    arr = np.zeros((n_field, int_part * n_surf))
    for s in range(n_surf):
        on = nitd[s, 0] - nitd[s, :]
        for k in range(int_part):
            arr[:, int_part * s + k] = on
    return arr


def parse_vignetting_zpl(text: str, field_sample: int | None = None):
    """Vignetting Plot metninden (alan, oran) çiftleri. Orijinaldeki gibi ilk 12 satır atlanır,
    her satırın 1. ve 2. kelimesi SVAL ile okunur."""
    lines = text.splitlines()[12:]
    while lines and not lines[-1].strip():
        lines.pop()
    if field_sample is None:
        field_sample = len(lines)
    fields, vig = [], []
    for k in range(field_sample):
        toks = lines[k].split() if k < len(lines) else []
        fields.append(nc.zpl_sval(toks[0]) if len(toks) > 0 else 0.0)
        vig.append(nc.zpl_sval(toks[1]) if len(toks) > 1 else 0.0)
    return np.array(fields), np.array(vig)


def is_air(material: str) -> bool:
    """SPRO(i,18)==0 (katalog camı yok) karşılığı."""
    return material.strip().upper() in ("", "AIR")


def dummy_surface_check(materials: dict[int, str], n_sur: int):
    """Orijinal döngü: i = 1 .. nsur-2. Hata varsa yüzey numarasını döndürür."""
    for i in range(1, n_sur - 1):
        m1, m2 = materials[i].strip().upper(), materials[i + 1].strip().upper()
        if is_air(m1) and m1 != "MIRROR" and is_air(m2) and m2 != "MIRROR":
            return i + 1
        if m1 == "MIRROR" and is_air(m2) and m2 != "MIRROR":
            return i + 1
    return None


def coating_warning(coating: str) -> bool:
    """Orijinal kontrol: c$ = "0" + son 3 karakter; SVAL(c$)==0 ise uyarı."""
    return nc.zpl_sval("0" + coating[-3:]) == 0


# ======================================================================================
# 2) Grafikler ve sonuç dosyası
# ======================================================================================


def plot_all(fields, nitd, off_axis, on_axis, temps, first_surface=2, show=True, save_dir=None):
    import matplotlib
    if not show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    h_temp, d_temp, a_temp = temps
    comm = (f"Housing temperature in Kelvin = {h_temp:g}\n"
            f"Ambiance temperature in Kelvin = {a_temp:g}\n"
            f"Detector temperature in Kelvin = {d_temp:g}")
    n_surf = nitd.shape[0]
    labels = [f"S{first_surface + s}" for s in range(n_surf)]
    figs = []

    # Graph 1
    fig, ax = plt.subplots(figsize=(9, 6))
    for s in range(n_surf):
        ax.plot(fields, nitd[s], label=labels[s])
    ax.set(title="Surface NITD Contributions (off-axis reference)", xlabel="Field", ylabel="NITD(K)",
           xlim=(0, fields[-1]), ylim=(0, nitd.max() + 0.0001))
    ax.legend(loc="center left", bbox_to_anchor=(1, 0.5)); ax.text(0.01, 0.98, comm, transform=ax.transAxes, va="top", fontsize=8)
    nc.uc_basamak(ax.yaxis)
    figs.append(("1_surface_nitd_offaxis", fig))

    # Graph 2
    on_surf = nitd[:, :1] - nitd
    fig, ax = plt.subplots(figsize=(9, 6))
    for s in range(n_surf):
        ax.plot(fields, on_surf[s], label=labels[s])
    ax.set(title="Surface NITD Contributions (on-axis reference)", xlabel="Field", ylabel="NITD(K)",
           xlim=(0, fields[-1]), ylim=(on_surf.min(), on_surf.max() + 0.0001))
    ax.legend(loc="center left", bbox_to_anchor=(1, 0.5)); ax.text(0.01, 0.98, comm, transform=ax.transAxes, va="top", fontsize=8)
    nc.uc_basamak(ax.yaxis)
    figs.append(("2_surface_nitd_onaxis", fig))

    # Graph 3 & 4
    arr = surface_2d_array(nitd)
    fig = plt.figure(figsize=(9, 6))
    ax = fig.add_subplot(projection="3d")
    X, Y = np.meshgrid(np.arange(arr.shape[0]), np.arange(arr.shape[1]), indexing="ij")
    ax.plot_surface(X, Y, arr, cmap="viridis")
    ax.set(title="Narcissus Analysis: Surface NITD Contributions")
    nc.uc_basamak(ax.zaxis)
    figs.append(("3_surface_nitd_3d", fig))

    fig, ax = plt.subplots(figsize=(9, 6))
    im = ax.imshow(arr.T, origin="lower", aspect="auto", cmap="jet")
    nc.uc_basamak(fig.colorbar(im, ax=ax).ax.yaxis)
    ax.set(title="Narcissus Analysis: Surface NITD Contributions",
           xlabel="Field sample", ylabel=f"Surface number increases upwards from S{first_surface} to S{first_surface + n_surf - 1}")
    figs.append(("4_surface_nitd_falsecolor", fig))

    # Graph 5
    fig, ax = plt.subplots(figsize=(9, 6))
    ax.plot(fields, off_axis, label="offAxis Ref")
    ax.plot(fields, on_axis, label="onAxis Ref")
    lo, hi = min(off_axis.min(), on_axis.min()), max(off_axis.max(), on_axis.max())
    ax.set(title="Total NITD", xlabel="Field", ylabel="NITD(K)", xlim=(0, fields[-1]), ylim=(lo, hi if hi > lo else lo + 1e-6))
    ax.legend(); ax.text(0.01, 0.98, comm, transform=ax.transAxes, va="top", fontsize=8)
    nc.uc_basamak(ax.yaxis)
    figs.append(("5_total_nitd", fig))

    # Graph 6
    m = fpa_map_zpl(on_axis)
    fig, ax = plt.subplots(figsize=(7, 6))
    im = ax.imshow(m, cmap="gray_r", vmin=on_axis.min(), vmax=on_axis.max())
    nc.uc_basamak(fig.colorbar(im, ax=ax, label="K").ax.yaxis)
    ax.set(title="Narcissus Analysis: NITD distribution over FPA")
    figs.append(("6_fpa_nitd", fig))

    for name, f in figs:
        f.tight_layout()
        if save_dir:
            f.savefig(os.path.join(save_dir, f"narc_{name}.png"), dpi=120)
    if show:
        plt.show()
    plt.close("all")


def write_results(path, file_dir, wl_first, wl_last, temps, opt_trans, fields, nitd, off_axis, on_axis,
                  vig, trans_rel, yni_lines, i_ibar, first_surface=2):
    h_temp, d_temp, a_temp = temps
    n_surf = nitd.shape[0]
    surfs = [first_surface + s for s in range(n_surf)]
    L = ["Narcissus Analysis", "", f"File: {file_dir}", f"Date: {datetime.datetime.now():%c}", "",
         f"Operating wavelength:  {wl_first:.4f} to {wl_last:.4f} um.",
         f"Housing temperature in Kelvin: {h_temp:.4f}",
         f"Ambiance temperature in Kelvin: {a_temp:.4f}",
         f"Detector temperature in Kelvin: {d_temp:.4f}",
         f"Number of cold return surfaces: {n_surf}",
         f"optical transmission: {opt_trans:.4f}", "", "", "Nitd Data", ""]
    L.append("Field          " + "".join(f"Surface {s}      " for s in surfs) + " NITD(off-axis ref.)  NITD(on-axis ref.) ")
    for f in range(len(fields)):
        L.append(f"{fields[f]:.6f}" + "".join(f"        {nitd[s, f]:.6f}" for s in range(n_surf))
                 + f"        {off_axis[f]:.6f}        {on_axis[f]:.6f}")
    L += ["", "", "Cold Return Vignetting Data", ""]
    L.append("Field          " + "".join(f"Surface {s}      " for s in surfs))
    for f in range(len(fields)):
        L.append(f"{fields[f]:.6f}" + "".join(f"        {vig[s, f]:.6f}" for s in range(n_surf)))
    L += ["", "", "Transmission Data", "", "Surface     Transmission  "]
    for s in range(n_surf):
        L.append(f"{surfs[s]}          {trans_rel[s] * opt_trans:.6f}")
    L += ["", "", "Yni Data", ""] + list(yni_lines)
    L += ["", "", "i/ibar Data", "", "Surface     i/ibar"]
    for s in range(n_surf):
        L.append(f"{surfs[s]}       {i_ibar[s]:.6f}")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")


# ======================================================================================
# 3) OpticStudio akisi (macronun sirasiyla) - tek config'lik bir sistem icin
# ======================================================================================


def run_config(app, Z, sys0, h_temp, d_temp, a_temp, vig_cfg=None, vig_cfg_ghost=None, show=False,
               cikti_klasor=None):
    n_sur = nc.nsur(sys0)

    # --- Durak ve dummy yuzey kontrolu
    if int(sys0.LDE.StopSurface) != 1:
        raise nc.NarcissusHata("stop surface must be surface 1")
    mats = {i: str(sys0.LDE.GetSurfaceAt(i).Material) for i in range(0, n_sur + 1)}
    bad = dummy_surface_check(mats, n_sur)
    if bad is not None:
        raise nc.NarcissusHata(" Error: Dummy surface detected." + str(bad))

    # --- Ghost dosyalarini say (GH0*.ZMX, yoksa GH0*.ZOS)
    file_dir = str(sys0.SystemFile)
    path = nc.lens_dir(sys0)
    cikti_klasor = cikti_klasor or path
    names = os.listdir(path)
    zmx = [n for n in names if n.upper().startswith("GH0") and n.upper().endswith(".ZMX")]
    zos = [n for n in names if n.upper().startswith("GH0") and n.upper().endswith(".ZOS")]
    if zmx:
        num_ghost, ext = len(zmx), ".zmx"
    elif zos:
        num_ghost, ext = len(zos), ".zos"
    else:
        raise nc.NarcissusHata("Error: Ghostfiles are not generated")
    print("Listing of all Zemax files in %s: %d ghost dosyasi" % (path, num_ghost))

    # --- Kaplama kontrolu (yuzey 2 .. num_ghost+1)
    for i in range(2, num_ghost + 2):
        if coating_warning(str(sys0.LDE.GetSurfaceAt(i).Coating)):
            print("Warning: Coating is not assigned to surface %d" % i)

    # --- Kullanici girdileri
    if h_temp < 200 or h_temp > 400:
        raise nc.NarcissusHata(" Error: Invalid housing temperature.")
    if d_temp < 0 or d_temp > 200:
        raise nc.NarcissusHata(" Error: Invalid detector temperature.")
    if a_temp < 200 or a_temp > 400:
        raise nc.NarcissusHata(" Error: Invalid ambiance temperature.")

    # --- Nominal gecirgenlik: POLTRACE 0,0,0,0,pwav(),4,nsur()
    pw = nc.primary_wave(sys0)
    opt_trans = nc.trace_pol_intensity(sys0, Z, [(pw, 0, 0, 0, 0)], n_sur)[0]
    if opt_trans <= 0:
        raise nc.NarcissusHata("Nominal sistemde eksen uzerindeki sef isin gecmiyor (transmission = 0).")

    # --- Nominal vignetting -> alan ornek sayisi
    VIG = Z.Analysis.AnalysisIDM.VignettingDiagramSettings
    if not vig_cfg:
        vig_cfg = nc.vig_cfg_bul(app, path)
    if not vig_cfg_ghost:
        vig_cfg_ghost = vig_cfg      # makroda ghost'lar 'Save' ile kaydedilmis varsayilan ayari kullanir
    fields0, _ = parse_vignetting_zpl(nc.analysis_text(sys0, Z, VIG, vig_cfg))
    field_sample = len(fields0)

    # --- Her ghost dosyasi
    vig = np.zeros((num_ghost, field_sample))
    trans_rel = np.zeros(num_ghost)
    fields = fields0
    for i in range(2, num_ghost + 2):
        myfile = os.path.join(path, "GH0" + "%05d" % (i * 1000) + ext)
        if not os.path.isfile(myfile):
            raise nc.NarcissusHata("Ghost dosyasi yok: %s (orijinal macro yuzey 2'den aralıksız dosya bekler)"
                                   % os.path.basename(myfile))
        with nc.SistemAc(app, myfile) as gs:
            fields, v = parse_vignetting_zpl(nc.analysis_text(gs, Z, VIG, vig_cfg_ghost), field_sample)
            vig[i - 2] = v
            t = nc.trace_pol_intensity(gs, Z, [(nc.primary_wave(gs), 0, 0, 0, 0)], nc.nsur(gs))[0]
            trans_rel[i - 2] = t / opt_trans

    # --- Narcissus katsayisi (dalga boyu: listedeki ILK ve SON)
    wl = nc.wavelengths(sys0)
    wl_first, wl_last = wl[0], wl[-1]
    coef = narc_coefficient_zpl(h_temp, d_temp, a_temp, wl_first, wl_last)

    nitd = nitd_from_data(vig, trans_rel, coef)
    total, off_axis, on_axis = references(nitd)

    # --- YNI metni (ilk 10 satir atlanir) ve i/ibar (RAID, dalga boyu 2)
    yni_txt = nc.analysis_text(sys0, Z, Z.Analysis.AnalysisIDM.YNIContributions)
    yni_lines = yni_txt.splitlines()[10:]
    i_ibar = np.zeros(num_ghost)
    for i in range(2, num_ghost + 2):
        ang_on = nc.operand(sys0, Z, "RAID", i, 2, 0, 0, 0, 1)
        ang_off = nc.operand(sys0, Z, "RAID", i, 2, 0, 1, 0, 0)
        i_ibar[i - 2] = ang_on / ang_off if ang_off != 0 else float("inf")

    res = os.path.join(cikti_klasor, "NarcAnalysis Results.txt")
    write_results(res, file_dir, wl_first, wl_last, (h_temp, d_temp, a_temp), opt_trans, fields,
                  nitd, off_axis, on_axis, vig, trans_rel, yni_lines, i_ibar)
    plot_all(fields, nitd, off_axis, on_axis, (h_temp, d_temp, a_temp), show=show, save_dir=cikti_klasor)
    print("Narcissus Analysis completed. '%s' file is created." % res)

    # PDF rapor icin ortak bicim
    n = int(len(on_axis) / math.sqrt(2))
    return dict(
        temps=(h_temp, d_temp, a_temp), field_vals=fields, field_label="Field", surfaces=list(range(2, num_ghost + 2)),
        nitd=nitd, total=total, off_axis=off_axis, on_axis=on_axis, yni=None, yni_text=yni_lines, i_ibar=i_ibar,
        fpa=(fpa_map_zpl(on_axis), (1 - n, n - 1, 1 - n, n - 1)), vig=vig, trans_rel=trans_rel, opt_trans=opt_trans,
        coef=coef,
        notlar=["Bant: %.4f - %.4f um (dalga boyu listesinin ilk ve son elemani)" % (wl_first, wl_last),
                "Nominal gecirgenlik (eksen, sef isin): %.4f   narc_coefficient: %.6f K" % (opt_trans, coef),
                "FPA haritasi eksenleri: alan ornek indeksi (orijinal macrodaki gibi)."])


YONTEM = [
    "Birebir sürüm: Narcissus.zpl ile aynı algoritma.",
    "NITD(yüzey, alan) = soğuk dönüş oranı (ghost dosyasında Vignetting Plot) x T_ghost/T_nominal "
    "(eksen üzerindeki şef ışın, POLTRACE) x [L(T_gövde) - L(T_dedektör)] / (dL/dT @ T_ortam).",
    "Bant ışıması: F(0->lambda) serisinin ilk terimi + lambda*T < 2500 için ampirik düzeltme; "
    "bant = dalga boyu listesinin ilk ve son elemanı.",
    "off-axis ref.: toplam - minimum. on-axis ref.: merkez - alan.",
    "Multi-config: her config için tek config'lik kopya ve o kopyadan üretilmiş ghost dosyaları kullanılır.",
]


def analiz_tanimi(app, Z, ayar):
    """narcissus_ortak.calistir icin (ad, analiz, baslik, yontem, pdf_adi)."""
    def analiz(s, h, d, a, klasor):
        return run_config(app, Z, s, h, d, a, ayar['vigCfg'], ayar['vigCfgGhost'], ayar['grafikGoster'], klasor)
    return ('Birebir', analiz, 'NARCISSUS ANALİZİ (BİREBİR)', YONTEM, 'Narcissus_Rapor_Birebir.pdf')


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
