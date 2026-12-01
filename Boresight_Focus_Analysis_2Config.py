# -*- coding: utf-8 -*-
"""
BORESIGHT ANALİZİ – İKİ KONFİGÜRASYONLU MC DOSYALARI (ZOS-API, Python)
======================================================================

NE YAPAR
  Sistem sonsuz odaktan yakın odağa geçtiğinde on-axis boresight'ın dedektörde
  kaç PİKSEL kaydığını her Monte Carlo (MC) dosyası için hesaplar.

  MATLAB kodundan (Boresight_Focus_Analysis.m) farkı: MC dosyaları İKİ
  konfigürasyonludur ve yakın odak dosyanın içindedir. Tolerans analizi,
  kompanzatöre yalnızca yakın odak konfigürasyonunda EK decenter/tilt verir
  (MCE'de PRAM satırları + TDE'de TMCO). Böylece lens yakın odağa sürülünce
  mekanizmanın (boşluk, oynaklık) getirdiği ek hata da sonuca girer.

MC DOSYALARINDA BEKLENEN DÜZEN (tolerans dosyasından gelir)
  - Afokal mod, iki konfigürasyon: sonsuz odak ve yakın odak.
  - MCE:
      IGNR  <yakın odak paraxial yüzeyi>   sonsuz = 1, yakın = 0
      THIC  <kompanzatör yüzeyi>          sonsuz = T0 (kompanze), yakın = T0 + Δkomp (pickup)
      PRAM  <CB yüzeyi> 1..4              decenter X/Y, tilt X/Y; sonsuz = 0, yakın = ek hata
  - Kompanzatör lensi bir coordinate break çifti içinde.

NASIL ÇALIŞIR (her MC dosyası için)
  1. Dosya açılır (diske hiçbir şey kaydedilmez).
  2. Sonsuz ve yakın odak konfigürasyonlarında on-axis ana ışının (Hx=Hy=0,
     Px=Py=0, ana dalga boyu) görüntü yüzeyindeki yönü okunur:
         tan θx = REAA / REAC,  tan θy = REAB / REAC
  3. Kayma [piksel] = (tan θ_yakın − tan θ_sonsuz) × |EFL| / piksel boyutu
     |EFL| = dosyanın sonsuz odaktaki EFFL değeri.
  4. Encoder hatası: yakın odakta kompanzatör T_yakın ± δ yapılır (MCE hücresi),
     kaymayı büyüten taraf (worst case) alınır.
  5. Ayrıştırma: yakın odaktaki ek mekanik hata kaldırılır (PRAM yakın = PRAM
     sonsuz) ve kayma tekrar hesaplanır. Böylece toplam kaymanın ne kadarının
     mekanizmadan geldiği görülür.
  Hiçbir adımda optimizasyon yapılmaz.

OTOMATİK TESPİT (yorum/comment alanı kullanılmaz)
  - Konfigürasyonlar: değeri 1 ve 0 arasında değişen IGNR satırı (1 = sonsuz).
  - Kompanzatör: değeri konfigürasyonlar arasında değişen THIC satırı.
  - Mekanik hata satırları: Param2 = 1..5 olan PRAM satırları (CB decenter/tilt).
  Ayarlardaki değerler doluysa tespit yapılmaz.

GEREKENLER
  Windows, OpticStudio (ZOS-API lisansı), Python 3.8+,
  pip install pythonnet numpy pandas matplotlib openpyxl

KULLANIM
  python Boresight_Focus_Analysis_2Config.py            (klasör penceresi açılır)
  python Boresight_Focus_Analysis_2Config.py "C:\\...\\MC klasörü"

ÇIKTILAR (seçilen klasörde "BORESIGHT ANALIZI - 2CONFIG" klasörüne)
  Boresight_2Config_Report.pdf  : özet, yöntem, grafikler
  Boresight_2Config_Results.xlsx: Ozet, Dosyalar, Ayarlar sayfaları
  Boresight_2Config_*.png       : grafikler
"""

import argparse
import datetime
import math
import os
import sys

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

# ===================== KULLANICI AYARLARI =====================
FILE_PREFIX = "MC_T"            # yalnızca bu önekle başlayan dosyalar kullanılır
PIXEL_PITCH_UM = 15.0           # dedektör piksel boyutu (um)
COMP_ERRORS_UM = [8, 16]        # yakın odakta encoder hatası, +/- um (0 her zaman hesaplanır)
YIELD_LEVELS = [50, 80, 90, 95] # yield (%): dosyaların %Y'si bu değerin altında
N_FILES_MAX = None              # hızlı deneme için ilk N dosya (None = hepsi)

# None = otomatik tespit
INF_CONFIG = None               # sonsuz odak konfigürasyonu (1'den başlar)
NEAR_CONFIG = None              # yakın odak konfigürasyonu
COMP_MCE_ROW = None             # kompanzatörün MCE THIC satır numarası (1'den başlar)
MECH_MCE_ROWS = None            # mekanik hata PRAM satırları, ör. [4, 5, 6, 7]
ZEMAX_PATH = None               # özel OpticStudio kurulum klasörü (None = kayıt defteri)

OUT_FOLDER_NAME = "BORESIGHT ANALIZI - 2CONFIG"
# ==============================================================

ZOSAPI = None  # bağlantıdan sonra doldurulur

CB_PARAM_NAMES = {1: "Decenter X", 2: "Decenter Y", 3: "Tilt X", 4: "Tilt Y", 5: "Tilt Z"}


# ---------------------------------------------------------------- bağlantı
class PythonStandaloneApplication:
    """Resmi Zemax Python standalone örneğindeki bağlantı."""

    def __init__(self, path=None):
        import clr
        import winreg

        global ZOSAPI
        key = winreg.OpenKey(winreg.ConnectRegistry(None, winreg.HKEY_CURRENT_USER),
                             r"Software\Zemax", 0, winreg.KEY_READ)
        zemax_data = winreg.QueryValueEx(key, "ZemaxRoot")
        winreg.CloseKey(key)
        net_helper = os.path.join(os.sep, zemax_data[0], r"ZOS-API\Libraries\ZOSAPI_NetHelper.dll")
        clr.AddReference(net_helper)
        import ZOSAPI_NetHelper

        ok = (ZOSAPI_NetHelper.ZOSAPI_Initializer.Initialize() if path is None
              else ZOSAPI_NetHelper.ZOSAPI_Initializer.Initialize(path))
        if not ok:
            raise RuntimeError("OpticStudio bulunamadı.")
        zdir = ZOSAPI_NetHelper.ZOSAPI_Initializer.GetZemaxDirectory()
        clr.AddReference(os.path.join(os.sep, zdir, "ZOSAPI.dll"))
        clr.AddReference(os.path.join(os.sep, zdir, "ZOSAPI_Interfaces.dll"))
        import ZOSAPI as _z

        ZOSAPI = _z
        self.connection = ZOSAPI.ZOSAPI_Connection()
        self.app = self.connection.CreateNewApplication()
        if self.app is None:
            raise RuntimeError("ZOS-API bağlantısı kurulamadı.")
        if not self.app.IsValidLicenseForAPI:
            raise RuntimeError("Lisans ZOS-API için geçerli değil.")
        self.system = self.app.PrimarySystem

    def close(self):
        if self.app is not None:
            self.app.CloseApplication()
            self.app = None


# ---------------------------------------------------------------- yardımcılar
def enum_name(value):
    try:
        return str(value.ToString()).strip().upper()
    except Exception:
        return str(value).strip().upper()


def cell_value(cell):
    """MCE/LDE hücresini sayı olarak oku (Double, Integer ya da Boolean olabilir)."""
    try:
        return float(str(cell.Value).replace(",", "."))
    except Exception:
        pass
    for attr in ("DoubleValue", "IntegerValue"):
        try:
            return float(getattr(cell, attr))
        except Exception:
            pass
    try:
        txt = str(cell.Value).strip().lower()
        if txt in ("true", "on", "yes"):
            return 1.0
        if txt in ("false", "off", "no"):
            return 0.0
    except Exception:
        pass
    return math.nan


def set_cell(cell, value):
    """MCE hücresini sabit (fixed) değere çevirip yazar (pickup vb. solve'u kaldırır)."""
    try:
        cell.MakeSolveFixed()
    except Exception:
        pass
    cell.DoubleValue = float(value)


def load(system, path):
    if not system.LoadFile(path, False):
        raise RuntimeError(f"Dosya açılamadı: {path}")


def units_per_mm(system):
    u = enum_name(system.SystemData.Units.LensUnits).lower()
    if "milli" in u:
        return 1.0
    if "centi" in u:
        return 0.1
    if "inch" in u:
        return 1.0 / 25.4
    if "meter" in u:
        return 1e-3
    return 1.0


def primary_wave(system):
    wls = system.SystemData.Wavelengths
    for i in range(1, wls.NumberOfWavelengths + 1):
        try:
            if wls.GetWavelength(i).IsPrimary:
                return i
        except Exception:
            pass
    return 1


def read_mce(system):
    """MCE satırları: [{row, type, p1, p2, vals[config]}] (config 1'den başlar)."""
    mce = system.MCE
    n_conf = mce.NumberOfConfigurations
    rows = []
    for i in range(1, mce.NumberOfOperands + 1):
        op = mce.GetOperandAt(i)
        vals = [math.nan] + [cell_value(op.GetOperandCell(c)) for c in range(1, n_conf + 1)]
        rows.append({"row": i, "type": enum_name(op.Type), "p1": int(op.Param1),
                     "p2": int(op.Param2), "vals": vals})
    return rows, n_conf


def set_config(system, c):
    system.MCE.SetCurrentConfiguration(int(c))


def operand(system, name, p1=0, p2=0, d=(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)):
    t = getattr(ZOSAPI.Editors.MFE.MeritOperandType, name)
    return system.MFE.GetOperandValue(t, int(p1), int(p2), float(d[0]), float(d[1]),
                                      float(d[2]), float(d[3]), float(d[4]), float(d[5]))


def ray_tan(system, surf, wave, py=0.0):
    """On-axis ışının surf yüzeyinden sonraki yönü: (L/N, M/N) = (tan θx, tan θy)."""
    d = (0.0, 0.0, 0.0, py, 0.0, 0.0)
    L = operand(system, "REAA", surf, wave, d)
    M = operand(system, "REAB", surf, wave, d)
    N = operand(system, "REAC", surf, wave, d)
    if not all(map(math.isfinite, (L, M, N))) or abs(N) < 1e-12:
        raise RuntimeError(f"Işın izlenemedi (yüzey {surf}, Py = {py}).")
    return np.array([L / N, M / N])


def collimation(system, surf, wave):
    """Py = +0.7 ve -0.7 ışınlarının açı farkı (rad). Kolime çıkışta ~0."""
    try:
        a = ray_tan(system, surf, wave, 0.7)
        b = ray_tan(system, surf, wave, -0.7)
        return abs(math.atan(a[1]) - math.atan(b[1]))
    except Exception:
        return math.nan


def detect_layout(rows):
    """Konfigürasyonları, kompanzatör satırını, yakın odak lensini ve mekanik satırları bulur."""
    inf_c, near_c, near_surf = INF_CONFIG, NEAR_CONFIG, None
    ignr = [r for r in rows if r["type"] == "IGNR"
            and any(v == 0 for v in r["vals"][1:])
            and any(math.isfinite(v) and v != 0 for v in r["vals"][1:])]
    if len(ignr) == 1:
        near_surf = ignr[0]["p1"]
        v = ignr[0]["vals"]
        if inf_c is None:
            inf_c = next(c for c in range(1, len(v)) if v[c] != 0)
        if near_c is None:
            near_list = [c for c in range(1, len(v)) if v[c] == 0]
            if len(near_list) > 1:
                raise RuntimeError(f"Birden fazla yakın odak konfigürasyonu var {near_list}; NEAR_CONFIG ayarını verin.")
            near_c = near_list[0]
    if inf_c is None or near_c is None:
        raise RuntimeError("Konfigürasyonlar bulunamadı (değişen tek bir IGNR satırı yok). "
                           "INF_CONFIG ve NEAR_CONFIG ayarlarını verin.")

    if COMP_MCE_ROW is not None:
        comp = next(r for r in rows if r["row"] == COMP_MCE_ROW)
    else:
        cand = [r for r in rows if r["type"] == "THIC" and abs(r["vals"][near_c] - r["vals"][inf_c]) > 1e-12]
        if len(cand) != 1:
            raise RuntimeError(f"Değişen THIC satırı sayısı {len(cand)}; COMP_MCE_ROW ayarını verin.")
        comp = cand[0]

    if MECH_MCE_ROWS is not None:
        mech = [r for r in rows if r["row"] in MECH_MCE_ROWS]
    else:
        mech = [r for r in rows if r["type"] == "PRAM" and r["p2"] in CB_PARAM_NAMES]
    return inf_c, near_c, near_surf, comp, mech


def yield_values(values, levels):
    s = np.sort(np.asarray(values, dtype=float))
    n = len(s)
    return [s[max(1, math.ceil(y / 100 * n)) - 1] for y in levels]


# ---------------------------------------------------------------- tek dosya
def analyse_file(system, path, check=None):
    """Bir MC dosyası için tüm seviyeleri hesaplar. check=dict verilirse kontrol değerlerini doldurur."""
    load(system, path)
    if not bool(system.SystemData.Aperture.AFocalImageSpace):
        raise RuntimeError("Dosya afokal modda değil.")
    rows, n_conf = read_mce(system)
    if n_conf < 2:
        raise RuntimeError("Dosyada tek konfigürasyon var; iki konfigürasyonlu MC dosyası bekleniyor.")
    inf_c, near_c, near_surf, comp, mech = detect_layout(rows)

    u = units_per_mm(system)
    wave = primary_wave(system)
    lde = system.LDE
    img = lde.NumberOfSurfaces - 1
    comp_surf = comp["p1"]

    set_config(system, inf_c)
    efl = abs(operand(system, "EFFL")) / u   # MATLAB koduyla aynı: EFFL, parametreler 0
    if not math.isfinite(efl) or efl == 0:
        raise RuntimeError("EFL hesaplanamadı.")
    pix_per_tan = efl * 1000.0 / PIXEL_PITCH_UM
    t_inf = lde.GetSurfaceAt(comp_surf).Thickness
    b_inf = ray_tan(system, img, wave)

    set_config(system, near_c)
    t_near = lde.GetSurfaceAt(comp_surf).Thickness
    b_near = ray_tan(system, img, wave)

    res = {"efl_mm": efl, "comp_surf": comp_surf, "t_inf_mm": t_inf / u, "t_near_mm": t_near / u,
           "dcomp_um": (t_near - t_inf) / u * 1000.0, "tan_inf": b_inf}

    # Yakın odaktaki ek mekanik hata (yakın − sonsuz), okunur birimde
    for r in mech:
        dv = r["vals"][near_c] - r["vals"][inf_c]
        name = f'{CB_PARAM_NAMES.get(r["p2"], "Par" + str(r["p2"]))} (yüzey {r["p1"]})'
        res["mech_" + name] = dv / u * 1000.0 if r["p2"] in (1, 2) else dv * 60.0   # um / arcmin

    # Kontrol: yakın odakta kolimasyon ve yakın odak lensinin işareti
    if check is not None and near_surf is not None:
        c_near = collimation(system, img, wave)
        cell = lde.GetSurfaceAt(near_surf).GetSurfaceCell(ZOSAPI.Editors.LDE.SurfaceColumn.Par1)
        f0 = cell.DoubleValue
        cell.DoubleValue = -f0
        c_flip = collimation(system, img, wave)
        cell.DoubleValue = f0
        set_config(system, inf_c)
        c_inf = collimation(system, img, wave)
        set_config(system, near_c)
        check.update({"file": os.path.basename(path), "c_inf": c_inf, "c_near": c_near, "c_flip": c_flip,
                      "f_near_mm": f0 / u, "sign_warning": (math.isfinite(c_near) and math.isfinite(c_flip)
                                                            and c_flip < 0.5 * c_near)})

    # Seviye 0: dosya olduğu gibi (ek mekanik hata dahil)
    shifts = {0: ((b_near - b_inf) * pix_per_tan, 0)}

    # Encoder hatası: yakın odakta kompanzatör ± δ (MCE hücresi), kötü taraf
    mce = system.MCE
    comp_cell = mce.GetOperandAt(comp["row"]).GetOperandCell(near_c)
    for err in COMP_ERRORS_UM:
        best = None
        for s in (1, -1):
            target = t_near + s * err / 1000.0 * u
            set_cell(comp_cell, target)
            set_config(system, near_c)
            actual = lde.GetSurfaceAt(comp_surf).Thickness
            if abs(actual - target) > 1e-9:
                raise RuntimeError(f"Kompanzatör kalınlığı ayarlanamadı (istenen {target}, sistemde {actual}).")
            dxy = (ray_tan(system, img, wave) - b_inf) * pix_per_tan
            if best is None or np.hypot(*dxy) > np.hypot(*best[0]):
                best = (dxy, s)
        shifts[err] = best
    set_cell(comp_cell, t_near)

    # Ayrıştırma: yakın odaktaki ek mekanik hata kaldırılır (PRAM yakın = PRAM sonsuz)
    if mech:
        for r in mech:
            set_cell(mce.GetOperandAt(r["row"]).GetOperandCell(near_c), r["vals"][inf_c])
        set_config(system, near_c)
        res["shift_nomech"] = (ray_tan(system, img, wave) - b_inf) * pix_per_tan
    else:
        res["shift_nomech"] = shifts[0][0]

    res["shifts"] = shifts
    res["layout"] = {"inf_config": inf_c, "near_config": near_c, "near_surf": near_surf,
                     "comp_row": comp["row"], "mech_rows": [r["row"] for r in mech]}
    return res


# ---------------------------------------------------------------- rapor
def text_page(pdf, title, lines, mono=False, size=9):
    fig = plt.figure(figsize=(8.27, 11.69))
    fig.text(0.07, 0.95, title, fontsize=13, fontweight="bold", va="top")
    fig.text(0.07, 0.91, "\n".join(lines), fontsize=size, va="top",
             family="monospace" if mono else "sans-serif", wrap=True)
    pdf.savefig(fig)
    plt.close(fig)


def wrap(text, width=95):
    import textwrap
    return textwrap.wrap(text, width) or [""]


def main():
    parser = argparse.ArgumentParser(description="İki konfigürasyonlu MC dosyaları için boresight analizi")
    parser.add_argument("folder", nargs="?", help="MC dosyalarının klasörü")
    args = parser.parse_args()

    folder = args.folder
    if not folder:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        folder = filedialog.askdirectory(title="MC dosyalarının klasörünü seçin")
        root.destroy()
    if not folder:
        return
    folder = os.path.abspath(folder.strip('"'))

    all_zmx = sorted(f for f in os.listdir(folder) if f.lower().endswith(".zmx"))
    files = [f for f in all_zmx if f.startswith(FILE_PREFIX)]
    if N_FILES_MAX:
        files = files[:N_FILES_MAX]
    if not files:
        sys.exit(f'"{FILE_PREFIX}" ile başlayan .zmx dosyası yok: {folder}')
    nominal = [f for f in all_zmx if not f.upper().startswith("MC_")]

    levels = [0] + list(COMP_ERRORS_UM)
    zos = PythonStandaloneApplication(ZEMAX_PATH)
    system = zos.system
    records, check, layout, nominal_res = [], {}, None, None
    try:
        # Nominal tolerans dosyası (varsa): ek hata ve tolerans yok, kayma ≈ 0 beklenir
        if len(nominal) == 1:
            try:
                nominal_res = analyse_file(system, os.path.join(folder, nominal[0]))
                print(f"Nominal ({nominal[0]}): kayma = {np.hypot(*nominal_res['shifts'][0][0]):.3g} piksel (≈ 0 beklenir)")
            except Exception as e:
                print(f"Nominal dosya hesaplanamadı: {e}")

        for k, f in enumerate(files, 1):
            rec = {"Dosya": f}
            try:
                r = analyse_file(system, os.path.join(folder, f), check if not check else None)
                layout = layout or r["layout"]
                rec.update({"Durum": "OK", "Kompanzator_Yuzey": r["comp_surf"],
                            "Kompanzator_Sonsuz_mm": r["t_inf_mm"], "Kompanzator_Yakin_mm": r["t_near_mm"],
                            "Delta_komp_um": r["dcomp_um"], "EFL_mm": r["efl_mm"],
                            "Sonsuz_tanThetaX": r["tan_inf"][0], "Sonsuz_tanThetaY": r["tan_inf"][1]})
                for key, val in r.items():
                    if key.startswith("mech_"):
                        rec["EkHata_" + key[5:]] = val
                for lev in levels:
                    (dx, dy), s = r["shifts"][lev]
                    rec[f"dx_piksel_{lev}um"] = dx
                    rec[f"dy_piksel_{lev}um"] = dy
                    rec[f"Kayma_piksel_{lev}um"] = math.hypot(dx, dy)
                    if lev:
                        rec[f"Isaret_{lev}um"] = s
                dx, dy = r["shift_nomech"]
                rec["dx_piksel_mekaniksiz"] = dx
                rec["dy_piksel_mekaniksiz"] = dy
                rec["Kayma_piksel_mekaniksiz"] = math.hypot(dx, dy)
            except Exception as e:
                rec["Durum"] = str(e)
                print(f"HATA: {f} - {e}")
            records.append(rec)
            print(f"{k}/{len(files)} {f}: {rec.get('Durum')}")
    finally:
        zos.close()

    df = pd.DataFrame(records)
    ok = df[df["Durum"] == "OK"]
    if ok.empty:
        sys.exit("Geçerli sonuç alınamadı.")
    n_valid = len(ok)

    # Özet tablosu
    cols = [("Mekanik hata yok, 0 um", "Kayma_piksel_mekaniksiz")] + \
           [(f"Mekanik hata dahil, encoder ±{lev} um" if lev else "Mekanik hata dahil, 0 um",
             f"Kayma_piksel_{lev}um") for lev in levels]
    summary = []
    for name, col in cols:
        v = ok[col].to_numpy(float)
        row = {"Durum": name, "Ortalama_piksel": v.mean(), "Std_piksel": v.std(ddof=1) if len(v) > 1 else 0.0}
        for y, val in zip(YIELD_LEVELS, yield_values(v, YIELD_LEVELS)):
            row[f"Yield{y}_piksel"] = val
        row["Max_piksel"] = v.max()
        summary.append(row)
    sdf = pd.DataFrame(summary)
    pd.set_option("display.width", 200)
    print("\n", sdf.to_string(index=False, float_format=lambda x: f"{x:.4g}"))

    out = os.path.join(folder, OUT_FOLDER_NAME)
    os.makedirs(out, exist_ok=True)

    settings = pd.DataFrame({
        "Ayar": ["Klasor", "Sonsuz odak config", "Yakin odak config", "Kompanzator MCE satiri",
                 "Mekanik hata MCE satirlari", "Yakin odak paraxial yuzeyi", "Piksel (um)",
                 "Encoder hatalari (um)", "MC dosya sayisi", "Gecerli dosya", "Nominal kontrol (piksel)"],
        "Deger": [folder, layout["inf_config"], layout["near_config"], layout["comp_row"],
                  str(layout["mech_rows"]), layout["near_surf"], PIXEL_PITCH_UM, str(COMP_ERRORS_UM),
                  len(files), n_valid,
                  f'{np.hypot(*nominal_res["shifts"][0][0]):.4g}' if nominal_res else "-"]})
    xlsx = os.path.join(out, "Boresight_2Config_Results.xlsx")
    try:
        with pd.ExcelWriter(xlsx) as w:
            sdf.to_excel(w, sheet_name="Ozet", index=False)
            df.to_excel(w, sheet_name="Dosyalar", index=False)
            settings.to_excel(w, sheet_name="Ayarlar", index=False)
    except Exception as e:
        print(f"Excel yazılamadı ({e}); CSV olarak kaydediliyor.")
        sdf.to_csv(os.path.join(out, "Ozet.csv"), index=False)
        df.to_csv(os.path.join(out, "Dosyalar.csv"), index=False)
        settings.to_csv(os.path.join(out, "Ayarlar.csv"), index=False)

    # Grafikler
    figs = []
    fig, axes = plt.subplots(2, 1, figsize=(8.27, 11.69))
    for name, col in cols:
        v = np.sort(ok[col].to_numpy(float))
        axes[0].step(np.r_[0, v], np.r_[0, np.arange(1, len(v) + 1) / len(v) * 100], where="post", label=name)
    axes[0].set_xlabel("Boresight kayması (piksel)")
    axes[0].set_ylabel("Dosyaların yüzdesi (%)")
    axes[0].set_title("Kümülatif dağılım")
    axes[0].set_ylim(0, 100)
    axes[0].grid(True)
    axes[0].legend(fontsize=8)
    axes[1].scatter(ok["Kayma_piksel_mekaniksiz"], ok["Kayma_piksel_0um"], s=12)
    lim = max(ok["Kayma_piksel_0um"].max(), ok["Kayma_piksel_mekaniksiz"].max()) * 1.1 or 1
    axes[1].plot([0, lim], [0, lim], "k--", lw=1)
    axes[1].set_xlim(0, lim)
    axes[1].set_ylim(0, lim)
    axes[1].set_xlabel("Mekanik hata yok (piksel)")
    axes[1].set_ylabel("Mekanik hata dahil (piksel)")
    axes[1].set_title("Her nokta bir MC dosyası: mekanizmanın katkısı (kesikli: eşitlik)")
    axes[1].grid(True)
    fig.tight_layout(rect=(0.03, 0.03, 0.97, 0.97))
    figs.append(fig)

    fig, ax = plt.subplots(figsize=(8.27, 8.27))
    for lev in levels:
        ax.scatter(ok[f"dx_piksel_{lev}um"], ok[f"dy_piksel_{lev}um"], s=10, label=f"encoder ±{lev} um")
    ax.axhline(0, color="k", lw=0.5)
    ax.axvline(0, color="k", lw=0.5)
    ax.set_aspect("equal", "datalim")
    ax.set_xlabel("dx (piksel)")
    ax.set_ylabel("dy (piksel)")
    ax.set_title("Kayma yönü (mekanik hata dahil)")
    ax.grid(True)
    ax.legend(fontsize=8)
    figs.append(fig)
    for i, f in enumerate(figs, 1):
        f.savefig(os.path.join(out, f"Boresight_2Config_Grafik_{i}.png"), dpi=200)

    # PDF
    yt = YIELD_LEVELS[-1]
    lines = [f"Tarih: {datetime.datetime.now():%d.%m.%Y %H:%M}", f"Klasör: {folder}",
             f"MC dosyaları: {FILE_PREFIX}*  (geçerli {n_valid} / {len(files)})",
             f"Konfigürasyonlar: sonsuz = {layout['inf_config']}, yakın = {layout['near_config']}",
             f"Kompanzatör: MCE satırı {layout['comp_row']}, Δkomp ortalama {ok['Delta_komp_um'].mean():.3f} um",
             f"Mekanik hata satırları (PRAM): {layout['mech_rows']}",
             f"|EFL|: {ok['EFL_mm'].min():.4f} – {ok['EFL_mm'].max():.4f} mm   Piksel: {PIXEL_PITCH_UM} um",
             f"Nominal kontrol: {settings['Deger'].iloc[-1]} piksel (≈ 0 beklenir)", "",
             "BORESIGHT KAYMASI (piksel), sonsuz → yakın odak", ""]
    hdr = f"{'Durum':42s}{'Ort.':>9s}{'Std':>9s}" + "".join(f"{'Y' + str(y):>9s}" for y in YIELD_LEVELS) + f"{'Max':>9s}"
    lines += [hdr, "-" * len(hdr)]
    for _, r in sdf.iterrows():
        lines.append(f"{r['Durum'][:41]:42s}{r['Ortalama_piksel']:9.4g}{r['Std_piksel']:9.4g}"
                     + "".join(f"{r[f'Yield{y}_piksel']:9.4g}" for y in YIELD_LEVELS) + f"{r['Max_piksel']:9.4g}")
    lines += ["", f"Y%: dosyaların %Y'sinde kayma bu değerin altında. Örn. Y{yt}."]
    mech_cols = [c for c in ok.columns if c.startswith("EkHata_")]
    if mech_cols:
        lines += ["", "YAKIN ODAKTAKİ EK MEKANİK HATA (yakın − sonsuz), MC dosyaları arasında",
                  f"{'':36s}{'min':>10s}{'max':>10s}{'std':>10s}"]
        for c in mech_cols:
            v = ok[c].to_numpy(float)
            unit = "um" if "Decenter" in c else "arcmin"
            lines.append(f"{c[7:][:30] + ' (' + unit + ')':36s}{v.min():10.4g}{v.max():10.4g}{v.std(ddof=1) if len(v) > 1 else 0:10.4g}")
    if check:
        lines += ["", f"KONTROL ({check['file']})",
                  f"  Kolimasyon: sonsuz {check['c_inf']:.3g}, yakın {check['c_near']:.3g}, "
                  f"yakın (f ters) {check['c_flip']:.3g} rad",
                  "  UYARI: f işareti ters çevrilince daha iyi kolime oluyor!" if check["sign_warning"]
                  else "  Yakın odak lensinin işareti ve Δkomp yönü tutarlı."]
    bad = df[df["Durum"] != "OK"]
    if len(bad):
        lines += ["", f"Hesaplanamayan dosyalar ({len(bad)}):"] + \
                 [f"  {r['Dosya']}: {r['Durum'][:80]}" for _, r in bad.head(8).iterrows()]

    method = []
    for p in [
        "AMAÇ: Kompanzatör yakın odağa sürülünce mekanizma (boşluk, oynaklık) lense ek bir decenter ve tilt "
        "verebilir. Bu analizde tolerans analizi, kompanzatöre yalnızca yakın odak konfigürasyonunda ek hata "
        "verir (MCE PRAM satırları, TDE TMCO). Tüm diğer toleranslar iki konfigürasyonda ortaktır.",
        "1. Her MC dosyası açılır. Sonsuz ve yakın odak konfigürasyonlarında on-axis ana ışının (Hx = Hy = 0, "
        "Px = Py = 0, ana dalga boyu) görüntü yüzeyindeki yönü REAA, REAB, REAC ile okunur: "
        "tan θx = L/N, tan θy = M/N.",
        "2. Kayma [piksel] = (tan θ_yakın − tan θ_sonsuz) × |EFL| / piksel boyutu. |EFL| dosyanın sonsuz "
        "odaktaki EFFL değeridir. Bu, dedektör tarafında f = |EFL| paraxial lensle konum okumakla aynıdır.",
        "3. Encoder: yakın odakta kompanzatör kalınlığı (MCE THIC hücresi) T_yakın ± δ yapılır, kaymayı büyüten "
        "taraf alınır.",
        "4. Ayrıştırma: yakın odaktaki PRAM değerleri sonsuz odaktakilere eşitlenir (ek mekanik hata kaldırılır) "
        "ve kayma tekrar hesaplanır. 'Mekanik hata yok' satırı MATLAB analizindeki sonuca karşılık gelir; "
        "aradaki fark mekanizmanın katkısıdır.",
        "5. Yield %Y: dosyalar küçükten büyüğe sıralanır, ceil(Y/100 × N)'inci değer alınır.",
        "Hiçbir adımda optimizasyon yapılmaz, diskteki dosyalar değişmez.",
    ]:
        method += wrap(p) + [""]

    with PdfPages(os.path.join(out, "Boresight_2Config_Report.pdf")) as pdf:
        text_page(pdf, "BORESIGHT KAYMASI – İKİ KONFİGÜRASYONLU MC", lines, mono=True, size=8)
        text_page(pdf, "YÖNTEM", method, size=10)
        for f in figs:
            pdf.savefig(f)
            plt.close(f)
    print(f"\nÇıktılar: {out}")


if __name__ == "__main__":
    main()
