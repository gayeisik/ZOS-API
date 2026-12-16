# -*- coding: utf-8 -*-
"""
ZEMAX -> CREO CSV (Python, ZOS-API, standalone)

İki makronun (SagTable_to_Creo.ZPL ve DoeSag_v2.zpl + DoeSag_CSV_ek.ZPL)
yaptığı işi Python'dan yapar. OpticStudio arka planda açılır, lens dosyası
yüklenir, sonuç Creo'da "Table From File" -> CSV ile alınacak dosyaya yazılır.

  1) SAG TABLOSU   : Y, Sag  (iki sütun, başlıksız)
       Y = 0, adım, 2*adım, ... ve son satır en büyük Y (varsayılan yarı çap).
       Sag = yüzeyin Y'deki sag'ı (Sag Table'daki "Sag" sütunu), 8 ondalık.
       Çıktı: <lens klasörü>/S<yüzey>_sag.csv

  2) DOE ZONE TABLOSU (Binary 2 yüzey):
       ZONE, ZONE RADIUS, SAG INNER RADIUS, SAG OUTER RADIUS  (6 ondalık)
       DoeSag_v2.zpl ile aynı hesap: asfer sag + kinoform (mod 1 dalga) sag.
       Çıktı: <lens klasörü>/S<yüzey>_DOE_zones.csv

  Ondalık ayırıcı her zaman nokta, sütun ayırıcı virgül.

KULLANIM
  python Zemax_to_Creo_CSV.py
      -> lens dosyası seçme penceresi açılır, sonra işlem, yüzey, adım sorulur.
  python Zemax_to_Creo_CSV.py --lens "C:\\lens.zmx" --mode sag --surface 1 --step 8
  python Zemax_to_Creo_CSV.py --lens "C:\\lens.zmx" --mode doe --surface 4 --step 0.1

  OpticStudio zaten açıksa (lisans ikinci bir OpticStudio'ya izin vermeyebilir):
  lensi OpticStudio'da açın, Programming -> Interactive Extension'a basın, sonra
  python Zemax_to_Creo_CSV.py --extension

GEREKSİNİM
  pip install pythonnet
"""

import argparse
import csv
import math
import os
import sys


# ----------------------------------------------------------------------------
# ZOS-API bağlantısı (standalone)
# ----------------------------------------------------------------------------
def connect(extension=False):
    """extension=False: OpticStudio arka planda yeni açılır (standalone).
    extension=True : açık OpticStudio'ya bağlanır (Interactive Extension)."""
    import winreg
    import clr  # pythonnet

    key = winreg.OpenKey(winreg.ConnectRegistry(None, winreg.HKEY_CURRENT_USER),
                         r"Software\Zemax", 0, winreg.KEY_READ)
    zemax_root = winreg.QueryValueEx(key, "ZemaxRoot")[0]
    winreg.CloseKey(key)

    clr.AddReference(os.path.join(zemax_root, r"ZOS-API\Libraries\ZOSAPI_NetHelper.dll"))
    import ZOSAPI_NetHelper
    if not ZOSAPI_NetHelper.ZOSAPI_Initializer.Initialize():
        raise RuntimeError("ZOS-API başlatılamadı (OpticStudio kurulumu bulunamadı).")
    zemax_dir = ZOSAPI_NetHelper.ZOSAPI_Initializer.GetZemaxDirectory()

    clr.AddReference(os.path.join(zemax_dir, "ZOSAPI.dll"))
    clr.AddReference(os.path.join(zemax_dir, "ZOSAPI_Interfaces.dll"))
    import ZOSAPI

    conn = ZOSAPI.ZOSAPI_Connection()
    if extension:
        app = conn.ConnectAsExtension(0)
        if app is None:
            raise RuntimeError(
                "Açık OpticStudio'ya bağlanılamadı. OpticStudio'da Programming -> "
                "Interactive Extension'a basıp bekleme penceresi açıkken tekrar çalıştırın.")
    else:
        app = conn.CreateNewApplication()
        if app is None:
            raise RuntimeError("OpticStudio başlatılamadı.")
    if not app.IsValidLicenseForAPI:
        status = str(app.LicenseStatus)
        if not extension:
            app.CloseApplication()
        msg = "Lisans ZOS-API bağlantısına izin vermedi (%s)." % status
        if not extension:
            msg += ("\n  OpticStudio açıkken çoğu lisans ikinci bir (arka plan) OpticStudio"
                    "\n  açmaya izin vermez. İki yol var:"
                    "\n   1) OpticStudio'yu kapatıp betiği tekrar çalıştırın, ya da"
                    "\n   2) Lens dosyasını OpticStudio'da açın, Programming -> Interactive"
                    "\n      Extension'a basın ve betiği --extension ile çalıştırın:"
                    "\n         python Zemax_to_Creo_CSV.py --extension")
        raise RuntimeError(msg)
    return ZOSAPI, app


# ----------------------------------------------------------------------------
# Lens verisi okuma
# ----------------------------------------------------------------------------
def primary_wavelength(system):
    """(dalga numarası, dalga boyu µm)"""
    waves = system.SystemData.Wavelengths
    for i in range(1, waves.NumberOfWavelengths + 1):
        w = waves.GetWavelength(i)
        if w.IsPrimary:
            return i, w.Wavelength
    return 1, waves.GetWavelength(1).Wavelength


def operand(ZOSAPI, system, name, *params):
    """Merit operand değeri (ZPL'deki OPEV(OCOD("...")) karşılığı)."""
    op = getattr(ZOSAPI.Editors.MFE.MeritOperandType, name)
    p = list(params) + [0] * (8 - len(params))
    return system.MFE.GetOperandValue(op, int(p[0]), int(p[1]),
                                      float(p[2]), float(p[3]), float(p[4]),
                                      float(p[5]), float(p[6]), float(p[7]))


def surface_sag(system, surf, y):
    """Yüzeyin (x=0, y) noktasındaki sag'ı (ZPL SAGG(0, y, surf) karşılığı)."""
    res = system.LDE.GetSag(surf, 0.0, float(y), 0.0, 0.0)
    ok, sag = res[0], res[1]
    if not ok:
        raise RuntimeError("Yüzey %d için y = %g noktasında sag hesaplanamadı "
                           "(yarı çapın dışında olabilir)." % (surf, y))
    return sag


def read_doe_params(ZOSAPI, system, surf):
    """DoeSag_v2.zpl'nin okuduğu yüzey verileri."""
    s = system.LDE.GetSurfaceAt(surf)
    type_name = str(s.TypeName) if hasattr(s, "TypeName") else str(s.Type)
    if "binary" not in type_name.lower() or "2" not in type_name:
        raise RuntimeError("Yüzey %d Binary 2 değil (tip: %s)." % (surf, type_name))

    radius = s.Radius
    curv = 0.0 if (radius == 0 or math.isinf(radius)) else 1.0 / radius

    col = ZOSAPI.Editors.LDE.SurfaceColumn
    asph = [s.GetSurfaceCell(getattr(col, "Par%d" % i)).DoubleValue for i in range(1, 9)]

    pwav, wl_um = primary_wavelength(system)
    n1 = operand(ZOSAPI, system, "INDX", surf - 1, pwav)
    n2 = operand(ZOSAPI, system, "INDX", surf, pwav)

    max_term = int(round(operand(ZOSAPI, system, "XDVA", surf, 1)))
    norm_rad = operand(ZOSAPI, system, "XDVA", surf, 2)
    diff = [operand(ZOSAPI, system, "XDVA", surf, 2 + i) for i in range(1, max_term + 1)]

    return dict(sdi=s.SemiDiameter, curv=curv, conic=s.Conic, asph=asph,
                n1=n1, n2=n2, wave=wl_um * 1e-3, norm_rad=norm_rad, diff=diff)


# ----------------------------------------------------------------------------
# DOE hesabı (DoeSag_v2.zpl ile aynı)
# ----------------------------------------------------------------------------
def inte(x):
    """ZPL INTE: aşağı yuvarlar (floor). Negatif fazda -0.9 -> -1.
    (Makro çıktısıyla karşılaştırıldığında ZPL INTE'nin sıfıra doğru
    kesmediği, floor gibi davrandığı görüldü.)"""
    return float(math.floor(x))


def doe_zone_table(p, step):
    wave = p["wave"]
    dn = p["n1"] - p["n2"]
    cv = [c * wave / (2 * math.pi * p["norm_rad"] ** (2 * j))
          for j, c in enumerate(p["diff"], 1)]

    def phase(r):
        return sum(c * r ** (2 * j) for j, c in enumerate(cv, 1)) / wave

    def asph_sag(r):
        c, k = p["curv"], p["conic"]
        base = c * r * r / (1 + math.sqrt(1 - (1 + k) * c * c * r * r))
        return base + sum(a * r ** (2 * j) for j, a in enumerate(p["asph"], 1))

    def diff_sag(ph, sign_ph):
        # ZPL: phase>0 ise INTE(phase), değilse INTE(phase)+1 çıkarılır
        n_int = inte(ph) if sign_ph > 0 else inte(ph) + 1
        return ph * wave / dn - wave / dn * n_int

    sdi = p["sdi"]
    iter_num = int(sdi / step + 1e-9)
    if iter_num < 1:
        raise RuntimeError("Adım yarı çaptan büyük.")
    radius = [i * step for i in range(1, iter_num + 1)]
    ph = [phase(r) for r in radius]
    total_sag = [asph_sag(r) + diff_sag(f, f) for r, f in zip(radius, ph)]

    # Zone yarıçapları: |faz| = k olduğu yarıçap (ikiye bölme)
    zone_num = int(abs(ph[-1]))
    zone_rad = []
    for k in range(1, zone_num + 1):
        i = 1
        while abs(ph[i - 1]) < k:
            i += 1
        lo, hi = (i - 1) * step, i * step
        mid = (lo + hi) / 2
        for _ in range(200):
            mid = (lo + hi) / 2
            f = abs(phase(mid))
            if f < k:
                lo = mid
            else:
                hi = mid
            if abs(f - k) < 1e-11:
                break
        zone_rad.append(mid)

    # Zone sınırının iki yanındaki toplam sag (eps = 1e-6)
    eps = 1e-6
    tsz = []
    for i, zr in enumerate(zone_rad, 1):
        sign_ph = ph[i - 1]          # makrodaki gibi phase(i) ile işaret seçilir
        a1, a2 = zr - eps, zr + eps
        tsz.append((asph_sag(a1) + diff_sag(phase(a1), sign_ph),
                    asph_sag(a2) + diff_sag(phase(a2), sign_ph)))

    rows = []
    for i in range(1, zone_num + 1):
        inner = 0.0 if i == 1 else tsz[i - 2][1]
        rows.append((i, zone_rad[i - 1], inner, tsz[i - 1][0]))
    last_inner = tsz[-1][1] if tsz else 0.0
    rows.append((zone_num + 1, sdi, last_inner, total_sag[-1]))
    return rows


# ----------------------------------------------------------------------------
# Sag tablosu
# ----------------------------------------------------------------------------
def y_points(step, ymax):
    n = int(ymax / step + 1e-9)
    if abs(n * step - ymax) < 1e-9:
        n -= 1
    return [i * step for i in range(n + 1)] + [ymax]


def fmt_y(v):
    s = "%.8f" % v
    s = s.rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def fmt_sag(v):
    return "0" if abs(v) < 1e-12 else "%.8f" % v


# ----------------------------------------------------------------------------
def ask(prompt, cast, default=None):
    while True:
        txt = input(prompt + (" [%s]" % default if default is not None else "") + ": ").strip()
        if not txt and default is not None:
            return default
        try:
            return cast(txt.replace(",", "."))
        except ValueError:
            print("  Geçersiz değer, tekrar girin.")


def pick_lens():
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    path = filedialog.askopenfilename(title="Zemax dosyasını seçin",
                                      filetypes=[("Zemax", "*.zmx *.zos"), ("Tümü", "*.*")])
    root.destroy()
    return path


def main():
    ap = argparse.ArgumentParser(description="Zemax -> Creo CSV (sag tablosu / DOE zone tablosu)")
    ap.add_argument("--lens")
    ap.add_argument("--extension", action="store_true",
                    help="açık OpticStudio'ya bağlan (Interactive Extension); açık lens kullanılır")
    ap.add_argument("--mode", choices=["sag", "doe"])
    ap.add_argument("--surface", type=int)
    ap.add_argument("--step", type=float)
    ap.add_argument("--ymax", type=float, help="sag modu: en büyük Y (0 = yarı çap)")
    ap.add_argument("--out", help="çıktı klasörü (varsayılan: lens klasörü)")
    ap.add_argument("--no-header", action="store_true", help="DOE CSV'ye başlık yazma")
    args = ap.parse_args()

    lens = None
    if not args.extension:
        lens = args.lens or pick_lens()
        if not lens:
            return
        lens = os.path.abspath(lens)

    mode = args.mode
    if mode is None:
        m = ask("İşlem: 1 = Sag tablosu, 2 = DOE zone tablosu", int, 1)
        mode = "doe" if m == 2 else "sag"
    surf = args.surface if args.surface is not None else ask("Yüzey numarası", int)
    if mode == "sag":
        step = args.step if args.step is not None else ask("Y adımı (lens birimi)", float)
        ymax = args.ymax if args.ymax is not None else ask("En büyük Y (0 = yarı çap)", float, 0.0)
    else:
        step = args.step if args.step is not None else ask("Yarıçap adımı (lens birimi)", float)
    if step <= 0:
        raise RuntimeError("Adım sıfırdan büyük olmalı.")

    if args.extension:
        print("Açık OpticStudio'ya bağlanılıyor...")
    else:
        print("OpticStudio açılıyor...")
    ZOSAPI, app = connect(args.extension)
    try:
        system = app.PrimarySystem
        if args.extension:
            lens = str(system.SystemFile)
            print("Açık lens:", lens)
        elif not system.LoadFile(lens, False):
            raise RuntimeError("Lens dosyası açılamadı: %s" % lens)
        out_dir = args.out or os.path.dirname(lens) or os.getcwd()
        nsurf = system.LDE.NumberOfSurfaces
        if not 1 <= surf < nsurf:
            raise RuntimeError("Yüzey %d yok (1..%d)." % (surf, nsurf - 1))

        if mode == "sag":
            if ymax <= 0:
                ymax = system.LDE.GetSurfaceAt(surf).SemiDiameter
            rows = [(fmt_y(y), fmt_sag(surface_sag(system, surf, y))) for y in y_points(step, ymax)]
            out = os.path.join(out_dir, "S%d_sag.csv" % surf)
            with open(out, "w", newline="", encoding="ascii") as f:
                csv.writer(f).writerows(rows)
            print("Yüzey %d, %d nokta, Y: 0 .. %g, adım %g" % (surf, len(rows), ymax, step))
        else:
            p = read_doe_params(ZOSAPI, system, surf)
            rows = doe_zone_table(p, step)
            out = os.path.join(out_dir, "S%d_DOE_zones.csv" % surf)
            with open(out, "w", newline="", encoding="ascii") as f:
                w = csv.writer(f)
                if not args.no_header:
                    w.writerow(["ZONE", "ZONE RADIUS", "SAG INNER RADIUS", "SAG OUTER RADIUS"])
                for z, r, a, b in rows:
                    w.writerow([z, "%.6f" % r, "%.6f" % a, "%.6f" % b])
            print("Yüzey %d, %d zone" % (surf, len(rows) - 1))
            for z, r, a, b in rows:
                print("  %3d  %12.6f  %12.6f  %12.6f" % (z, r, a, b))
    finally:
        if not args.extension:
            app.CloseApplication()

    print("Yazıldı:", out)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("HATA:", e)
        sys.exit(1)
