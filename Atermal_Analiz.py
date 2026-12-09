# -*- coding: utf-8 -*-
"""
ATERMAL ANALİZ VE ATERMALİZASYON - OTOMATİK (ZOS-API, Python, standalone)

NE YAPAR
  Seçilen Zemax dosyasını belirlenen sıcaklık aralığında atermalize eder:
  termal configleri kurar, kompanzatörü her sıcaklıkta optimize eder, tüm
  sıcaklıklardaki en büyük çaplardan clear aperture'ı çıkarır ve sonuçları
  PDF raporda verir. Orijinal dosyaya dokunulmaz; tüm işlemler kopyada yapılır.

ARAYÜZ
  Tek pencerelik form (tkinter). Dosya seçilince config ve yüzey listesi
  dosyadan okunur; yüzey numaraları listeden seçilir. Ayarlar bir sonraki
  çalıştırma için kullanıcı klasörüne (.zos_atermal_ayarlar.json) kaydedilir.

NASIL ÇALIŞIR
   1. Dosya OpticStudio'da (standalone) açılır ve hemen çıktı klasörüne
      "<ad>_ATERMAL" olarak kaydedilir. Bundan sonra her şey bu kopyada yapılır.
   2. Çok configli dosyada seçilen config tutulur, diğer configler silinir.
   3. TCE: hava boşluklarının (gövde) TCE değeri girili değilse kullanıcının
      girdiği değer TCE'si 0 olan hava boşluklarına yazılır.
   4. Tüm variable'lar kaldırılır (Tools > Remove All Variables). Böylece
      optimizasyonda yalnızca kompanzatör hareket eder, tasarım değişmez.
      Odak/F# gibi solve'lar her sıcaklıkta sistemi kendiliğinden odaklayacağı
      için kalınlık ve radius solve'ları fixed yapılır (pickup'lar korunur).
   5. Kompanzatör:
        - LDE'de varsa: seçilen yüzey kullanılır.
        - Yoksa: kompanzatör yüzeyi seçilen yüzeyden sonra, pickup yüzeyi de
          seçilen yüzeyden sonra eklenir. Pickup yüzeyinin kalınlığı
          kompanzatörden pickup'tır: ölçek -1, offset 0. Böylece kompanzatör
          arasındaki grubu taşır, sonraki yüzeylerin konumu değişmez.
   6. Make Thermal: ZOS-API'de Make Thermal aracı olmadığı için aynı yapı
      elle kurulur (Zemax'in ZOS-API örneği 18'deki yöntem):
        config 1 = nominal sıcaklık, config 2..N+1 = Tmin..Tmax eşit aralıklı.
        TEMP, PRES; yarıçapı olan her yüzey için CRVT, kalınlığı olan her yüzey
        için THIC, asferik katsayılar için PRAM. Config 2..N+1 hücreleri config
        1'den THERMAL PICKUP. Sistemde "Adjust Index to Environment" açılır.
        SDIA, CHZN ve mekanik çap operandları eklenmez, varsa silinir; böylece
        LDE'de fixed olan çaplar her configde aynı kalır.
        Kompanzatörün THIC operandı: config 1 fixed (nominal), diğer configler
        VARIABLE. Pickup yüzeyinin THIC operandı eklenmez (LDE pickup'ı çalışır).
        Operandlar yüzey sırasına göre değil ADA göre sıralanır.
   7. Kompanzatör hareketi sınırı (± mm, 0 = sınır yok): her termal config için
      CONF + CTGT/CTLT operandları ile.
   8. Merit Function Editor temizlenir, Optimization Wizard kullanıcının
      seçtiği image quality / type / reference / rings / arms ile TÜM configler
      için MF kurar. DLS local optimizasyon (cycles kullanıcıdan).
   9. Atermal dosya kaydedilir.
  10. MTF (FFT, polikromatik, tüm fieldler, T ve S) her sıcaklıkta hesaplanır.
      Nominal sıcaklığa göre MTF düşüşü kullanıcının verdiği yüzdeyi aşarsa
      uyarı verilir. İstenirse EFL / toplam boy / son boşluk tablosu eklenir.
  11. Clear aperture: otomatik çaplı her yüzeyin tüm configlerdeki en büyük
      yarı çapı bulunur, istenirse üretilebilirlik payı (mm veya %) YARI ÇAPA
      eklenir ve fixed yapılır. Mekanik yarı çap = CA + chip zone. Kullanıcının
      fixed yaptığı çaplara dokunulmaz. Sonuç "<ad>_ATERMAL_CA" olarak kaydedilir.
  12. PDF rapor + CSV tablolar.

HESAPLAR
  Termal config sıcaklıkları: T_k = Tmin + (k-1)(Tmax-Tmin)/(N-1), k = 1..N
  Kompanzatör hareketi (Δ) = kompanzatör kalınlığı(T) − nominal kalınlık
  MTF düşüşü (%) = (MTF_nominal − MTF_T) / MTF_nominal × 100 (her field, T/S,
  tablo frekansında ayrı)
  CA yarı çapı = max_config(yarı çap) + pay  (pay: mm ya da max × %/100)

ÇIKTILAR (dosyanın klasöründe ATERMAL_ANALIZ/<ad>_<tarih>/)
  <ad>_ATERMAL.zmx      : atermalize edilmiş dosya (tüm termal configler)
  <ad>_ATERMAL_CA.zmx   : aynı dosya, clear aperture çapları fixed
  <ad>_Atermal_Rapor.pdf: A4 rapor
  *.csv                 : kompanzatör hareketi, MTF ve CA tabloları

GEREKENLER
  OpticStudio 2025 R2 (ZOS-API lisansı), Python 3 (64 bit), pythonnet 3,
  numpy, matplotlib:   pip install pythonnet numpy matplotlib
"""

import csv
import datetime
import json
import math
import os
import queue
import re
import sys
import threading
import traceback

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText
except ImportError:  # the report part can still be imported without tkinter
    tk = None

ZOSAPI = None   # set once the connection is made
System = None   # .NET System namespace, set once the connection is made

SETTINGS_FILE = os.path.join(os.path.expanduser("~"), ".zos_atermal_ayarlar.json")
OUTPUT_FOLDER = "ATERMAL_ANALIZ"

# MCE operands that are not created and are removed if present
# (semi-diameter, chip zone, mechanical semi-diameter)
MCE_REMOVE_TYPES = {"SDIA", "CHZN", "MCHI", "MCSD", "MSDI", "MECH"}

# Surface types whose PRAM parameters 1..8 are aspheric coefficients
ASPHERE_TYPES = ("even asphere", "odd asphere")
# Surface types that need no thermal scaling of parameters
PLAIN_TYPES = ("standard", "coordinate break", "even asphere", "odd asphere", "paraxial")

DEFAULTS = {
    "file": "",
    "config": 1,
    "tce_mode": "existing",        # existing | enter
    "housing_tce": 23.6,           # x 1e-6 / C
    "comp_mode": "existing",       # existing | insert
    "comp_surface": 0,
    "comp_after": 0,
    "pickup_after": 0,
    "nominal_temp": 20.0,
    "pressure": 1.0,
    "t_min": -40.0,
    "t_max": 70.0,
    "n_temps": 5,
    "include_pram": True,
    "criterion": "Wavefront",
    "mf_type": "RMS",
    "reference": "Centroid",
    "rings": 3,
    "arms": 6,
    "contrast_freq": 30.0,
    "cycles": "Automatic",
    "comp_limit": 0.0,
    "ca_margin_type": "mm",        # mm | %
    "ca_margin": 0.0,
    "update_mech": True,
    "max_freq": 0.0,
    "table_freqs": "",
    "sample_size": 64,
    "mtf_drop_limit": 10.0,
    "extra_tables": False,
}

CRITERIA = ["Wavefront", "Spot", "Contrast", "Angular"]
MF_TYPES = ["RMS", "PTV"]
REFERENCES = ["Centroid", "Chief Ray", "Unreferenced", "Mean"]
ARMS = [6, 8, 10, 12]
CYCLES = ["Automatic", "1", "5", "10", "50"]
SAMPLE_SIZES = [32, 64, 128, 256]


# =============================================================================
# ZOS-API connection (standalone)
# =============================================================================
class ZosConnection:
    """Standalone OpticStudio instance (same as the official Python boilerplate)."""

    def __init__(self):
        global ZOSAPI, System
        import clr  # pythonnet
        import winreg

        key = winreg.OpenKey(winreg.ConnectRegistry(None, winreg.HKEY_CURRENT_USER),
                             r"Software\Zemax", 0, winreg.KEY_READ)
        zemax_root = winreg.QueryValueEx(key, "ZemaxRoot")[0]
        winreg.CloseKey(key)

        clr.AddReference(os.path.join(os.sep, zemax_root, r"ZOS-API\Libraries\ZOSAPI_NetHelper.dll"))
        import ZOSAPI_NetHelper

        if not ZOSAPI_NetHelper.ZOSAPI_Initializer.Initialize():
            raise RuntimeError("ZOS-API başlatılamadı (OpticStudio kurulumu bulunamadı).")
        zemax_dir = ZOSAPI_NetHelper.ZOSAPI_Initializer.GetZemaxDirectory()

        clr.AddReference(os.path.join(os.sep, zemax_dir, "ZOSAPI.dll"))
        clr.AddReference(os.path.join(os.sep, zemax_dir, "ZOSAPI_Interfaces.dll"))
        import System as _System
        import ZOSAPI as _ZOSAPI
        ZOSAPI = _ZOSAPI
        System = _System

        self.connection = ZOSAPI.ZOSAPI_Connection()
        self.app = self.connection.CreateNewApplication()
        if self.app is None:
            raise RuntimeError("OpticStudio uygulaması başlatılamadı.")
        if not self.app.IsValidLicenseForAPI:
            raise RuntimeError("Lisans ZOS-API kullanımına izin vermiyor.")
        self.system = self.app.PrimarySystem
        if self.system is None:
            raise RuntimeError("Primary system alınamadı.")

    def close(self):
        if self.app is not None:
            try:
                self.app.CloseApplication()
            except Exception:
                pass
            self.app = None


# =============================================================================
# Small ZOS-API helpers
# =============================================================================
def enum_str(value):
    """Name of a .NET enum value (works with pythonnet 2 and 3)."""
    try:
        return str(value.ToString())
    except Exception:
        return str(value)


def net_enum_type(value):
    try:
        t = value.GetType()
        return t if t.IsEnum else None
    except Exception:
        return None


def solve_type(*candidates):
    """ZOSAPI.Editors.SolveType member, found by name."""
    st = ZOSAPI.Editors.SolveType
    for name in candidates:
        if hasattr(st, name):
            return getattr(st, name)
    names = [str(n) for n in System.Enum.GetNames(clr_type(st))]
    for name in candidates:
        for n in names:
            if name.lower() in n.lower():
                return getattr(st, n)
    raise RuntimeError("SolveType bulunamadı: %s" % (candidates,))


def clr_type(py_type):
    import clr
    return clr.GetClrType(py_type)


def solve_sub(solve_data, name):
    """Typed view of a solve (e.g. SurfacePickup, ThermalPickup)."""
    for attr in ("_S_" + name, "S_" + name + "_", "S_" + name):
        try:
            sub = getattr(solve_data, attr)
            if sub is not None:
                return sub
        except Exception:
            pass
    return None


def cell_solve_name(cell):
    try:
        return enum_str(cell.GetSolveData().Type)
    except Exception:
        return "?"


def as_interface(obj, iface):
    try:
        return iface(obj)
    except Exception:
        return obj


def fmt(x, nd=4):
    if x is None:
        return "-"
    try:
        x = float(x)
    except Exception:
        return str(x)
    if math.isnan(x):
        return "-"
    if math.isinf(x) or abs(x) > 1e9:
        return "Sonsuz"
    return ("%." + str(nd) + "f") % x


def get_tce(surf):
    try:
        return float(surf.TCE)
    except Exception:
        pass
    try:
        return float(surf.GetSurfaceCell(ZOSAPI.Editors.LDE.SurfaceColumn.TCE).DoubleValue)
    except Exception:
        return float("nan")


def set_tce(surf, value):
    try:
        surf.TCE = float(value)
    except Exception:
        surf.GetSurfaceCell(ZOSAPI.Editors.LDE.SurfaceColumn.TCE).DoubleValue = float(value)


def surface_cell(surf, column_name):
    return surf.GetSurfaceCell(getattr(ZOSAPI.Editors.LDE.SurfaceColumn, column_name))


def mce_type_name(row):
    name = ""
    try:
        name = enum_str(row.Type)
    except Exception:
        pass
    if not name or name.isdigit():
        try:
            name = str(row.TypeName)
        except Exception:
            pass
    return name.strip().upper()


def read_surfaces(system):
    """Surface list of the current configuration."""
    lde = system.LDE
    n = lde.NumberOfSurfaces
    out = []
    for i in range(n):
        s = lde.GetSurfaceAt(i)
        typ = str(s.TypeName)
        try:
            radius = float(s.Radius)
        except Exception:
            radius = float("inf")
        mat = str(s.Material or "").strip()
        info = {
            "index": i,
            "comment": str(s.Comment or "").strip(),
            "type": typ,
            "radius": radius,
            "thickness": float(s.Thickness),
            "material": mat,
            "tce": get_tce(s),
            "is_stop": bool(s.IsStop),
            "is_object": i == 0,
            "is_image": i == n - 1,
            "is_cb": "coordinate" in typ.lower(),
            "is_air": mat.upper() in ("", "AIR"),
            "thick_solve": cell_solve_name(s.ThicknessCell),
        }
        out.append(info)
    return out


def surface_label(info):
    r = "Sonsuz" if (math.isinf(info["radius"]) or abs(info["radius"]) > 1e9) else "%.3f" % info["radius"]
    t = "Sonsuz" if abs(info["thickness"]) > 1e9 else "%.3f" % info["thickness"]
    tag = "OBJ" if info["is_object"] else ("IMA" if info["is_image"] else ("STO" if info["is_stop"] else ""))
    tag = (" [%s]" % tag) if tag else ""
    mat = info["material"] or "hava"
    com = (" " + info["comment"][:20]) if info["comment"] else ""
    return "S%d%s%s | %s | R=%s | T=%s | %s" % (info["index"], tag, com, info["type"], r, t, mat)


def read_file_info(zos, path):
    """Opens the file (read only, nothing is saved) and returns what the form needs."""
    system = zos.system
    if not system.LoadFile(path, False):
        raise RuntimeError("OpticStudio dosyayı açamadı: %s" % path)
    mce = system.MCE
    n_cfg = int(mce.NumberOfConfigurations)
    mce.SetCurrentConfiguration(1)
    surfaces = read_surfaces(system)
    air = [s for s in surfaces if s["is_air"] and not s["is_object"] and not s["is_image"]]
    with_tce = [s for s in air if not math.isnan(s["tce"]) and abs(s["tce"]) > 0]
    values = sorted({round(s["tce"], 3) for s in with_tce})
    try:
        afocal = bool(system.SystemData.Aperture.AFocalImageSpace)
    except Exception:
        afocal = False
    return {
        "n_configs": n_cfg,
        "surfaces": surfaces,
        "n_air": len(air),
        "n_air_tce": len(with_tce),
        "tce_values": values,
        "afocal": afocal,
        "n_mce_ops": int(mce.NumberOfOperands),
    }


# =============================================================================
# Athermalization job
# =============================================================================
class AthermalJob:
    def __init__(self, zos, cfg, log):
        self.zos = zos
        self.sys = zos.system
        self.cfg = cfg
        self._log = log
        self.res = {"warnings": [], "log": [], "settings": dict(cfg)}

    # ---------------------------------------------------------------- logging
    def log(self, msg):
        self.res["log"].append(msg)
        self._log(msg)

    def warn(self, msg):
        self.res["warnings"].append(msg)
        self.log("UYARI: " + msg)

    def step(self, no, total, text):
        self.log("")
        self.log("=== Adım %d/%d: %s ===" % (no, total, text))

    # ------------------------------------------------------------------- run
    def run(self):
        cfg = self.cfg
        total = 12
        self.step(1, total, "Dosya açılıyor, kopyası oluşturuluyor")
        self.prepare_files()

        self.step(2, total, "Config seçimi")
        self.keep_config()

        self.step(3, total, "TCE (gövde) kontrolü")
        self.apply_tce()

        self.step(4, total, "Variable ve solve temizliği")
        self.clean_variables_and_solves()

        self.step(5, total, "Kompanzatör")
        self.setup_compensator()

        self.step(6, total, "Termal configler (Make Thermal)")
        self.make_thermal()

        self.step(7, total, "Merit function")
        self.build_merit_function()

        self.step(8, total, "Optimizasyon (DLS)")
        self.optimize()
        self.read_compensator()
        self.sys.MCE.SetCurrentConfiguration(1)
        self.save(self.res["ath_path"])

        self.step(9, total, "MTF hesapları")
        self.compute_mtfs()

        if cfg["extra_tables"]:
            self.step(10, total, "Ek tablolar (EFL, toplam boy, son boşluk)")
            self.compute_paraxial()
        else:
            self.step(10, total, "Ek tablolar istenmedi, atlandı")

        self.step(11, total, "Clear aperture dosyası")
        self.make_clear_aperture()

        self.step(12, total, "Rapor")
        write_csv_files(self.res)
        write_report(self.res, self.res["report_path"])
        self.log("Rapor: %s" % self.res["report_path"])
        self.log("BİTTİ.")
        return self.res

    # ------------------------------------------------------------ file setup
    def prepare_files(self):
        src = os.path.abspath(self.cfg["file"])
        if not os.path.isfile(src):
            raise RuntimeError("Dosya bulunamadı: %s" % src)
        base, ext = os.path.splitext(os.path.basename(src))
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = os.path.join(os.path.dirname(src), OUTPUT_FOLDER, "%s_%s" % (base, stamp))
        os.makedirs(out_dir, exist_ok=True)
        ext = ext if ext.lower() in (".zmx", ".zos") else ".zmx"
        self.res.update({
            "src": src,
            "out_dir": out_dir,
            "ath_path": os.path.join(out_dir, base + "_ATERMAL" + ext),
            "ca_path": os.path.join(out_dir, base + "_ATERMAL_CA" + ext),
            "report_path": os.path.join(out_dir, base + "_Atermal_Rapor.pdf"),
            "base": base,
            "date": datetime.datetime.now().strftime("%d.%m.%Y %H:%M"),
        })
        if not self.sys.LoadFile(src, False):
            raise RuntimeError("OpticStudio dosyayı açamadı: %s" % src)
        self.save(self.res["ath_path"])
        self.log("Orijinal dosya: %s (değiştirilmeyecek)" % src)
        self.log("Çalışma kopyası: %s" % self.res["ath_path"])
        try:
            self.res["afocal"] = bool(self.sys.SystemData.Aperture.AFocalImageSpace)
        except Exception:
            self.res["afocal"] = False

    def save(self, path):
        self.sys.SaveAs(path)
        if not os.path.isfile(path):
            raise RuntimeError("Dosya kaydedilemedi: %s" % path)
        self.log("Kaydedildi: %s" % path)

    # ----------------------------------------------------------- configs
    def keep_config(self):
        mce = self.sys.MCE
        n = int(mce.NumberOfConfigurations)
        keep = int(self.cfg["config"])
        self.res["n_configs_orig"] = n
        self.res["config_kept"] = keep
        if n <= 1:
            self.log("Dosyada tek config var.")
            return
        if not 1 <= keep <= n:
            raise RuntimeError("Seçilen config (%d) dosyada yok (config sayısı %d)." % (keep, n))
        mce.SetCurrentConfiguration(keep)
        for c in range(n, 0, -1):
            if c != keep:
                mce.DeleteConfiguration(c)
        if int(mce.NumberOfConfigurations) != 1:
            raise RuntimeError("Configler silinemedi (kalan: %d)." % mce.NumberOfConfigurations)
        mce.SetCurrentConfiguration(1)
        self.log("Config %d tutuldu, diğer %d config silindi." % (keep, n - 1))

    # ----------------------------------------------------------- TCE
    def apply_tce(self):
        lde = self.sys.LDE
        n = lde.NumberOfSurfaces
        air = []
        for i in range(1, n - 1):
            s = lde.GetSurfaceAt(i)
            mat = str(s.Material or "").strip().upper()
            if mat in ("", "AIR"):
                air.append((i, s))
        zero = [(i, s) for i, s in air if not abs(get_tce(s)) > 0]
        if self.cfg["tce_mode"] == "existing":
            self.res["tce_info"] = "LDE'deki mevcut TCE değerleri kullanıldı (%d/%d hava boşluğunda TCE girili)." % (
                len(air) - len(zero), len(air))
            self.log(self.res["tce_info"])
            if zero:
                self.warn("TCE değeri 0 olan hava boşlukları var (S%s): bu boşluklar sıcaklıkla uzamaz." %
                          ", S".join(str(i) for i, _ in zero))
            return
        value = float(self.cfg["housing_tce"])
        changed = []
        for i, s in zero:
            set_tce(s, value)
            if abs(get_tce(s) - value) > 1e-9:
                raise RuntimeError("S%d yüzeyinin TCE değeri yazılamadı." % i)
            changed.append(i)
        self.res["tce_info"] = "Gövde TCE = %.3f e-6/°C, TCE'si 0 olan %d hava boşluğuna yazıldı%s." % (
            value, len(changed), (" (S" + ", S".join(map(str, changed)) + ")") if changed else "")
        self.log(self.res["tce_info"])

    # ----------------------------------------------------------- variables
    def clean_variables_and_solves(self):
        try:
            self.sys.Tools.RemoveAllVariables()
            self.log("Tüm variable'lar kaldırıldı (yalnızca kompanzatör optimize edilecek).")
        except Exception:
            self.log("RemoveAllVariables çalışmadı, variable'lar tek tek fixed yapılıyor.")
            lde = self.sys.LDE
            for i in range(lde.NumberOfSurfaces):
                s = lde.GetSurfaceAt(i)
                for col in ["Radius", "Thickness", "Conic"] + ["Par%d" % k for k in range(1, 17)]:
                    try:
                        c = surface_cell(s, col)
                        if cell_solve_name(c) == "Variable":
                            c.MakeSolveFixed()
                    except Exception:
                        pass

        lde = self.sys.LDE
        n = lde.NumberOfSurfaces
        for i in range(0, n - 1):
            s = lde.GetSurfaceAt(i)
            for col, cell in (("kalınlık", s.ThicknessCell), ("radius", s.RadiusCell)):
                name = cell_solve_name(cell)
                if name in ("Fixed", "Variable", "?") or "Pickup" in name:
                    continue
                cell.MakeSolveFixed()
                self.warn("S%d %s solve'u (%s) fixed yapıldı: solve her sıcaklıkta sistemi kendiliğinden "
                          "düzelteceği için atermal analizde kullanılamaz." % (i, col, name))

    # ----------------------------------------------------------- compensator
    def setup_compensator(self):
        lde = self.sys.LDE
        n = lde.NumberOfSurfaces
        if self.cfg["comp_mode"] == "insert":
            a = int(self.cfg["comp_after"])
            b = int(self.cfg["pickup_after"])
            if not (1 <= a < b <= n - 2):
                raise RuntimeError("Kompanzatör S%d'den, pickup S%d'den sonra eklenemez: 1 ≤ komp < pickup ≤ %d "
                                   "olmalı." % (a, b, n - 2))
            for k in (a, b):
                mat = str(lde.GetSurfaceAt(k).Material or "").strip().upper()
                if mat not in ("", "AIR"):
                    raise RuntimeError("S%d'den sonrası hava değil (%s): kompanzatör/pickup yüzeyi bir hava "
                                       "boşluğuna eklenmeli." % (k, mat))
            comp = a + 1
            s = lde.InsertNewSurfaceAt(comp)
            s.Comment = "ATERMAL KOMP"
            s.Material = ""
            s.Thickness = 0.0
            pick = b + 2           # original b moved to b + 1
            p = lde.InsertNewSurfaceAt(pick)
            p.Comment = "ATERMAL KOMP PICKUP"
            p.Material = ""
            cell = p.ThicknessCell
            sd = cell.CreateSolveType(solve_type("SurfacePickup"))
            sub = solve_sub(sd, "SurfacePickup")
            if sub is None:
                raise RuntimeError("Surface pickup solve'u oluşturulamadı.")
            sub.Surface = comp
            sub.ScaleFactor = -1.0
            sub.Offset = 0.0
            cell.SetSolveData(sd)
            self.sys.UpdateStatus()
            if "Pickup" not in cell_solve_name(cell):
                raise RuntimeError("Pickup yüzeyine solve yazılamadı.")
            self.res["comp_inserted"] = True
            self.res["comp_surface"] = comp
            self.res["pickup_surfaces"] = [pick]
            self.log("Kompanzatör yüzeyi S%d (eski S%d'den sonra) ve pickup yüzeyi S%d (eski S%d'den sonra, "
                     "ölçek -1, offset 0) eklendi." % (comp, a, pick, b))
        else:
            comp = int(self.cfg["comp_surface"])
            if not (1 <= comp <= n - 2):
                raise RuntimeError("Kompanzatör yüzeyi S%d geçersiz." % comp)
            if "Pickup" in cell_solve_name(lde.GetSurfaceAt(comp).ThicknessCell):
                raise RuntimeError("S%d kalınlığı bir pickup: kompanzatör olamaz." % comp)
            picks = []
            for i in range(1, n - 1):
                cell = lde.GetSurfaceAt(i).ThicknessCell
                if "Pickup" in cell_solve_name(cell):
                    sub = solve_sub(cell.GetSolveData(), "SurfacePickup")
                    try:
                        if sub is not None and int(sub.Surface) == comp:
                            picks.append(i)
                    except Exception:
                        pass
            self.res["comp_inserted"] = False
            self.res["comp_surface"] = comp
            self.res["pickup_surfaces"] = picks
            if picks:
                self.log("Kompanzatör S%d; kalınlığını pickup eden yüzey(ler): S%s" % (comp, ", S".join(map(str, picks))))
            else:
                self.log("Kompanzatör S%d; ondan pickup eden yüzey yok (sonraki tüm yüzeyler birlikte hareket eder)." % comp)
        self.res["comp_nominal"] = float(lde.GetSurfaceAt(self.res["comp_surface"]).Thickness)
        self.res["comp_comment"] = str(lde.GetSurfaceAt(self.res["comp_surface"]).Comment or "")
        self.log("Kompanzatör nominal kalınlığı: %.6f mm" % self.res["comp_nominal"])

    # ----------------------------------------------------------- make thermal
    def make_thermal(self):
        cfg = self.cfg
        mce = self.sys.MCE
        lde = self.sys.LDE
        mce.SetCurrentConfiguration(1)

        t_nom = float(cfg["nominal_temp"])
        pres = float(cfg["pressure"])
        nt = int(cfg["n_temps"])
        t1, t2 = float(cfg["t_min"]), float(cfg["t_max"])
        temps = [t1] if nt == 1 else [t1 + k * (t2 - t1) / (nt - 1) for k in range(nt)]
        all_temps = [t_nom] + temps
        self.res["temps"] = all_temps
        self.res["nominal_temp"] = t_nom
        self.res["pressure"] = pres
        self.log("Sıcaklıklar: config 1 = %.2f °C (nominal), termal: %s °C" %
                 (t_nom, ", ".join("%.2f" % t for t in temps)))

        env = self.sys.SystemData.Environment
        env.AdjustIndexToEnvironment = True
        env.Temperature = t_nom
        env.Pressure = pres

        comp = self.res["comp_surface"]
        picks = set(self.res["pickup_surfaces"])

        # 1) operands that were already in the MCE (single configuration now)
        existing = []
        for r in range(1, int(mce.NumberOfOperands) + 1):
            row = mce.GetOperandAt(r)
            name = mce_type_name(row)
            if name in ("", "OFF"):
                continue
            if name in MCE_REMOVE_TYPES:
                self.log("MCE'den kaldırıldı: %s %d" % (name, row.Param1))
                continue
            cell = row.GetOperandCell(1)
            dtype = enum_str(cell.DataType) if hasattr(cell, "DataType") else "Double"
            if dtype == "Integer":
                val = cell.IntegerValue
            elif dtype == "String":
                val = str(cell.Value)
            else:
                val = cell.DoubleValue
            sname = cell_solve_name(cell)
            if sname not in ("Fixed", "Variable", "?"):
                self.warn("Mevcut MCE operandı %s %d: %s solve'u sabit değere çevrildi." % (name, row.Param1, sname))
            existing.append({"type": name, "p": (int(row.Param1), int(row.Param2), int(row.Param3)),
                             "mode": "existing", "value": val, "dtype": dtype})

        # 2) thermal operands
        thermal = [{"type": "TEMP", "p": (0, 0, 0), "mode": "temp"},
                   {"type": "PRES", "p": (0, 0, 0), "mode": "pres"}]
        n = lde.NumberOfSurfaces
        skipped_types = set()
        for i in range(1, n - 1):
            s = lde.GetSurfaceAt(i)
            typ = str(s.TypeName)
            low = typ.lower()
            is_cb = "coordinate" in low
            # curvature
            if not is_cb:
                r = float(s.Radius)
                if not (math.isinf(r) or abs(r) > 1e9 or r == 0):
                    if "Pickup" in cell_solve_name(s.RadiusCell):
                        self.log("S%d radius pickup: CRVT eklenmedi (pickup kaynağı ile değişir)." % i)
                    else:
                        thermal.append({"type": "CRVT", "p": (i, 0, 0), "mode": "thermal", "value": 1.0 / r})
            # thickness
            t = float(s.Thickness)
            if i == comp:
                thermal.append({"type": "THIC", "p": (i, 0, 0), "mode": "comp", "value": t})
            elif i in picks:
                self.log("S%d kalınlığı kompanzatörden pickup: THIC eklenmedi." % i)
            elif "Pickup" in cell_solve_name(s.ThicknessCell):
                self.log("S%d kalınlığı pickup: THIC eklenmedi (pickup kaynağı ile değişir)." % i)
            elif t != 0 and abs(t) < 1e9:
                thermal.append({"type": "THIC", "p": (i, 0, 0), "mode": "thermal", "value": t})
            # aspheric coefficients
            if cfg["include_pram"] and any(a in low for a in ASPHERE_TYPES):
                for k in range(1, 9):
                    try:
                        v = float(surface_cell(s, "Par%d" % k).DoubleValue)
                    except Exception:
                        continue
                    if v != 0:
                        thermal.append({"type": "PRAM", "p": (i, k, 0), "mode": "thermal", "value": v})
            if not any(low.startswith(p) for p in PLAIN_TYPES):
                skipped_types.add("S%d (%s)" % (i, typ))
        if skipped_types:
            self.warn("Şu yüzeylerin özel parametreleri termal olarak ölçeklenmedi, kontrol edin: %s" %
                      ", ".join(sorted(skipped_types)))

        keys = {(o["type"], o["p"]) for o in thermal}
        kept = []
        for o in existing:
            if (o["type"], o["p"]) in keys:
                self.log("Mevcut MCE operandı %s %s termal operand ile değiştirildi." % (o["type"], o["p"][0]))
            else:
                kept.append(o)
        specs = kept + thermal
        # sort by operand NAME (stable: same names stay in surface order)
        specs.sort(key=lambda o: o["type"])

        # 3) rebuild the MCE
        while int(mce.NumberOfOperands) > 1:
            mce.RemoveOperandAt(int(mce.NumberOfOperands))
        while int(mce.NumberOfConfigurations) < len(all_temps):
            mce.AddConfiguration(False)
        ncfg = int(mce.NumberOfConfigurations)
        if ncfg != len(all_temps):
            raise RuntimeError("Config sayısı %d, beklenen %d." % (ncfg, len(all_temps)))

        MCOT = ZOSAPI.Editors.MCE.MultiConfigOperandType
        thermal_st = solve_type("ThermalPickup", "Thermal")
        counts = {}
        self.comp_row = None
        for k, spec in enumerate(specs, start=1):
            row = mce.GetOperandAt(1) if k == 1 else mce.AddOperand()
            if not hasattr(MCOT, spec["type"]):
                raise RuntimeError("MCE operand tipi bulunamadı: %s" % spec["type"])
            row.ChangeType(getattr(MCOT, spec["type"]))
            if mce_type_name(row) != spec["type"]:
                raise RuntimeError("MCE satırı %d %s yapılamadı." % (k, spec["type"]))
            for attr, val in zip(("Param1", "Param2", "Param3"), spec["p"]):
                try:
                    setattr(row, attr, int(val))
                except Exception:
                    if val:
                        raise
            for c in range(1, ncfg + 1):
                cell = row.GetOperandCell(c)
                mode = spec["mode"]
                if mode == "temp":
                    set_fixed(cell, all_temps[c - 1])
                elif mode == "pres":
                    set_fixed(cell, pres)
                elif mode == "existing":
                    set_fixed(cell, spec["value"], spec["dtype"])
                elif mode == "comp":
                    set_fixed(cell, spec["value"])
                    if c > 1:
                        cell.MakeSolveVariable()
                elif c == 1:
                    set_fixed(cell, spec["value"])
                else:
                    sd = cell.CreateSolveType(thermal_st)
                    sub = solve_sub(sd, "ThermalPickup")
                    if sub is not None and hasattr(sub, "Configuration"):
                        sub.Configuration = 1
                    cell.SetSolveData(sd)
                    if "Thermal" not in cell_solve_name(cell):
                        raise RuntimeError("%s %d config %d hücresine thermal pickup yazılamadı." %
                                           (spec["type"], spec["p"][0], c))
            if spec["mode"] == "comp":
                self.comp_row = k
            counts[spec["type"]] = counts.get(spec["type"], 0) + 1

        if self.comp_row is None:
            raise RuntimeError("Kompanzatörün THIC operandı oluşturulamadı.")
        comp_cells = [cell_solve_name(mce.GetOperandAt(self.comp_row).GetOperandCell(c)) for c in range(1, ncfg + 1)]
        if comp_cells[0] == "Variable" or any(x != "Variable" for x in comp_cells[1:]):
            raise RuntimeError("Kompanzatör hücreleri beklenen gibi değil: %s" % comp_cells)

        self.sys.UpdateStatus()
        self.res["mce_counts"] = counts
        self.log("MCE: %d operand, %d config. Operand sayıları: %s" % (
            mce.NumberOfOperands, ncfg, ", ".join("%s=%d" % kv for kv in sorted(counts.items()))))
        self.log("Kompanzatör: MCE satırı %d (THIC %d), config 1 fixed, config 2..%d variable." %
                 (self.comp_row, comp, ncfg))

        # sanity check: a thermal THIC must change with temperature
        for k, spec in enumerate(specs, start=1):
            if spec["type"] == "THIC" and spec["mode"] == "thermal":
                row = mce.GetOperandAt(k)
                v1 = row.GetOperandCell(1).DoubleValue
                vn = row.GetOperandCell(ncfg).DoubleValue
                self.log("Kontrol: THIC %d  %.2f °C: %.6f  →  %.2f °C: %.6f mm" %
                         (spec["p"][0], all_temps[0], v1, all_temps[-1], vn))
                if abs(vn - v1) < 1e-12 and all_temps[-1] != all_temps[0]:
                    self.warn("THIC %d sıcaklıkla değişmiyor: malzeme/TCE verisini kontrol edin." % spec["p"][0])
                break

    # ----------------------------------------------------------- merit function
    def build_merit_function(self):
        cfg = self.cfg
        mfe = self.sys.MFE
        try:
            mfe.DeleteAllRows()
        except Exception:
            while int(mfe.NumberOfOperands) > 1:
                mfe.RemoveOperandAt(int(mfe.NumberOfOperands))
        self.log("Merit Function Editor temizlendi.")

        wiz = None
        for name in ("SEQOptimizationWizard2", "SEQOptimizationWizard"):
            try:
                wiz = getattr(mfe, name)
                if wiz is not None:
                    self.log("Sihirbaz: %s" % name)
                    break
            except Exception:
                wiz = None
        if wiz is None:
            raise RuntimeError("Optimization Wizard'a erişilemedi.")
        props = sorted(p for p in dir(wiz) if p[:1].isupper())
        self.log("Sihirbaz özellikleri: %s" % ", ".join(props))

        crit = cfg["criterion"]
        crit_int = {"Wavefront": 0, "Spot": 1}.get(crit)
        crit_names = {"Wavefront": ["Wavefront"], "Spot": ["Spot", "SpotRadius"],
                      "Contrast": ["Contrast", "MTF"], "Angular": ["AngularRadius", "Angular"]}[crit]
        set_option(wiz, ["Criterion", "Data", "ImageQuality"], crit_names, crit_int, None, self.log, "Image quality")
        set_option(wiz, ["Type", "OptimizationType"], [cfg["mf_type"], "PeakToValley" if cfg["mf_type"] == "PTV" else "RMS"],
                   MF_TYPES.index(cfg["mf_type"]), None, self.log, "Type")
        ref = cfg["reference"]
        ref_names = {"Centroid": ["Centroid"], "Chief Ray": ["ChiefRay", "Chief"],
                     "Unreferenced": ["Unreferenced", "None"], "Mean": ["Mean"]}[ref]
        set_option(wiz, ["Reference"], ref_names, REFERENCES.index(ref), None, self.log, "Reference")
        set_option(wiz, ["PupilIntegrationMethod", "PupilIntegration"], ["GaussianQuadrature", "Gaussian"], 0, None,
                   self.log, "Pupil integration", required=False)
        # an int Ring/Rings property is the drop-down index (0 = 1 ring), an enum is matched by its number
        set_option(wiz, ["Rings", "Ring"], None, int(cfg["rings"]) - 1, int(cfg["rings"]), self.log,
                   "Rings (%d ring; tamsayı ise indeks = ring-1)" % int(cfg["rings"]))
        set_option(wiz, ["Arms", "Arm"], None, ARMS.index(int(cfg["arms"])), int(cfg["arms"]), self.log, "Arms")
        if crit == "Contrast":
            set_number(wiz, ["SpatialFrequency", "Frequency"], float(cfg["contrast_freq"]), self.log, "Frequency")
        set_option(wiz, ["Configuration", "ConfigurationNumber"], ["All", "AllConfigurations"], 0, None, self.log,
                   "Configuration", required=False)
        for name, val in (("UseAllConfigurations", True), ("IsGlassUsed", False), ("IsAirUsed", False)):
            if hasattr(wiz, name):
                try:
                    setattr(wiz, name, val)
                except Exception:
                    pass
        for name in ("StartAt", "OverallWeight"):
            if hasattr(wiz, name):
                try:
                    setattr(wiz, name, 1)
                except Exception:
                    pass
        wiz.Apply()
        n_wiz = int(mfe.NumberOfOperands)
        if n_wiz <= 1:
            raise RuntimeError("Optimization Wizard merit function oluşturmadı.")
        self.log("Sihirbaz %d satırlık merit function oluşturdu (tüm configler)." % n_wiz)
        n_conf = sum(1 for r in range(1, n_wiz + 1) if mfe_type_name(mfe.GetOperandAt(r)) == "CONF")
        if n_conf < len(self.res["temps"]):
            self.warn("Merit function'da %d CONF satırı var, config sayısı %d: sihirbazın 'Configuration' "
                      "ayarı 'All' olmamış olabilir." % (n_conf, len(self.res["temps"])))

        limit = float(cfg["comp_limit"])
        self.res["comp_limit"] = limit
        if limit > 0:
            MOT = ZOSAPI.Editors.MFE.MeritOperandType
            col = ZOSAPI.Editors.MFE.MeritColumn
            comp = self.res["comp_surface"]
            t0 = self.res["comp_nominal"]
            for c in range(2, len(self.res["temps"]) + 1):
                row = mfe.AddOperand()
                row.ChangeType(MOT.CONF)
                row.GetOperandCell(col.Param1).IntegerValue = c
                for typ, target in ((MOT.CTGT, t0 - limit), (MOT.CTLT, t0 + limit)):
                    row = mfe.AddOperand()
                    row.ChangeType(typ)
                    row.GetOperandCell(col.Param1).IntegerValue = comp
                    row.Target = target
                    row.Weight = 1.0
            self.log("Kompanzatör hareket sınırı ±%.4f mm: CTGT/CTLT operandları eklendi." % limit)
        else:
            self.log("Kompanzatör hareketi sınırlandırılmadı.")
        self.res["mf_rows"] = int(mfe.NumberOfOperands)
        self.res["mf_settings"] = "%s, %s, %s, %d ring, %d arm%s" % (
            crit, cfg["mf_type"], ref, int(cfg["rings"]), int(cfg["arms"]),
            (", %.3f cyc/mm" % float(cfg["contrast_freq"])) if crit == "Contrast" else "")

    # ----------------------------------------------------------- optimize
    def optimize(self):
        opt = self.sys.Tools.OpenLocalOptimization()
        if opt is None:
            raise RuntimeError("Local optimization açılamadı (başka bir araç açık olabilir).")
        try:
            OPT = ZOSAPI.Tools.Optimization
            opt.Algorithm = OPT.OptimizationAlgorithm.DampedLeastSquares
            cyc = str(self.cfg["cycles"])
            cyc_map = {"Automatic": "Automatic", "1": "Fixed_1_Cycle", "5": "Fixed_5_Cycles",
                       "10": "Fixed_10_Cycles", "50": "Fixed_50_Cycles"}
            opt.Cycles = getattr(OPT.OptimizationCycles, cyc_map.get(cyc, "Automatic"))
            try:
                opt.NumberOfCores = max(1, os.cpu_count() or 1)
            except Exception:
                pass
            mf0 = float(opt.InitialMeritFunction)
            self.log("DLS başladı (cycles: %s). Başlangıç MF = %.6g" % (cyc, mf0))
            opt.RunAndWaitForCompletion()
            mf1 = float(opt.CurrentMeritFunction)
        finally:
            opt.Close()
        self.res["mf_initial"] = mf0
        self.res["mf_final"] = mf1
        self.log("Optimizasyon bitti. Son MF = %.6g" % mf1)

    def read_compensator(self):
        mce = self.sys.MCE
        row = mce.GetOperandAt(self.comp_row)
        ncfg = int(mce.NumberOfConfigurations)
        vals = [float(row.GetOperandCell(c).DoubleValue) for c in range(1, ncfg + 1)]
        t0 = self.res["comp_nominal"]
        self.res["comp_values"] = vals
        self.res["comp_delta"] = [v - t0 for v in vals]
        for T, v in zip(self.res["temps"], vals):
            self.log("  %8.2f °C : kompanzatör = %.6f mm   Δ = %+.6f mm" % (T, v, v - t0))
        lim = self.res.get("comp_limit", 0)
        if lim > 0:
            for T, d in zip(self.res["temps"], self.res["comp_delta"]):
                if abs(d) >= lim * 0.999:
                    self.warn("%.2f °C'de kompanzatör hareket sınırına dayandı (Δ = %+.4f mm)." % (T, d))

    # ----------------------------------------------------------- MTF
    def compute_mtfs(self):
        mce = self.sys.MCE
        temps = self.res["temps"]
        cfg = self.cfg
        freq = None
        T_all, S_all, labels, diff = [], [], None, None
        for c in range(1, len(temps) + 1):
            mce.SetCurrentConfiguration(c)
            self.sys.UpdateStatus()
            x, T, S, lab, d = compute_mtf(self.sys, float(cfg["max_freq"]), int(cfg["sample_size"]))
            if freq is None:
                freq, labels, diff = x, lab, d
            else:
                T = [interp(freq, x, t) for t in T]
                S = [interp(freq, x, s) for s in S]
            if len(T) != len(labels):
                raise RuntimeError("Config %d MTF field sayısı farklı." % c)
            T_all.append(T)
            S_all.append(S)
            self.log("  MTF config %d (%.2f °C) hesaplandı." % (c, temps[c - 1]))
        mce.SetCurrentConfiguration(1)

        unit = "cyc/mrad" if self.res.get("afocal") else "cyc/mm"
        fmax = freq[-1]
        tf = parse_freqs(cfg["table_freqs"])
        if not tf:
            tf = [fmax / 2.0, fmax]
        tf = [f for f in tf if 0 <= f <= fmax * (1 + 1e-9)]
        if not tf:
            tf = [fmax / 2.0, fmax]
        self.res["mtf"] = {"freq": freq, "T": T_all, "S": S_all, "labels": labels, "diff": diff, "unit": unit}
        self.res["table_freqs"] = tf
        self.log("MTF frekans aralığı 0 - %.3f %s, tablo frekansları: %s" % (fmax, unit, ", ".join("%.3f" % f for f in tf)))

        limit = float(cfg["mtf_drop_limit"])
        rows, warns = [], []
        for c, temp in enumerate(temps):
            for fi, lab in enumerate(labels):
                for f in tf:
                    t = interp1(f, freq, T_all[c][fi])
                    s = interp1(f, freq, S_all[c][fi])
                    tn = interp1(f, freq, T_all[0][fi])
                    sn = interp1(f, freq, S_all[0][fi])
                    dt = drop_pct(tn, t)
                    ds = drop_pct(sn, s)
                    rows.append([c + 1, temp, lab, f, t, s, dt, ds])
                    if c > 0:
                        for name, d in (("T", dt), ("S", ds)):
                            if d is not None and d > limit:
                                warns.append("%.2f °C, %s, %s, %.2f %s: MTF düşüşü %%%.1f (sınır %%%.1f)" %
                                             (temp, lab, name, f, unit, d, limit))
        self.res["mtf_rows"] = rows
        self.res["mtf_warnings"] = warns
        if warns:
            self.warn("%d noktada MTF düşüşü %%%.1f sınırını aşıyor (ayrıntı raporda)." % (len(warns), limit))
        else:
            self.log("Tüm sıcaklıklarda MTF düşüşü %%%.1f sınırının içinde." % limit)

    # ----------------------------------------------------------- paraxial extras
    def compute_paraxial(self):
        mce = self.sys.MCE
        mfe = self.sys.MFE
        MOT = ZOSAPI.Editors.MFE.MeritOperandType
        lde = self.sys.LDE
        last = lde.NumberOfSurfaces - 2
        rows = []
        for c, temp in enumerate(self.res["temps"], start=1):
            mce.SetCurrentConfiguration(c)
            self.sys.UpdateStatus()
            efl = float(mfe.GetOperandValue(MOT.EFFL, 0, 0, 0, 0, 0, 0, 0, 0))
            totr = float(mfe.GetOperandValue(MOT.TOTR, 0, 0, 0, 0, 0, 0, 0, 0))
            gap = float(lde.GetSurfaceAt(last).Thickness)
            rows.append([c, temp, efl, totr, gap, self.res["comp_values"][c - 1]])
        mce.SetCurrentConfiguration(1)
        self.res["paraxial"] = rows
        self.res["last_surface"] = last
        self.log("EFL / toplam boy / son boşluk tablosu hesaplandı.")

    # ----------------------------------------------------------- clear aperture
    def make_clear_aperture(self):
        cfg = self.cfg
        mce = self.sys.MCE
        lde = self.sys.LDE
        n = lde.NumberOfSurfaces
        ncfg = int(mce.NumberOfConfigurations)
        try:
            ap_type = enum_str(self.sys.SystemData.Aperture.ApertureType)
        except Exception:
            ap_type = ""

        targets, skipped = [], []
        for i in range(1, n - 1):
            s = lde.GetSurfaceAt(i)
            if "coordinate" in str(s.TypeName).lower():
                continue
            sname = cell_solve_name(s.SemiDiameterCell)
            if sname != "Automatic":
                skipped.append((i, "çap solve'u %s, dokunulmadı" % sname))
                continue
            if bool(s.IsStop) and "FloatByStopSize" in ap_type:
                skipped.append((i, "stop (Float by Stop Size), dokunulmadı"))
                continue
            targets.append(i)

        maxima = {i: (-1.0, 0) for i in targets}
        for c in range(1, ncfg + 1):
            mce.SetCurrentConfiguration(c)
            self.sys.UpdateStatus()
            for i in targets:
                sd = float(lde.GetSurfaceAt(i).SemiDiameter)
                if sd > maxima[i][0]:
                    maxima[i] = (sd, c)
        mce.SetCurrentConfiguration(1)
        self.sys.UpdateStatus()

        self.save(self.res["ca_path"])   # from here on the CA file is edited
        margin = float(cfg["ca_margin"])
        mtype = cfg["ca_margin_type"]
        rows = []
        for i in targets:
            s = lde.GetSurfaceAt(i)
            mx, c = maxima[i]
            add = margin if mtype == "mm" else mx * margin / 100.0
            ca = mx + add
            s.SemiDiameterCell.MakeSolveFixed()
            s.SemiDiameter = ca
            mech_new = None
            if cfg["update_mech"]:
                try:
                    chip = float(s.ChipZone)
                except Exception:
                    chip = 0.0
                mcell = surface_cell(s, "MechanicalSemiDiameter")
                old = float(mcell.DoubleValue)
                mech_new = ca + chip
                if cell_solve_name(mcell) == "Fixed" and old > mech_new:
                    mech_new = old
                    self.log("S%d mekanik yarı çap (fixed, %.4f) zaten büyük, korundu." % (i, old))
                mcell.MakeSolveFixed()
                mcell.DoubleValue = mech_new
            rows.append([i, str(s.Comment or ""), mx, c, self.res["temps"][c - 1], add, ca, mech_new])
        self.sys.UpdateStatus()
        for r in rows:
            got = float(lde.GetSurfaceAt(r[0]).SemiDiameter)
            if abs(got - r[6]) > 1e-6:
                raise RuntimeError("S%d clear aperture yazılamadı (istenen %.4f, okunan %.4f)." % (r[0], r[6], got))
        self.sys.SaveAs(self.res["ca_path"])
        self.log("Clear aperture dosyası kaydedildi: %s" % self.res["ca_path"])
        self.res["ca_rows"] = rows
        self.res["ca_skipped"] = skipped
        self.res["ca_margin_text"] = ("+%.4f mm" % margin) if mtype == "mm" else ("+%%%.2f" % margin)
        self.log("%d yüzeyin yarı çapı fixed yapıldı (pay %s, yarı çapa eklendi); %d yüzeye dokunulmadı." %
                 (len(rows), self.res["ca_margin_text"], len(skipped)))


def set_fixed(cell, value, dtype="Double"):
    try:
        cell.MakeSolveFixed()
    except Exception:
        pass
    if dtype == "Integer":
        cell.IntegerValue = int(value)
    elif dtype == "String":
        cell.Value = str(value)
    else:
        cell.DoubleValue = float(value)


def mfe_type_name(row):
    try:
        return enum_str(row.Type).strip().upper()
    except Exception:
        return ""


def set_option(obj, prop_names, enum_names, int_value, digit, log, label, required=True):
    """Sets a wizard option that may be an int or an enum, depending on the API version."""
    for name in prop_names:
        try:
            if not hasattr(obj, name):
                continue
            cur = getattr(obj, name)
        except Exception:
            continue
        if isinstance(cur, bool):
            continue
        etype = net_enum_type(cur)
        if etype is None:
            if int_value is None:
                raise RuntimeError("%s: bu API sürümünde '%s' tamsayı, seçim desteklenmiyor." % (label, name))
            setattr(obj, name, int(int_value))
            log("  %s: %s = %d" % (label, name, int(int_value)))
            return True
        names = [str(x) for x in System.Enum.GetNames(etype)]
        pick = None
        if digit is not None:
            for x in names:
                if re.findall(r"\d+", x) == [str(digit)]:
                    pick = x
                    break
        if pick is None and enum_names:
            low = {x.lower(): x for x in names}
            for cand in enum_names:
                if cand.lower() in low:
                    pick = low[cand.lower()]
                    break
            if pick is None:
                for cand in enum_names:
                    for x in names:
                        if cand.lower() in x.lower():
                            pick = x
                            break
                    if pick:
                        break
        if pick is None:
            raise RuntimeError("%s: '%s' seçeneği bulunamadı. Mevcut seçenekler: %s" %
                               (label, enum_names or digit, ", ".join(names)))
        try:
            setattr(obj, name, getattr(type(cur), pick))
        except Exception:
            setattr(obj, name, System.Enum.Parse(etype, pick))
        log("  %s: %s = %s" % (label, name, enum_str(getattr(obj, name))))
        return True
    if required:
        raise RuntimeError("%s: sihirbazda %s özelliği yok." % (label, " / ".join(prop_names)))
    return False


def set_number(obj, prop_names, value, log, label):
    for name in prop_names:
        if hasattr(obj, name):
            setattr(obj, name, value)
            log("  %s: %s = %s" % (label, name, getattr(obj, name)))
            return
    raise RuntimeError("%s: sihirbazda %s özelliği yok." % (label, " / ".join(prop_names)))


# =============================================================================
# MTF helpers
# =============================================================================
def compute_mtf(system, max_freq, sample):
    """FFT MTF of the current configuration: all fields, all wavelengths."""
    mtf = system.Analyses.New_FftMtf()
    try:
        st = mtf.GetSettings()
        if not hasattr(st, "MaximumFrequency"):
            st = as_interface(st, ZOSAPI.Analysis.Settings.Mtf.IAS_FftMtf)
        st.MaximumFrequency = float(max_freq)
        st.SampleSize = getattr(ZOSAPI.Analysis.SampleSizes, "S_%dx%d" % (sample, sample))
        st.Wavelength.UseAllWavelengths()
        st.Field.UseAllFields()
        try:
            st.ShowDiffractionLimit = True
        except Exception:
            pass
        mtf.ApplyAndWaitForCompletion()
        results = mtf.GetResults()
        x_ref, T, S, labels, diff = None, [], [], [], None
        for k in range(int(results.NumberOfDataSeries)):
            ds = results.GetDataSeries(k)
            desc = str(ds.Description or "").strip()
            x = [float(v) for v in ds.XData.Data]
            y = matrix_to_list(ds.YData.Data, len(x))
            t = [r[0] for r in y]
            s = [r[1] if len(r) > 1 else r[0] for r in y]
            if x_ref is None:
                x_ref = x
            else:
                t, s = interp(x_ref, x, t), interp(x_ref, x, s)
            if "diff" in desc.lower():
                diff = (t, s)
                continue
            T.append(t)
            S.append(s)
            labels.append(desc or ("Field %d" % (len(labels) + 1)))
        if not T:
            raise RuntimeError("MTF sonucu boş.")
        return x_ref, T, S, labels, diff
    finally:
        mtf.Close()


def matrix_to_list(data, n_x):
    """.NET double[,] (or double[]) to a list of rows, one row per frequency."""
    try:
        r, c = int(data.GetLength(0)), int(data.GetLength(1))
        m = [[float(data[i, j]) for j in range(c)] for i in range(r)]
    except Exception:
        m = [[float(v)] for v in data]
        r, c = len(m), 1
    if r != n_x and c == n_x:
        m = [[m[i][j] for i in range(r)] for j in range(c)]
    return m


def interp1(x0, xs, ys):
    if x0 <= xs[0]:
        return ys[0]
    for k in range(1, len(xs)):
        if x0 <= xs[k]:
            x1, x2 = xs[k - 1], xs[k]
            if x2 == x1:
                return ys[k]
            return ys[k - 1] + (ys[k] - ys[k - 1]) * (x0 - x1) / (x2 - x1)
    return ys[-1]


def interp(x_new, xs, ys):
    return [interp1(v, xs, ys) for v in x_new]


def drop_pct(nominal, value):
    if nominal is None or nominal <= 1e-6:
        return None
    return (nominal - value) / nominal * 100.0


def parse_freqs(text):
    out = []
    for part in re.split(r"[;,\s]+", str(text or "").strip()):
        if part:
            out.append(float(part.replace(",", ".")))
    return out


# =============================================================================
# Outputs: CSV and PDF
# =============================================================================
def write_csv_files(res):
    d = res["out_dir"]
    base = res["base"]
    with open(os.path.join(d, base + "_Kompanzator_Hareketi.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Config", "Sicaklik (C)", "Kompanzator kalinligi (mm)", "Hareket (mm)"])
        for c, (t, v, dv) in enumerate(zip(res["temps"], res["comp_values"], res["comp_delta"]), start=1):
            w.writerow([c, "%.3f" % t, "%.6f" % v, "%+.6f" % dv])
    with open(os.path.join(d, base + "_MTF.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Config", "Sicaklik (C)", "Field", "Frekans (%s)" % res["mtf"]["unit"],
                    "MTF T", "MTF S", "Dusus T (%)", "Dusus S (%)"])
        for r in res["mtf_rows"]:
            w.writerow([r[0], "%.3f" % r[1], r[2], "%.4f" % r[3], "%.4f" % r[4], "%.4f" % r[5],
                        fmt(r[6], 2), fmt(r[7], 2)])
    with open(os.path.join(d, base + "_ClearAperture.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Yuzey", "Yorum", "Max yari cap (mm)", "Max config", "Sicaklik (C)", "Pay (mm)",
                    "CA yari cap (mm)", "Mekanik yari cap (mm)"])
        for r in res["ca_rows"]:
            w.writerow([r[0], r[1], "%.4f" % r[2], r[3], "%.2f" % r[4], "%.4f" % r[5], "%.4f" % r[6], fmt(r[7])])
    if res.get("paraxial"):
        with open(os.path.join(d, base + "_EFL_Boy.csv"), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Config", "Sicaklik (C)", "EFL (mm)", "Toplam boy (mm)", "Son bosluk (mm)", "Kompanzator (mm)"])
            for r in res["paraxial"]:
                w.writerow([r[0], "%.3f" % r[1], "%.6f" % r[2], "%.6f" % r[3], "%.6f" % r[4], "%.6f" % r[5]])


def write_report(res, pdf_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    A4 = (8.27, 11.69)
    page = {"no": 0}
    title_font = {"fontsize": 15, "fontweight": "bold"}

    def new_page(title):
        fig = plt.figure(figsize=A4)
        page["no"] += 1
        fig.text(0.5, 0.965, title, ha="center", va="top", **title_font)
        fig.text(0.5, 0.015, "%s  |  Atermal analiz raporu  |  sayfa %d" % (res["base"], page["no"]),
                 ha="center", fontsize=7, color="0.4")
        return fig

    def text_pages(pdf, title, lines, size=9, per_page=62):
        chunks = [lines[i:i + per_page] for i in range(0, len(lines), per_page)] or [[]]
        for k, chunk in enumerate(chunks):
            fig = new_page(title + (" (devam)" if k else ""))
            y = 0.92
            for ln in chunk:
                bold = ln.startswith("## ")
                fig.text(0.07, y, ln[3:] if bold else ln, fontsize=size + (1.5 if bold else 0),
                         fontweight="bold" if bold else "normal", va="top", family="DejaVu Sans")
                y -= 0.0142 * (size / 9.0) * (1.25 if bold else 1)
            pdf.savefig(fig)
            plt.close(fig)

    def table_pages(pdf, title, header, rows, col_w=None, per_page=40, note=None):
        chunks = [rows[i:i + per_page] for i in range(0, len(rows), per_page)] or [[]]
        for k, chunk in enumerate(chunks):
            fig = new_page(title + (" (devam)" if k else ""))
            if note and k == 0:
                fig.text(0.07, 0.925, note, fontsize=8.5, va="top", wrap=True)
            ax = fig.add_axes([0.05, 0.05, 0.9, 0.85])
            ax.axis("off")
            if chunk:
                tb = ax.table(cellText=chunk, colLabels=header, loc="upper center", cellLoc="center",
                              colWidths=col_w)
                tb.auto_set_font_size(False)
                tb.set_fontsize(7.5)
                tb.scale(1, 1.25)
                for (r, c), cell in tb.get_celld().items():
                    if r == 0:
                        cell.set_facecolor("#dfe6ee")
                        cell.set_text_props(fontweight="bold")
            pdf.savefig(fig)
            plt.close(fig)

    st = res["settings"]
    mtf = res["mtf"]
    unit = mtf["unit"]
    temps = res["temps"]
    labels = mtf["labels"]

    with PdfPages(pdf_path) as pdf:
        # ---- page 1: summary
        L = []
        L.append("## Dosyalar")
        L.append("Orijinal (değiştirilmedi): %s" % os.path.basename(res["src"]))
        L.append("Atermal dosya: %s" % os.path.basename(res["ath_path"]))
        L.append("Clear aperture dosyası: %s" % os.path.basename(res["ca_path"]))
        L.append("Klasör: %s" % res["out_dir"])
        L.append("Tarih: %s" % res["date"])
        L.append("")
        L.append("## Ayarlar")
        if res.get("n_configs_orig", 1) > 1:
            L.append("Config: %d. config kullanıldı, diğer %d config silindi." % (res["config_kept"], res["n_configs_orig"] - 1))
        else:
            L.append("Config: dosyada tek config vardı.")
        L.append("Sıcaklık: nominal %.2f °C, aralık %.2f … %.2f °C, %d termal config (toplam %d config), basınç %.3f atm"
                 % (res["nominal_temp"], min(temps[1:]), max(temps[1:]), len(temps) - 1, len(temps), res["pressure"]))
        L.append("TCE: %s" % res.get("tce_info", "-"))
        comp_txt = "S%d" % res["comp_surface"]
        if res.get("comp_inserted"):
            comp_txt += " (eklendi), pickup yüzeyi S%d (ölçek -1, offset 0)" % res["pickup_surfaces"][0]
        elif res["pickup_surfaces"]:
            comp_txt += " (mevcut), pickup: S%s" % ", S".join(map(str, res["pickup_surfaces"]))
        else:
            comp_txt += " (mevcut)"
        L.append("Kompanzatör: %s, nominal kalınlık %.6f mm" % (comp_txt, res["comp_nominal"]))
        L.append("Hareket sınırı: %s" % (("±%.4f mm" % res["comp_limit"]) if res.get("comp_limit", 0) > 0 else "yok"))
        L.append("Merit function: %s, tüm configler (%d satır)" % (res.get("mf_settings", "-"), res.get("mf_rows", 0)))
        L.append("Optimizasyon: DLS, cycles %s. MF %.6g → %.6g" % (st["cycles"], res["mf_initial"], res["mf_final"]))
        L.append("MTF: FFT, polikromatik, tüm fieldler, 0 - %.3f %s, örnekleme %dx%d" %
                 (mtf["freq"][-1], unit, int(st["sample_size"]), int(st["sample_size"])))
        L.append("MTF düşüş uyarı sınırı: %%%.1f (nominal sıcaklığa göre)" % float(st["mtf_drop_limit"]))
        L.append("Clear aperture payı: %s (yarı çapa eklendi)" % res.get("ca_margin_text", "-"))
        L.append("")
        L.append("## Kompanzatör hareketi")
        L.append("%-8s %12s %22s %20s" % ("Config", "Sıcaklık °C", "Kalınlık (mm)", "Hareket Δ (mm)"))
        for c, (t, v, dv) in enumerate(zip(temps, res["comp_values"], res["comp_delta"]), start=1):
            L.append("%-8d %12.2f %22.6f %+20.6f" % (c, t, v, dv))
        dmin, dmax = min(res["comp_delta"]), max(res["comp_delta"])
        L.append("Toplam hareket aralığı: %+.4f … %+.4f mm (strok %.4f mm)" % (dmin, dmax, dmax - dmin))
        L.append("")
        L.append("## Uyarılar")
        if res["warnings"]:
            for w in res["warnings"]:
                L.extend(wrap("• " + w, 110))
        else:
            L.append("Uyarı yok.")
        text_pages(pdf, "Atermalizasyon Raporu - Özet", L, size=8.5)

        # ---- page: compensator motion and MTF vs temperature
        fig = new_page("Kompanzatör hareketi ve sıcaklıkla MTF")
        ax = fig.add_axes([0.12, 0.57, 0.8, 0.33])
        order = sorted(range(len(temps)), key=lambda k: temps[k])
        ax.plot([temps[k] for k in order], [res["comp_delta"][k] * 1000 for k in order], "o-", color="#1f4e79")
        ax.axvline(res["nominal_temp"], color="0.6", ls="--", lw=0.8)
        ax.set_xlabel("Sıcaklık (°C)")
        ax.set_ylabel("Kompanzatör hareketi Δ (µm)")
        ax.set_title("Kompanzatör hareketi (S%d, nominale göre)" % res["comp_surface"], fontsize=10)
        ax.grid(alpha=0.3)
        ax2 = fig.add_axes([0.12, 0.10, 0.8, 0.36])
        colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
        for j, f in enumerate(res["table_freqs"]):
            worst = []
            for c in order:
                vals = [interp1(f, mtf["freq"], mtf["T"][c][fi]) for fi in range(len(labels))] + \
                       [interp1(f, mtf["freq"], mtf["S"][c][fi]) for fi in range(len(labels))]
                worst.append(min(vals))
            ax2.plot([temps[k] for k in order], worst, "o-", color=colors[j % len(colors)],
                     label="%.2f %s" % (f, unit))
        ax2.axvline(res["nominal_temp"], color="0.6", ls="--", lw=0.8)
        ax2.set_xlabel("Sıcaklık (°C)")
        ax2.set_ylabel("En kötü MTF (tüm fieldler, T ve S)")
        ax2.set_ylim(0, 1)
        ax2.set_title("Sıcaklıkla en kötü MTF", fontsize=10)
        ax2.grid(alpha=0.3)
        ax2.legend(fontsize=8)
        pdf.savefig(fig)
        plt.close(fig)

        # ---- MTF curves, 6 temperatures per page
        per = 6
        for p0 in range(0, len(temps), per):
            fig = new_page("MTF eğrileri (düz: T, kesikli: S)")
            idx = list(range(p0, min(p0 + per, len(temps))))
            for k, c in enumerate(idx):
                ax = fig.add_axes([0.08 + (k % 2) * 0.47, 0.66 - (k // 2) * 0.305, 0.39, 0.24])
                for fi, lab in enumerate(labels):
                    col = colors[fi % len(colors)]
                    ax.plot(mtf["freq"], mtf["T"][c][fi], "-", color=col, lw=1, label=lab)
                    ax.plot(mtf["freq"], mtf["S"][c][fi], "--", color=col, lw=1)
                if mtf["diff"]:
                    ax.plot(mtf["freq"], mtf["diff"][0], ":", color="k", lw=0.8, label="Kırınım limiti")
                ax.set_ylim(0, 1)
                ax.set_xlim(0, mtf["freq"][-1])
                ax.set_title("Config %d: %.2f °C%s" % (c + 1, temps[c], " (nominal)" if c == 0 else ""), fontsize=9)
                ax.set_xlabel("Frekans (%s)" % unit, fontsize=8)
                ax.set_ylabel("MTF", fontsize=8)
                ax.tick_params(labelsize=7)
                ax.grid(alpha=0.3)
                if k == 0:
                    ax.legend(fontsize=6, loc="lower left")
            pdf.savefig(fig)
            plt.close(fig)

        # ---- MTF table
        header = ["Config", "Sıc. °C", "Field", "Frek. (%s)" % unit, "MTF T", "MTF S", "Düşüş T %", "Düşüş S %"]
        rows = [[r[0], "%.2f" % r[1], r[2][:28], "%.2f" % r[3], "%.3f" % r[4], "%.3f" % r[5], fmt(r[6], 1), fmt(r[7], 1)]
                for r in res["mtf_rows"]]
        table_pages(pdf, "MTF tablosu", header, rows, col_w=[0.07, 0.08, 0.3, 0.11, 0.09, 0.09, 0.1, 0.1],
                    note="Düşüş = (MTF nominal − MTF) / MTF nominal × 100, nominal = config 1 (%.2f °C)." % res["nominal_temp"])
        if res["mtf_warnings"]:
            text_pages(pdf, "MTF düşüş uyarıları (sınır %%%.1f)" % float(st["mtf_drop_limit"]),
                       ["• " + w for w in res["mtf_warnings"]], size=8.5)

        # ---- paraxial (optional)
        if res.get("paraxial"):
            header = ["Config", "Sıc. °C", "EFL (mm)", "Toplam boy (mm)", "Son boşluk S%d (mm)" % res["last_surface"],
                      "Kompanzatör (mm)"]
            n0 = res["paraxial"][0]
            rows = [[r[0], "%.2f" % r[1], "%.5f (%+.5f)" % (r[2], r[2] - n0[2]), "%.5f (%+.5f)" % (r[3], r[3] - n0[3]),
                     "%.5f (%+.5f)" % (r[4], r[4] - n0[4]), "%.5f" % r[5]] for r in res["paraxial"]]
            table_pages(pdf, "EFL, toplam boy ve son boşluk", header, rows,
                        col_w=[0.08, 0.09, 0.22, 0.22, 0.22, 0.15], note="Parantez içi: nominal config'e göre fark.")

        # ---- clear aperture
        header = ["Yüzey", "Yorum", "Max yarı çap", "Config (°C)", "Pay", "CA yarı çap", "Mek. yarı çap"]
        rows = [["S%d" % r[0], r[1][:18], "%.4f" % r[2], "%d (%.1f)" % (r[3], r[4]), "%.4f" % r[5], "%.4f" % r[6], fmt(r[7])]
                for r in res["ca_rows"]]
        note = ("Tüm configlerdeki en büyük yarı çap + pay (%s, yarı çapa eklendi), fixed yapıldı. Mekanik yarı çap = "
                "CA + chip zone. Birimler mm." % res.get("ca_margin_text", "-"))
        table_pages(pdf, "Clear aperture", header, rows, col_w=[0.08, 0.2, 0.14, 0.14, 0.1, 0.14, 0.14], note=note)
        if res.get("ca_skipped"):
            text_pages(pdf, "Clear aperture: dokunulmayan yüzeyler",
                       ["S%d: %s" % (i, why) for i, why in res["ca_skipped"]], size=9)

        # ---- log
        text_pages(pdf, "İşlem günlüğü", [ln for msg in res["log"] for ln in wrap(msg, 120)], size=7, per_page=80)


def wrap(text, width):
    out = []
    for para in str(text).split("\n"):
        line = ""
        for word in para.split(" "):
            if len(line) + len(word) + 1 > width and line:
                out.append(line)
                line = "   " + word
            else:
                line = (line + " " + word) if line else word
        out.append(line)
    return out


# =============================================================================
# ZOS worker thread: every ZOS-API call runs on this one thread
# =============================================================================
class ZosWorker(threading.Thread):
    def __init__(self, ui_queue):
        super().__init__(daemon=True)
        self.jobs = queue.Queue()
        self.ui = ui_queue
        self.zos = None

    def log(self, msg):
        self.ui.put(("log", msg))

    def run(self):
        while True:
            item = self.jobs.get()
            if item is None:
                break
            func, tag = item
            try:
                if self.zos is None:
                    self.log("OpticStudio başlatılıyor (standalone)...")
                    self.zos = ZosConnection()
                    self.log("OpticStudio bağlantısı hazır.")
                result = func(self.zos)
                self.ui.put((tag, result, None))
            except Exception as exc:
                self.ui.put((tag, None, "%s\n\n%s" % (exc, traceback.format_exc())))
        if self.zos is not None:
            self.zos.close()

    def submit(self, func, tag):
        self.jobs.put((func, tag))

    def stop(self):
        self.jobs.put(None)


# =============================================================================
# GUI
# =============================================================================
class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("ZOS-API Atermal Analiz ve Atermalizasyon")
        self.root.geometry("1280x900")
        self.ui = queue.Queue()
        self.worker = ZosWorker(self.ui)
        self.worker.start()
        self.info = None
        self.surface_labels = []
        self.loaded_path = ""
        self.busy = False

        s = load_settings()
        self.v = {}
        for k, val in s.items():
            if isinstance(val, bool):
                self.v[k] = tk.BooleanVar(value=val)
            else:
                self.v[k] = tk.StringVar(value=str(val))
        self.v["comp_surface_lbl"] = tk.StringVar()
        self.v["comp_after_lbl"] = tk.StringVar()
        self.v["pickup_after_lbl"] = tk.StringVar()
        self.v["config_lbl"] = tk.StringVar()

        self.build()
        self.update_states()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(100, self.poll)
        if s.get("file") and os.path.isfile(s["file"]):
            self.log("Son dosya: %s ('Dosyayı Oku' ile yükleyin)" % s["file"])

    # ---------------------------------------------------------------- layout
    def build(self):
        root = self.root
        main = ttk.Frame(root, padding=6)
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=1)
        main.columnconfigure(1, weight=1)
        main.rowconfigure(1, weight=1)

        left = ttk.Frame(main)
        right = ttk.Frame(main)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 0))

        # 1. file and config
        f = ttk.LabelFrame(left, text="1. Dosya ve config", padding=6)
        f.pack(fill="x", pady=3)
        ttk.Entry(f, textvariable=self.v["file"], width=45).grid(row=0, column=0, columnspan=2, sticky="we")
        ttk.Button(f, text="Seç...", command=self.choose_file).grid(row=0, column=2, padx=2)
        ttk.Button(f, text="Dosyayı Oku", command=self.load_file).grid(row=0, column=3, padx=2)
        self.file_info = ttk.Label(f, text="Dosya henüz okunmadı.", foreground="#555")
        self.file_info.grid(row=1, column=0, columnspan=4, sticky="w", pady=2)
        ttk.Label(f, text="Atermal yapılacak config:").grid(row=2, column=0, sticky="w")
        self.cb_config = ttk.Combobox(f, textvariable=self.v["config_lbl"], state="disabled", width=20)
        self.cb_config.grid(row=2, column=1, sticky="w")
        ttk.Label(f, text="(diğer configler kopyada silinir)", foreground="#555").grid(row=2, column=2, columnspan=2, sticky="w")
        f.columnconfigure(1, weight=1)

        # 2. TCE
        f = ttk.LabelFrame(left, text="2. Gövde TCE (hava boşlukları)", padding=6)
        f.pack(fill="x", pady=3)
        self.tce_info = ttk.Label(f, text="-", foreground="#555")
        self.tce_info.grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Radiobutton(f, text="TCE girili, mevcut değerleri kullan", variable=self.v["tce_mode"], value="existing",
                        command=self.update_states).grid(row=1, column=0, columnspan=4, sticky="w")
        ttk.Radiobutton(f, text="Girili değil, şu değeri gir:", variable=self.v["tce_mode"], value="enter",
                        command=self.update_states).grid(row=2, column=0, sticky="w")
        self.e_tce = ttk.Entry(f, textvariable=self.v["housing_tce"], width=10)
        self.e_tce.grid(row=2, column=1, sticky="w")
        ttk.Label(f, text="× 1e-6 /°C (Al ≈ 23.6, çelik ≈ 11.5, Ti ≈ 8.6, invar ≈ 1.2); TCE'si 0 olan hava "
                          "boşluklarına yazılır", foreground="#555", wraplength=380).grid(row=2, column=2, sticky="w")

        # 3. compensator
        f = ttk.LabelFrame(left, text="3. Atermal kompanzatör", padding=6)
        f.pack(fill="x", pady=3)
        ttk.Radiobutton(f, text="LDE'de belli (yüzey ve pickup mevcut)", variable=self.v["comp_mode"], value="existing",
                        command=self.update_states).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(f, text="Kompanzatör yüzeyi:").grid(row=1, column=0, sticky="w", padx=(18, 0))
        self.cb_comp = ttk.Combobox(f, textvariable=self.v["comp_surface_lbl"], state="disabled", width=50)
        self.cb_comp.grid(row=1, column=1, sticky="we")
        ttk.Radiobutton(f, text="Belli değil, eklensin", variable=self.v["comp_mode"], value="insert",
                        command=self.update_states).grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(f, text="Komp yüzeyi bu yüzeyden sonra:").grid(row=3, column=0, sticky="w", padx=(18, 0))
        self.cb_after = ttk.Combobox(f, textvariable=self.v["comp_after_lbl"], state="disabled", width=50)
        self.cb_after.grid(row=3, column=1, sticky="we")
        ttk.Label(f, text="Pickup yüzeyi bu yüzeyden sonra:").grid(row=4, column=0, sticky="w", padx=(18, 0))
        self.cb_pick = ttk.Combobox(f, textvariable=self.v["pickup_after_lbl"], state="disabled", width=50)
        self.cb_pick.grid(row=4, column=1, sticky="we")
        ttk.Label(f, text="Pickup: kompanzatör kalınlığı × (−1), offset 0. Yüzey numaraları dosyanın şu anki halidir.",
                  foreground="#555").grid(row=5, column=0, columnspan=2, sticky="w", padx=(18, 0))
        f.columnconfigure(1, weight=1)

        # 4. temperature
        f = ttk.LabelFrame(left, text="4. Sıcaklık (Make Thermal)", padding=6)
        f.pack(fill="x", pady=3)
        self.entry_row(f, 0, "Nominal sıcaklık (°C):", "nominal_temp", "Basınç (atm):", "pressure")
        self.entry_row(f, 1, "Min sıcaklık (°C):", "t_min", "Max sıcaklık (°C):", "t_max")
        ttk.Label(f, text="Termal config sayısı:").grid(row=2, column=0, sticky="w")
        ttk.Spinbox(f, from_=1, to=50, textvariable=self.v["n_temps"], width=8,
                    command=self.update_states).grid(row=2, column=1, sticky="w")
        ttk.Checkbutton(f, text="Asferik katsayılar da ölçeklensin (PRAM)", variable=self.v["include_pram"]).grid(
            row=2, column=2, columnspan=2, sticky="w")
        self.temp_preview = ttk.Label(f, text="", foreground="#555", wraplength=560)
        self.temp_preview.grid(row=3, column=0, columnspan=4, sticky="w")
        for k in ("nominal_temp", "t_min", "t_max", "n_temps"):
            self.v[k].trace_add("write", lambda *a: self.update_states())

        # 5. merit function
        f = ttk.LabelFrame(right, text="5. Merit function (Optimization Wizard, tüm configler)", padding=6)
        f.pack(fill="x", pady=3)
        self.combo_row(f, 0, "Image quality:", "criterion", CRITERIA, "Type:", "mf_type", MF_TYPES)
        self.combo_row(f, 1, "Reference:", "reference", REFERENCES, "Arms:", "arms", [str(a) for a in ARMS])
        ttk.Label(f, text="Rings:").grid(row=2, column=0, sticky="w")
        ttk.Spinbox(f, from_=1, to=20, textvariable=self.v["rings"], width=8).grid(row=2, column=1, sticky="w")
        ttk.Label(f, text="Contrast frekansı:").grid(row=2, column=2, sticky="w")
        self.e_cfreq = ttk.Entry(f, textvariable=self.v["contrast_freq"], width=10)
        self.e_cfreq.grid(row=2, column=3, sticky="w")
        ttk.Label(f, text="Merit Function Editor önce tamamen temizlenir.", foreground="#555").grid(
            row=3, column=0, columnspan=4, sticky="w")

        # 6. optimization
        f = ttk.LabelFrame(right, text="6. Optimizasyon", padding=6)
        f.pack(fill="x", pady=3)
        ttk.Label(f, text="Algoritma: DLS (local)").grid(row=0, column=0, sticky="w")
        ttk.Label(f, text="Cycles:").grid(row=0, column=2, sticky="w")
        ttk.Combobox(f, textvariable=self.v["cycles"], values=CYCLES, state="readonly", width=12).grid(
            row=0, column=3, sticky="w")
        ttk.Label(f, text="Komp. hareket sınırı ± (mm):").grid(row=1, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["comp_limit"], width=10).grid(row=1, column=1, sticky="w")
        ttk.Label(f, text="0 = sınır yok", foreground="#555").grid(row=1, column=2, columnspan=2, sticky="w")
        ttk.Label(f, text="Yalnızca kompanzatör optimize edilir; dosyadaki diğer variable'lar kaldırılır.",
                  foreground="#555", wraplength=470).grid(row=2, column=0, columnspan=4, sticky="w")

        # 7. clear aperture
        f = ttk.LabelFrame(right, text="7. Clear aperture (tüm configlerin max çapı)", padding=6)
        f.pack(fill="x", pady=3)
        ttk.Label(f, text="Üretilebilirlik payı:").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["ca_margin"], width=10).grid(row=0, column=1, sticky="w")
        ttk.Radiobutton(f, text="mm", variable=self.v["ca_margin_type"], value="mm").grid(row=0, column=2, sticky="w")
        ttk.Radiobutton(f, text="% (yarı çapın)", variable=self.v["ca_margin_type"], value="%").grid(
            row=0, column=3, sticky="w")
        ttk.Label(f, text="Pay YARI ÇAPA eklenir (0 = pay yok). Fixed çaplara dokunulmaz.", foreground="#555",
                  wraplength=470).grid(
            row=1, column=0, columnspan=4, sticky="w")
        ttk.Checkbutton(f, text="Mekanik yarı çap = CA + chip zone olarak güncellensin", variable=self.v["update_mech"]).grid(
            row=2, column=0, columnspan=4, sticky="w")

        # 8. report
        f = ttk.LabelFrame(right, text="8. Rapor (PDF)", padding=6)
        f.pack(fill="x", pady=3)
        ttk.Label(f, text="MTF max frekans:").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["max_freq"], width=10).grid(row=0, column=1, sticky="w")
        ttk.Label(f, text="cyc/mm (afokal: cyc/mrad); 0 = varsayılan", foreground="#555").grid(
            row=0, column=2, sticky="w", padx=(8, 0))
        ttk.Label(f, text="Tablo frekansları:").grid(row=1, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["table_freqs"], width=10).grid(row=1, column=1, sticky="w")
        ttk.Label(f, text="örn. 10; 20; 33 (boş: max/2, max)", foreground="#555").grid(
            row=1, column=2, sticky="w", padx=(8, 0))
        ttk.Label(f, text="MTF örnekleme:").grid(row=2, column=0, sticky="w")
        ttk.Combobox(f, textvariable=self.v["sample_size"], values=[str(x) for x in SAMPLE_SIZES], state="readonly",
                     width=8).grid(row=2, column=1, sticky="w")
        ttk.Label(f, text="İzin verilen düşüş (%):").grid(row=3, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["mtf_drop_limit"], width=10).grid(row=3, column=1, sticky="w")
        ttk.Label(f, text="nominale göre, aşılırsa uyarı", foreground="#555").grid(
            row=3, column=2, sticky="w", padx=(8, 0))
        ttk.Checkbutton(f, text="Ek tablolar: EFL, toplam boy, son boşluk (yavaşlatabilir)",
                        variable=self.v["extra_tables"]).grid(row=4, column=0, columnspan=3, sticky="w")

        # run
        f = ttk.Frame(right, padding=(0, 8))
        f.pack(fill="x")
        self.btn_run = ttk.Button(f, text="ÇALIŞTIR", command=self.run)
        self.btn_run.pack(side="left", ipadx=20, ipady=4)
        self.progress = ttk.Progressbar(f, mode="indeterminate", length=220)
        self.progress.pack(side="left", padx=10)
        self.status = ttk.Label(f, text="Hazır.")
        self.status.pack(side="left")

        # log
        lf = ttk.LabelFrame(main, text="İşlem günlüğü", padding=4)
        lf.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(4, 0))
        self.logbox = ScrolledText(lf, height=12, font=("Consolas", 9))
        self.logbox.pack(fill="both", expand=True)

    def entry_row(self, f, r, l1, k1, l2, k2):
        ttk.Label(f, text=l1).grid(row=r, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v[k1], width=10).grid(row=r, column=1, sticky="w")
        ttk.Label(f, text=l2).grid(row=r, column=2, sticky="w", padx=(12, 0))
        ttk.Entry(f, textvariable=self.v[k2], width=10).grid(row=r, column=3, sticky="w")

    def combo_row(self, f, r, l1, k1, v1, l2, k2, v2):
        ttk.Label(f, text=l1).grid(row=r, column=0, sticky="w")
        cb = ttk.Combobox(f, textvariable=self.v[k1], values=v1, state="readonly", width=14)
        cb.grid(row=r, column=1, sticky="w")
        cb.bind("<<ComboboxSelected>>", lambda e: self.update_states())
        ttk.Label(f, text=l2).grid(row=r, column=2, sticky="w", padx=(12, 0))
        ttk.Combobox(f, textvariable=self.v[k2], values=v2, state="readonly", width=10).grid(row=r, column=3, sticky="w")

    # ---------------------------------------------------------------- state
    def update_states(self):
        loaded = self.info is not None and not self.busy
        cm = self.v["comp_mode"].get()
        self.cb_comp.configure(state="readonly" if loaded and cm == "existing" else "disabled")
        self.cb_after.configure(state="readonly" if loaded and cm == "insert" else "disabled")
        self.cb_pick.configure(state="readonly" if loaded and cm == "insert" else "disabled")
        self.e_tce.configure(state="normal" if self.v["tce_mode"].get() == "enter" else "disabled")
        self.e_cfreq.configure(state="normal" if self.v["criterion"].get() == "Contrast" else "disabled")
        multi = loaded and self.info["n_configs"] > 1
        self.cb_config.configure(state="readonly" if multi else "disabled")
        try:
            t1, t2 = float(self.v["t_min"].get()), float(self.v["t_max"].get())
            n = int(self.v["n_temps"].get())
            tn = float(self.v["nominal_temp"].get())
            temps = [t1] if n == 1 else [t1 + k * (t2 - t1) / (n - 1) for k in range(n)]
            self.temp_preview.configure(text="Config 1: %.2f °C (nominal)   |   Config 2..%d: %s °C" % (
                tn, n + 1, ", ".join("%.1f" % t for t in temps)))
        except Exception:
            self.temp_preview.configure(text="")

    # ---------------------------------------------------------------- actions
    def log(self, msg):
        self.logbox.insert("end", msg + "\n")
        self.logbox.see("end")

    def set_busy(self, busy, text=""):
        self.busy = busy
        self.btn_run.configure(state="disabled" if busy else "normal")
        if busy:
            self.progress.start(12)
        else:
            self.progress.stop()
        self.status.configure(text=text)
        self.update_states()

    def choose_file(self):
        path = filedialog.askopenfilename(title="Zemax dosyası seç",
                                          filetypes=[("Zemax", "*.zmx *.ZMX *.zos *.ZOS"), ("Tümü", "*.*")])
        if path:
            self.v["file"].set(path)
            self.load_file()

    def load_file(self):
        path = self.v["file"].get().strip()
        if not os.path.isfile(path):
            messagebox.showerror("Dosya", "Dosya bulunamadı:\n%s" % path)
            return
        self.set_busy(True, "Dosya okunuyor...")
        self.log("Dosya okunuyor: %s" % path)
        self.worker.submit(lambda zos: read_file_info(zos, path), "info")

    def on_info(self, info):
        self.info = info
        surfs = info["surfaces"]
        self.surface_labels = [surface_label(s) for s in surfs]
        inner = self.surface_labels[1:-1]
        self.cb_comp.configure(values=inner)
        self.cb_after.configure(values=inner)
        self.cb_pick.configure(values=inner)
        for key, lbl_key in (("comp_surface", "comp_surface_lbl"), ("comp_after", "comp_after_lbl"),
                             ("pickup_after", "pickup_after_lbl")):
            try:
                i = int(self.v[key].get())
            except Exception:
                i = 0
            self.v[lbl_key].set(self.surface_labels[i] if 1 <= i <= len(surfs) - 2 else "")
        n = info["n_configs"]
        self.cb_config.configure(values=["Config %d" % c for c in range(1, n + 1)])
        try:
            c = int(self.v["config"].get())
        except Exception:
            c = 1
        self.v["config_lbl"].set("Config %d" % (c if 1 <= c <= n else 1))
        self.file_info.configure(text="%d yüzey, %d config, %d MCE operandı%s" % (
            len(surfs), n, info["n_mce_ops"], ", AFOKAL" if info["afocal"] else ""))
        if info["n_air_tce"] == 0:
            t = "Hava boşluklarında TCE girili DEĞİL (%d hava boşluğunun hiçbirinde)." % info["n_air"]
            self.v["tce_mode"].set("enter")
        else:
            t = "TCE girili: %d/%d hava boşluğunda (değerler: %s)." % (
                info["n_air_tce"], info["n_air"], ", ".join("%g" % x for x in info["tce_values"]))
        self.tce_info.configure(text=t)
        self.log("Dosya okundu: " + self.file_info.cget("text"))
        self.log(t)

    def collect(self):
        cfg = {}
        for k, d in DEFAULTS.items():
            var = self.v.get(k)
            if var is None:
                cfg[k] = d
                continue
            val = var.get()
            if isinstance(d, bool):
                cfg[k] = bool(val)
            elif isinstance(d, (int, float)):
                txt = str(val).strip().replace(",", ".")
                try:
                    cfg[k] = int(txt) if isinstance(d, int) else float(txt)
                except ValueError:
                    raise ValueError("'%s' alanı sayı olmalı (girilen: %s)." % (k, val))
            else:
                cfg[k] = val
        cfg["file"] = cfg["file"].strip()
        lbl_index = {lbl: i for i, lbl in enumerate(self.surface_labels)}
        for key, lbl_key in (("comp_surface", "comp_surface_lbl"), ("comp_after", "comp_after_lbl"),
                             ("pickup_after", "pickup_after_lbl")):
            cfg[key] = lbl_index.get(self.v[lbl_key].get(), 0)
        m = re.search(r"\d+", self.v["config_lbl"].get())
        cfg["config"] = int(m.group()) if m else 1
        return cfg

    def validate(self, cfg):
        if self.info is None:
            return "Önce dosyayı okuyun ('Dosyayı Oku')."
        if os.path.abspath(cfg["file"]) != os.path.abspath(self.loaded_path):
            return "Dosya yolu değişti: 'Dosyayı Oku' ile yeniden okuyun."
        surfs = self.info["surfaces"]
        if cfg["comp_mode"] == "existing":
            if cfg["comp_surface"] < 1:
                return "Kompanzatör yüzeyini seçin."
        else:
            a, b = cfg["comp_after"], cfg["pickup_after"]
            if a < 1 or b < 1:
                return "Kompanzatör ve pickup yüzeylerinin ekleneceği yerleri seçin."
            if b <= a:
                return "Pickup yüzeyi kompanzatör yüzeyinden SONRA eklenmeli."
            for k in (a, b):
                if not surfs[k]["is_air"]:
                    return "S%d'den sonrası hava değil (%s): yüzey bir hava boşluğuna eklenmeli." % (k, surfs[k]["material"])
        if cfg["t_max"] <= cfg["t_min"] and cfg["n_temps"] > 1:
            return "Max sıcaklık min sıcaklıktan büyük olmalı."
        if not 1 <= cfg["n_temps"] <= 50:
            return "Termal config sayısı 1-50 arası olmalı."
        if cfg["pressure"] < 0:
            return "Basınç negatif olamaz."
        if cfg["tce_mode"] == "enter" and cfg["housing_tce"] == 0:
            return "Gövde TCE değeri 0 olamaz."
        if cfg["comp_limit"] < 0 or cfg["ca_margin"] < 0 or cfg["max_freq"] < 0 or cfg["mtf_drop_limit"] < 0:
            return "Sınır, pay, frekans ve düşüş değerleri negatif olamaz."
        if cfg["criterion"] == "Contrast" and cfg["contrast_freq"] <= 0:
            return "Contrast kriteri için frekans girin."
        try:
            parse_freqs(cfg["table_freqs"])
        except ValueError:
            return "Tablo frekansları okunamadı (örnek: 10; 20; 33)."
        return None

    def run(self):
        try:
            cfg = self.collect()
        except ValueError as exc:
            messagebox.showerror("Giriş hatası", str(exc))
            return
        err = self.validate(cfg)
        if err:
            messagebox.showerror("Giriş hatası", err)
            return
        save_settings(cfg)
        self.set_busy(True, "Atermalizasyon çalışıyor...")
        self.log("")
        self.log("#" * 70)
        log = lambda msg: self.ui.put(("log", msg))
        self.worker.submit(lambda zos: AthermalJob(zos, cfg, log).run(), "run")

    def poll(self):
        try:
            while True:
                item = self.ui.get_nowait()
                if item[0] == "log":
                    self.log(item[1])
                    continue
                tag, result, err = item
                self.set_busy(False, "Hazır.")
                if err:
                    self.log("HATA: " + err)
                    messagebox.showerror("Hata", err.split("\n\n")[0])
                    if tag == "info":
                        self.info = None
                    self.update_states()
                elif tag == "info":
                    self.loaded_path = self.v["file"].get().strip()
                    self.on_info(result)
                    self.update_states()
                elif tag == "run":
                    n_w = len(result["warnings"])
                    messagebox.showinfo("Bitti", "Atermalizasyon tamamlandı.%s\n\nKlasör:\n%s\n\n%s\n%s\n%s" % (
                        ("\n%d uyarı var (raporda)." % n_w) if n_w else "", result["out_dir"],
                        os.path.basename(result["ath_path"]), os.path.basename(result["ca_path"]),
                        os.path.basename(result["report_path"])))
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def on_close(self):
        try:
            save_settings(self.collect())
        except Exception:
            pass
        if self.busy and not messagebox.askyesno("Çıkış", "İşlem sürüyor. Yine de kapatılsın mı?"):
            return
        self.worker.stop()
        self.worker.join(timeout=10)
        self.root.destroy()

    def mainloop(self):
        self.root.mainloop()


def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
        for k in s:
            if k in saved:
                s[k] = saved[k]
    except Exception:
        pass
    return s


def save_settings(cfg):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump({k: cfg.get(k, v) for k, v in DEFAULTS.items()}, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def main():
    if tk is None:
        print("tkinter bulunamadı: Python'u tkinter ile kurun.")
        sys.exit(1)
    App().mainloop()


if __name__ == "__main__":
    main()
