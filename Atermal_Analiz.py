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
   2. Seçilen config tutulur (MakeSingleConfiguration), diğer configler ve
      Multi-Configuration Editor'deki TÜM operandlar silinir: tek config.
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
   6. Termal configler OpticStudio'nun kendi MAKE THERMAL aracıyla kurulur
      (MCE.RunTool_MakeThermal; "Sort By Surface" kapalı):
        config 1 = nominal sıcaklık (sistemin Environment sıcaklığı),
        config 2..N+1 = Tmin..Tmax. Binary 2 vb. yüzeylerin parametreleri,
        GLSS operandları dahil her şey Make Thermal'in yaptığı gibidir.
        TEMP ve PRES en üst satırlardadır.
        SDIA, CHZN, MCSD (mekanik çap) operandları kullanıcı isterse kalır,
        istemezse silinir; silinirse LDE'de fixed olan çaplar her configde
        aynı kalır.
        Kompanzatörün THIC operandı (Make Thermal koyar): config 1 fixed
        (nominal), diğer configler VARIABLE. Kompanzatörden pickup eden
        yüzeyin THIC'ini Make Thermal koymaz; LDE pickup'ı çalışır.
   7. Kompanzatör hareketi sınırı (± mm, 0 = sınır yok): her termal config için
      CONF + CTGT/CTLT operandları ile.
   8. Merit Function Editor temizlenir, Optimization Wizard kullanıcının
      seçtiği image quality / type / reference / rings / arms / Assume Axial
      Symmetry ile TÜM configler ve TÜM fieldler için MF kurar. DLS local optimizasyon (cycles kullanıcıdan).
   9. Atermal dosya kaydedilir.
  10. MTF (FFT, polikromatik, tüm fieldler, T ve S) her sıcaklıkta hesaplanır.
      Nominal sıcaklığa göre MTF düşüşü (mutlak ya da oransal) kullanıcının sınırını aşarsa
      uyarı verilir. İstenirse EFL / toplam boy / son boşluk tablosu eklenir.
  11. Clear aperture: atermal dosyanın kopyasında, NOMİNAL tasarımda çapı fixed
      olmayan yüzeylere OpticStudio'nun "Maximum" semi-diameter solve'u verilir:
      çap, tüm configler içindeki en büyük yarı çap olur. Bu değere istenirse
      üretilebilirlik payı (mm veya %) eklenir ve fixed yapılır; mekanik yarı
      çap = CA + chip zone. Sonra yalnızca config 1 (nominal) bırakılır, diğer
      configler, MCE operandları ve onların MF satırları silinir. Nominal
      tasarımda fixed olan çaplara dokunulmaz. Sonuç "<ad>_ATERMAL_CA".
  12. PDF rapor + CSV tablolar.

HESAPLAR
  Termal config sıcaklıkları: T_k = Tmin + (k-1)(Tmax-Tmin)/(N-1), k = 1..N
  Kompanzatör hareketi (Δ) = kompanzatör kalınlığı(T) − nominal kalınlık
  MTF düşüşü (her field, T/S ve tablo frekansında ayrı; kullanıcı seçer):
    mutlak (varsayılan) = (MTF_nominal − MTF_T) × 100       [MTF puanı, MTF max 1]
    oransal             = (MTF_nominal − MTF_T) / MTF_nominal × 100   [%]
    örnek: 0.50 → 0.40  mutlak 10 puan, oransal %20
  tablo frekansında ayrı)
  CA yarı çapı = max_config(yarı çap) + pay  (pay: mm ya da max × %/100)

ÇIKTILAR (dosyanın klasöründe ATERMAL_ANALIZ/<ad>_<tarih>/)
  <ad>_ATERMAL.zmx      : atermalize edilmiş dosya (tüm termal configler)
  <ad>_ATERMAL_CA.zmx   : tek config (nominal), clear aperture çapları fixed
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
    "keep_diameter_ops": False,    # keep SDIA / CHZN / MCSD from Make Thermal
    "criterion": "Wavefront",
    "mf_type": "RMS",
    "reference": "Centroid",
    "rings": 3,
    "arms": 6,
    "contrast_freq": 30.0,
    "axial_symmetry": False,
    "cycles": "Automatic",
    "comp_limit": 0.0,
    "ca_margin_type": "mm",        # mm | %
    "ca_margin": 0.0,
    "update_mech": True,
    "max_freq": 0.0,
    "table_freqs": "",
    "sample_size": 64,
    "mtf_drop_limit": 10.0,
    "mtf_drop_mode": "absolute",   # absolute: MTF points (x100) | relative: % of nominal MTF
    "extra_tables": False,
}

CRITERIA = ["Wavefront", "Spot", "Contrast", "Angular"]
MF_TYPES = ["RMS", "PTV"]
REFERENCES = ["Centroid", "Chief Ray", "Unreferenced"]
ARMS = [6, 8, 10, 12]
CYCLES = ["Automatic", "1", "5", "10", "50"]
SAMPLE_SIZES = [32, 64, 128, 256]


# =============================================================================
# ZOS-API connection (standalone)
# =============================================================================
class ZosConnection:
    """Standalone OpticStudio instance (shared connection: zos_common.baglan)."""

    def __init__(self):
        global ZOSAPI, System
        import zos_common as zc
        self.zc = zc
        self.app = zc.baglan("standalone")
        import System as _System
        ZOSAPI = zc.ZOSAPI
        System = _System
        self.system = self.app.PrimarySystem
        if self.system is None:
            raise RuntimeError("Primary system alınamadı.")

    def close(self):
        if self.app is not None:
            self.zc.kapat(self.app)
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
        """Keeps the chosen configuration only and empties the MCE (single config, no operands)."""
        mce = self.sys.MCE
        n = int(mce.NumberOfConfigurations)
        keep = int(self.cfg["config"])
        self.res["n_configs_orig"] = n
        self.res["config_kept"] = keep
        if not 1 <= keep <= n:
            raise RuntimeError("Seçilen config (%d) dosyada yok (config sayısı %d)." % (keep, n))
        n_ops = int(mce.NumberOfOperands)
        mce.SetCurrentConfiguration(keep)
        mce.MakeSingleConfiguration()
        while int(mce.NumberOfOperands) > 1:
            mce.RemoveOperandAt(int(mce.NumberOfOperands))
        if int(mce.NumberOfOperands) == 1 and mce_type_name(mce.GetOperandAt(1)) not in ("", "MOFF", "OFF"):
            mce.RemoveOperandAt(1)
        if int(mce.NumberOfConfigurations) != 1:
            raise RuntimeError("Tek config'e indirilemedi (kalan: %d)." % mce.NumberOfConfigurations)
        if n > 1:
            self.log("Config %d tutuldu, diğer %d config silindi." % (keep, n - 1))
        else:
            self.log("Dosyada tek config vardı.")
        self.log("Multi-Configuration Editor temizlendi (%d operand silindi): tek config." % n_ops)

        # semi-diameters that are NOT fixed in the nominal design: these get the clear aperture later
        lde = self.sys.LDE
        free, fixed = [], []
        for i in range(1, lde.NumberOfSurfaces - 1):
            (fixed if cell_solve_name(lde.GetSurfaceAt(i).SemiDiameterCell) == "Fixed" else free).append(i)
        self.res["sd_free"] = free
        self.res["sd_fixed_nominal"] = fixed
        self.log("Nominal tasarımda çapı fixed OLMAYAN yüzeyler: %s; fixed olanlar: %s" % (
            ", ".join("S%d" % i for i in free) or "-", ", ".join("S%d" % i for i in fixed) or "-"))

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
            # surface numbers of the nominal design after the two insertions (new surfaces are free too)
            self.res["sd_free"] = sorted([i + (i > a) + (i > b) for i in self.res["sd_free"]] + [comp, pick])
            self.res["sd_fixed_nominal"] = [i + (i > a) + (i > b) for i in self.res["sd_fixed_nominal"]]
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
        """OpticStudio's own Make Thermal (MCE.RunTool_MakeThermal), then the compensator."""
        cfg = self.cfg
        mce = self.sys.MCE
        mce.SetCurrentConfiguration(1)

        t_nom = float(cfg["nominal_temp"])
        pres = float(cfg["pressure"])
        nt = int(cfg["n_temps"])
        t1, t2 = float(cfg["t_min"]), float(cfg["t_max"])

        # Make Thermal takes the nominal temperature/pressure from the system environment
        env = self.sys.SystemData.Environment
        env.AdjustIndexToEnvironment = True
        env.Temperature = t_nom
        env.Pressure = pres

        # Only one configuration is left, so the "use existing / delete existing" choice of the
        # dialog does not apply. Make Thermal also adds THIC for the compensator (even at 0) and
        # leaves out the THIC of surfaces that pick up their thickness.
        mce.RunTool_MakeThermal(0, nt, t1, t2, False)
        self.sys.UpdateStatus()
        ncfg = int(mce.NumberOfConfigurations)
        if ncfg != nt + 1:
            raise RuntimeError("Make Thermal %d config oluşturdu, beklenen %d (nominal + %d termal)." %
                               (ncfg, nt + 1, nt))

        rows = self.mce_rows()
        temp_row = next((r for r, (name, _) in rows.items() if name == "TEMP"), None)
        if temp_row is None:
            raise RuntimeError("Make Thermal sonrası MCE'de TEMP operandı yok.")
        trow = mce.GetOperandAt(temp_row)
        temps = [float(trow.GetOperandCell(c).DoubleValue) for c in range(1, ncfg + 1)]
        self.res["temps"] = temps
        self.res["nominal_temp"] = temps[0]
        self.res["pressure"] = pres
        self.log("Make Thermal (OpticStudio): %d config, sort by surface kapalı. Sıcaklıklar: %s °C" %
                 (ncfg, ", ".join("%.2f" % t for t in temps)))
        if abs(temps[0] - t_nom) > 1e-6:
            self.warn("Nominal config sıcaklığı %.2f °C (istenen %.2f °C)." % (temps[0], t_nom))

        # TEMP and PRES at the top (Make Thermal normally puts them there already)
        self.move_to_top(["TEMP", "PRES"])

        # SDIA / CHZN / mechanical semi-diameter operands: kept or removed (user option)
        if not cfg["keep_diameter_ops"]:
            removed = []
            for r in range(int(mce.NumberOfOperands), 0, -1):
                row = mce.GetOperandAt(r)
                name = mce_type_name(row)
                if name in MCE_REMOVE_TYPES:
                    removed.append("%s %d" % (name, row.Param1))
                    mce.RemoveOperandAt(r)
            self.log("SDIA/CHZN/mekanik çap operandları silindi (%d satır): LDE'deki fixed çaplar her "
                     "config'te aynı kalır." % len(removed))
        else:
            self.log("SDIA/CHZN/mekanik çap operandları Make Thermal'in koyduğu gibi bırakıldı.")

        # safety net only: Make Thermal already leaves these out / puts the compensator THIC in
        for r in range(int(mce.NumberOfOperands), 0, -1):
            row = mce.GetOperandAt(r)
            if mce_type_name(row) == "THIC" and int(row.Param1) in self.res["pickup_surfaces"]:
                mce.RemoveOperandAt(r)
                self.log("THIC %d (kompanzatör pickup yüzeyi) MCE'den silindi: LDE pickup'ı (-1 × komp) geçerli."
                         % int(row.Param1))

        self.setup_comp_operand(ncfg)

        counts = {}
        for name, _ in self.mce_rows().values():
            counts[name] = counts.get(name, 0) + 1
        self.res["mce_counts"] = counts
        self.sys.UpdateStatus()
        self.log("MCE: %d operand, %d config. Operand sayıları: %s" % (
            mce.NumberOfOperands, ncfg, ", ".join("%s=%d" % kv for kv in sorted(counts.items()))))

    def mce_rows(self):
        mce = self.sys.MCE
        out = {}
        for r in range(1, int(mce.NumberOfOperands) + 1):
            row = mce.GetOperandAt(r)
            out[r] = (mce_type_name(row), int(row.Param1))
        return out

    def move_to_top(self, names):
        """Moves the given operands (in this order) to the top rows, keeping their cells."""
        mce = self.sys.MCE
        ncfg = int(mce.NumberOfConfigurations)
        for pos, name in enumerate(names, start=1):
            rows = self.mce_rows()
            r = next((k for k, (n, _) in rows.items() if n == name), None)
            if r is None or r == pos:
                continue
            src = mce.GetOperandAt(r)
            vals = [float(src.GetOperandCell(c).DoubleValue) for c in range(1, ncfg + 1)]
            mce.RemoveOperandAt(r)
            row = mce.InsertNewOperandAt(pos)
            row.ChangeType(getattr(ZOSAPI.Editors.MCE.MultiConfigOperandType, name))
            for c, v in enumerate(vals, start=1):
                set_fixed(row.GetOperandCell(c), v)
            self.log("%s operandı %d. satıra alındı." % (name, pos))

    def setup_comp_operand(self, ncfg):
        """Compensator THIC: config 1 fixed (nominal), the thermal configurations variable."""
        mce = self.sys.MCE
        comp = self.res["comp_surface"]
        t0 = self.res["comp_nominal"]
        rows = self.mce_rows()
        r = next((k for k, (n, p) in rows.items() if n == "THIC" and p == comp), None)
        if r is None:
            # not expected (Make Thermal adds it): insert it among the THIC rows (surface order)
            thic = [(k, p) for k, (n, p) in rows.items() if n == "THIC"]
            after = [k for k, p in thic if p < comp]
            if after:
                r = max(after) + 1
            elif thic:
                r = min(k for k, _ in thic)
            else:
                r = int(mce.NumberOfOperands) + 1
            row = mce.InsertNewOperandAt(r) if r <= int(mce.NumberOfOperands) else mce.AddOperand()
            r = r if r <= int(mce.NumberOfOperands) else int(mce.NumberOfOperands)
            row.ChangeType(ZOSAPI.Editors.MCE.MultiConfigOperandType.THIC)
            row.Param1 = comp
            self.log("Kompanzatör için THIC %d operandı eklendi (satır %d)." % (comp, r))
        row = mce.GetOperandAt(r)
        for c in range(1, ncfg + 1):
            cell = row.GetOperandCell(c)
            set_fixed(cell, t0)
            if c > 1:
                cell.MakeSolveVariable()
        cells = [cell_solve_name(row.GetOperandCell(c)) for c in range(1, ncfg + 1)]
        if cells[0] == "Variable" or any(x != "Variable" for x in cells[1:]):
            raise RuntimeError("Kompanzatör hücreleri beklenen gibi değil: %s" % cells)
        self.comp_row = r
        self.log("Kompanzatör: MCE satırı %d (THIC %d), config 1 fixed (%.6f), config 2..%d variable." %
                 (r, comp, t0, ncfg))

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

        wiz = mfe.SEQOptimizationWizard2
        W = ZOSAPI.Wizards
        crit = cfg["criterion"]
        ref = cfg["reference"]
        wiz.Criterion = getattr(W.CriterionTypes, crit)
        wiz.Type = getattr(W.OptimizationTypes, cfg["mf_type"])
        wiz.Reference = getattr(W.ReferenceTypes, {"Chief Ray": "ChiefRay"}.get(ref, ref))
        if crit == "Contrast":
            wiz.SpatialFrequency = float(cfg["contrast_freq"])
        wiz.UseGaussianQuadrature = True
        wiz.UseRectangularArray = False
        wiz.Rings = int(cfg["rings"])
        wiz.Arms = getattr(W.PupilArmsCount, "Arms_%d" % int(cfg["arms"]))
        wiz.UseAllConfigurations = True
        wiz.UseAllFields = True
        wiz.AssumeAxialSymmetry = bool(cfg["axial_symmetry"])
        wiz.AddFavoriteOperands = False
        wiz.UseGlassBoundaryValues = False
        wiz.UseAirBoundaryValues = False
        wiz.StartAt = 1
        wiz.OverallWeight = 1.0
        self.log("Sihirbaz: %s, %s, %s, Gaussian quadrature %d ring, %s, tüm configler, tüm fieldler, "
                 "Assume Axial Symmetry %s" % (enum_str(wiz.Criterion), enum_str(wiz.Type), enum_str(wiz.Reference),
                                              int(wiz.Rings), enum_str(wiz.Arms),
                                              "açık" if wiz.AssumeAxialSymmetry else "kapalı"))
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
        self.res["mf_settings"] = "%s, %s, %s, %d ring, %d arm%s, Assume Axial Symmetry %s" % (
            crit, cfg["mf_type"], ref, int(cfg["rings"]), int(cfg["arms"]),
            (", %.3f cyc/mm" % float(cfg["contrast_freq"])) if crit == "Contrast" else "",
            "açık" if cfg["axial_symmetry"] else "kapalı")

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
        mode = cfg.get("mtf_drop_mode", "absolute")
        du = drop_unit(mode)
        rows, warns = [], []
        for c, temp in enumerate(temps):
            for fi, lab in enumerate(labels):
                for f in tf:
                    t = interp1(f, freq, T_all[c][fi])
                    s = interp1(f, freq, S_all[c][fi])
                    tn = interp1(f, freq, T_all[0][fi])
                    sn = interp1(f, freq, S_all[0][fi])
                    dt = drop_pct(tn, t, mode)
                    ds = drop_pct(sn, s, mode)
                    rows.append([c + 1, temp, lab, f, t, s, dt, ds])
                    if c > 0:
                        for name, d in (("T", dt), ("S", ds)):
                            if d is not None and d > limit:
                                warns.append("%.2f °C, %s, %s, %.2f %s: MTF %.3f → %.3f, düşüş %.1f %s (sınır %.1f %s)" %
                                             (temp, lab, name, f, unit, tn if name == "T" else sn,
                                              t if name == "T" else s, d, du, limit, du))
        self.res["mtf_rows"] = rows
        self.res["mtf_warnings"] = warns
        self.log("MTF düşüşü %s" % drop_text(mode))
        if warns:
            self.warn("%d noktada MTF düşüşü %.1f %s sınırını aşıyor (ayrıntı raporda)." % (len(warns), limit, du))
        else:
            self.log("Tüm sıcaklıklarda MTF düşüşü %.1f %s sınırının içinde." % (limit, du))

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
        """Copy of the athermal file -> CA file:
        1. surfaces whose semi-diameter is not fixed in the nominal design get the "Maximum"
           semi-diameter solve: OpticStudio sets them to their largest value over all configurations,
        2. that value (+ margin) is made fixed, mechanical semi-diameter = CA + chip zone,
        3. only the nominal configuration (config 1) is kept."""
        cfg = self.cfg
        mce = self.sys.MCE
        lde = self.sys.LDE
        n = lde.NumberOfSurfaces
        try:
            ap_type = enum_str(self.sys.SystemData.Aperture.ApertureType)
        except Exception:
            ap_type = ""

        mce.SetCurrentConfiguration(1)
        self.save(self.res["ca_path"])   # from here on the CA file is edited

        # diameter operands of the MCE would override the LDE solve in every configuration
        for r in range(int(mce.NumberOfOperands), 0, -1):
            if mce_type_name(mce.GetOperandAt(r)) in MCE_REMOVE_TYPES:
                mce.RemoveOperandAt(r)

        targets, skipped = [], [(i, "nominal tasarımda fixed, dokunulmadı") for i in self.res["sd_fixed_nominal"]]
        for i in self.res["sd_free"]:
            if not 1 <= i <= n - 2:
                continue
            s = lde.GetSurfaceAt(i)
            if "coordinate" in str(s.TypeName).lower():
                continue
            if bool(s.IsStop) and "FloatByStopSize" in ap_type:
                skipped.append((i, "stop (Float by Stop Size), dokunulmadı"))
                continue
            targets.append(i)

        max_st = solve_type("Maximum")
        for i in targets:
            cell = lde.GetSurfaceAt(i).SemiDiameterCell
            cell.SetSolveData(cell.CreateSolveType(max_st))
            if cell_solve_name(cell) != "Maximum":
                raise RuntimeError("S%d çapına Maximum solve'u yazılamadı (%s)." % (i, cell_solve_name(cell)))
        self.sys.UpdateStatus()
        maxima = {i: float(lde.GetSurfaceAt(i).SemiDiameter) for i in targets}
        self.log("%d yüzeye Maximum çap solve'u verildi (tüm %d config içinde en büyük yarı çap)." %
                 (len(targets), int(mce.NumberOfConfigurations)))

        margin = float(cfg["ca_margin"])
        mtype = cfg["ca_margin_type"]
        rows = []
        for i in targets:
            s = lde.GetSurfaceAt(i)
            mx = maxima[i]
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
            rows.append([i, str(s.Comment or ""), mx, add, ca, mech_new])

        # keep only the nominal configuration
        mce.SetCurrentConfiguration(1)
        try:
            mce.MakeSingleConfigurationOpt(True)
        except Exception:
            mce.MakeSingleConfiguration()
        while int(mce.NumberOfOperands) > 1:
            mce.RemoveOperandAt(int(mce.NumberOfOperands))
        if int(mce.NumberOfOperands) == 1 and mce_type_name(mce.GetOperandAt(1)) not in ("", "MOFF", "OFF"):
            mce.RemoveOperandAt(1)
        self.sys.UpdateStatus()
        if int(mce.NumberOfConfigurations) != 1:
            raise RuntimeError("CA dosyası tek config'e indirilemedi (kalan: %d)." % mce.NumberOfConfigurations)

        for r in rows:
            got = float(lde.GetSurfaceAt(r[0]).SemiDiameter)
            if abs(got - r[4]) > 1e-6:
                raise RuntimeError("S%d clear aperture yazılamadı (istenen %.4f, okunan %.4f)." % (r[0], r[4], got))
        self.sys.SaveAs(self.res["ca_path"])
        self.res["ca_rows"] = rows
        self.res["ca_skipped"] = skipped
        self.res["ca_margin_text"] = ("+%.4f mm" % margin) if mtype == "mm" else ("+%%%.2f" % margin)
        self.log("CA dosyası: tek config (nominal, %.2f °C); %d yüzeyin yarı çapı = tüm configlerin en büyüğü %s, "
                 "fixed. %d yüzeye dokunulmadı." % (self.res["temps"][0], len(rows), self.res["ca_margin_text"],
                                                   len(skipped)))
        self.log("Clear aperture dosyası kaydedildi: %s" % self.res["ca_path"])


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


def drop_pct(nominal, value, mode="absolute"):
    """MTF drop from the nominal value. absolute: MTF points (x100, MTF max is 1);
    relative: percent of the nominal MTF."""
    if nominal is None:
        return None
    if mode == "relative":
        if nominal <= 1e-6:
            return None
        return (nominal - value) / nominal * 100.0
    return (nominal - value) * 100.0


def drop_unit(mode):
    return "%" if mode == "relative" else "puan"


def drop_text(mode):
    if mode == "relative":
        return "oransal: (MTF nominal − MTF) / MTF nominal × 100 [%]"
    return "mutlak: (MTF nominal − MTF) × 100 [MTF puanı; 0.50 → 0.40 = 10 puan]"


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
                    "MTF T", "MTF S", "Dusus T (%s)" % drop_unit(res["settings"].get("mtf_drop_mode", "absolute")),
                    "Dusus S (%s)" % drop_unit(res["settings"].get("mtf_drop_mode", "absolute"))])
        for r in res["mtf_rows"]:
            w.writerow([r[0], "%.3f" % r[1], r[2], "%.4f" % r[3], "%.4f" % r[4], "%.4f" % r[5],
                        fmt(r[6], 2), fmt(r[7], 2)])
    if res.get("ca_rows") is not None:     # only when a clear aperture file was made
        with open(os.path.join(d, base + "_ClearAperture.csv"), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Yuzey", "Yorum", "Max yari cap - tum configler (mm)", "Pay (mm)",
                        "CA yari cap (mm)", "Mekanik yari cap (mm)"])
            for r in res["ca_rows"]:
                w.writerow([r[0], r[1], "%.4f" % r[2], "%.4f" % r[3], "%.4f" % r[4], fmt(r[5])])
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
        fig.text(0.5, 0.015, "%s  |  %s  |  sayfa %d" % (res["base"], res.get("report_kind", "Atermal analiz raporu"),
                                                        page["no"]),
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
        L.append("%s (değiştirilmedi): %s" % (res.get("src_label", "Orijinal"), os.path.basename(res["src"])))
        L.append("%s: %s" % (res.get("ath_label", "Atermal dosya"), os.path.basename(res["ath_path"])))
        if res.get("ca_path"):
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
        L.append("Termal configler: OpticStudio Make Thermal (sort by surface kapalı), SDIA/CHZN/MCSD %s"
                 % ("korundu" if st.get("keep_diameter_ops") else "silindi"))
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
        dmode = st.get("mtf_drop_mode", "absolute")
        L.append("MTF düşüş uyarı sınırı: %.1f %s, nominal sıcaklığa göre, %s" %
                 (float(st["mtf_drop_limit"]), drop_unit(dmode), drop_text(dmode)))
        if res.get("ca_rows") is not None:
            L.append("Clear aperture payı: %s (yarı çapa eklendi)" % res.get("ca_margin_text", "-"))
        for line in res.get("extra_summary", []):
            L.append(line)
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
        text_pages(pdf, res.get("report_title", "Atermalizasyon Raporu - Özet"), L, size=8.5)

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
        dmode = st.get("mtf_drop_mode", "absolute")
        du = drop_unit(dmode)
        header = ["Config", "Sıc. °C", "Field", "Frek. (%s)" % unit, "MTF T", "MTF S", "Düşüş T (%s)" % du,
                  "Düşüş S (%s)" % du]
        rows = [[r[0], "%.2f" % r[1], r[2][:28], "%.2f" % r[3], "%.3f" % r[4], "%.3f" % r[5], fmt(r[6], 1), fmt(r[7], 1)]
                for r in res["mtf_rows"]]
        table_pages(pdf, "MTF tablosu", header, rows, col_w=[0.07, 0.08, 0.26, 0.11, 0.08, 0.08, 0.13, 0.13],
                    note="Düşüş %s; nominal = config 1 (%.2f °C)." % (drop_text(dmode), res["nominal_temp"]))
        if res["mtf_warnings"]:
            text_pages(pdf, "MTF düşüş uyarıları (sınır %.1f %s)" % (float(st["mtf_drop_limit"]), du),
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

        # ---- clear aperture (only when a CA file was made)
        if res.get("ca_rows") is not None:
            header = ["Yüzey", "Yorum", "Max yarı çap (tüm configler)", "Pay", "CA yarı çap", "Mek. yarı çap"]
            rows = [["S%d" % r[0], r[1][:18], "%.4f" % r[2], "%.4f" % r[3], "%.4f" % r[4], fmt(r[5])]
                    for r in res["ca_rows"]]
            note = ("CA dosyası tek config'tir (nominal). Nominal tasarımda çapı fixed olmayan yüzeylere atermal dosyanın "
                    "kopyasında OpticStudio'nun 'Maximum' çap solve'u verildi (tüm configler içinde en büyük yarı çap); bu "
                    "değere pay (%s) eklenip fixed yapıldı, sonra diğer configler silindi. Mekanik yarı çap = CA + chip "
                    "zone. Birimler mm." % res.get("ca_margin_text", "-"))
            table_pages(pdf, "Clear aperture", header, rows, col_w=[0.08, 0.2, 0.24, 0.12, 0.16, 0.16], note=note)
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
# ---- colours of the "thermal" theme (embers on a dark background)
TH = {
    "bg": "#1c1210",        # window
    "panel": "#2a1a16",     # frames
    "field": "#3a2520",     # entries / combos
    "border": "#6b2d1a",
    "text": "#f6e7dc",
    "hint": "#c99a82",
    "title": "#ffb347",     # frame titles
    "accent": "#e8501c",    # run button / progress
    "accent2": "#ff7a2e",
    "disabled": "#7d6258",
}


def apply_theme(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    root.configure(bg=TH["bg"])
    base = {"background": TH["panel"], "foreground": TH["text"]}
    style.configure(".", background=TH["panel"], foreground=TH["text"], fieldbackground=TH["field"],
                    bordercolor=TH["border"], lightcolor=TH["panel"], darkcolor=TH["panel"],
                    troughcolor=TH["field"], focuscolor=TH["accent2"], selectbackground=TH["accent"],
                    selectforeground="white", insertcolor=TH["text"], font=("Segoe UI", 9))
    style.configure("TFrame", background=TH["bg"])
    style.configure("Panel.TFrame", background=TH["panel"])
    style.configure("TLabelframe", background=TH["panel"], bordercolor=TH["border"], relief="solid", borderwidth=1)
    style.configure("TLabelframe.Label", background=TH["panel"], foreground=TH["title"],
                    font=("Segoe UI", 10, "bold"))
    style.configure("TLabel", **base)
    style.configure("Hint.TLabel", background=TH["panel"], foreground=TH["hint"])
    style.configure("Bar.TLabel", background=TH["bg"], foreground=TH["title"], font=("Segoe UI", 10, "bold"))
    style.map("TLabel", foreground=[("disabled", TH["disabled"])])
    for w in ("TRadiobutton", "TCheckbutton"):
        style.configure(w, **base, indicatorbackground=TH["field"], indicatorforeground=TH["accent2"])
        style.map(w, background=[("active", TH["panel"])], foreground=[("disabled", TH["disabled"])],
                  indicatorbackground=[("selected", TH["accent"]), ("active", TH["border"])])
    for w in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(w, fieldbackground=TH["field"], foreground=TH["text"], background=TH["field"],
                        arrowcolor=TH["accent2"], bordercolor=TH["border"])
        style.map(w, fieldbackground=[("readonly", TH["field"]), ("disabled", TH["panel"])],
                  foreground=[("disabled", TH["disabled"])], bordercolor=[("focus", TH["accent2"])])
    style.configure("TButton", background=TH["field"], foreground=TH["text"], bordercolor=TH["border"],
                    padding=(10, 3))
    style.map("TButton", background=[("active", TH["border"]), ("disabled", TH["panel"])],
              foreground=[("disabled", TH["disabled"])])
    style.configure("Run.TButton", background=TH["accent"], foreground="white", bordercolor="#ffb347",
                    font=("Segoe UI", 12, "bold"), padding=(26, 8))
    style.map("Run.TButton", background=[("active", TH["accent2"]), ("disabled", "#5a2a1c")],
              foreground=[("disabled", "#c9a090")])
    style.configure("Fire.Horizontal.TProgressbar", background=TH["accent2"], troughcolor=TH["field"],
                    bordercolor=TH["border"], lightcolor="#ffb347", darkcolor=TH["accent"])
    style.configure("Vertical.TScrollbar", background=TH["field"], troughcolor=TH["panel"],
                    arrowcolor=TH["accent2"], bordercolor=TH["border"])
    root.option_add("*TCombobox*Listbox.background", TH["field"])
    root.option_add("*TCombobox*Listbox.foreground", TH["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", TH["accent"])
    root.option_add("*TCombobox*Listbox.selectForeground", "white")


class FlameHeader:
    """Animated flame banner across the top of the window."""

    LAYERS = (  # colour, base height (fraction), amplitude (fraction), speed, wave number
        ("#6e0c04", 0.30, 0.62, 0.9, 1.0),
        ("#b8240a", 0.22, 0.52, 1.3, 1.25),
        ("#ec5212", 0.15, 0.40, 1.8, 1.6),
        ("#ff9a2a", 0.09, 0.27, 2.4, 2.1),
        ("#ffd860", 0.04, 0.14, 3.1, 2.8),
    )

    def __init__(self, parent, height=92, title="ATERMAL ANALİZ VE ATERMALİZASYON",
                 sub="OpticStudio Make Thermal  •  kompanzatör  •  MTF  •  clear aperture  •  PDF rapor"):
        import random
        self.title, self.sub = title, sub
        self.h = height
        self.c = tk.Canvas(parent, height=height, highlightthickness=0, bg="#140806")
        self.c.pack(fill="x", side="top")
        self.t = 0.0
        self.boost = 0.0          # 0 idle, 1 while a job runs
        self.target = 0.0
        rnd = random.Random(7)
        self.phases = [[rnd.uniform(0, 6.28) for _ in range(4)] for _ in self.LAYERS]
        self.c.bind("<Configure>", lambda e: self.draw())
        self.tick()

    def set_busy(self, busy):
        self.target = 1.0 if busy else 0.0

    def tick(self):
        self.t += 0.06
        self.boost += (self.target - self.boost) * 0.08
        self.draw()
        self.c.after(60, self.tick)

    def draw(self):
        c = self.c
        w = max(c.winfo_width(), 400)
        h = self.h
        c.delete("all")
        # background: dark at the top, glowing at the bottom
        steps = 18
        for k in range(steps):
            f = k / (steps - 1)
            r = int(20 + 70 * f)
            g = int(8 + 14 * f)
            b = int(6 + 4 * f)
            c.create_rectangle(0, k * h / steps, w, (k + 1) * h / steps + 1, fill="#%02x%02x%02x" % (r, g, b),
                               outline="")
        grow = 1.0 + 0.45 * self.boost
        n = 140
        for (col, base, amp, speed, wn), ph in zip(self.LAYERS, self.phases):
            pts = [0, h]
            for i in range(n + 1):
                x = w * i / n
                u = i / n * 6.28 * 6 * wn / 2.2
                tt = self.t * speed
                v = (0.55 * math.sin(u + tt + ph[0]) + 0.30 * math.sin(2.3 * u - 1.7 * tt + ph[1])
                     + 0.15 * math.sin(4.1 * u + 2.9 * tt + ph[2]))
                tip = max(0.0, v) ** 2.4          # narrow, pointed flame tongues
                y = h - h * (base + amp * (0.12 + tip)) * grow
                pts += [x, max(2, y)]
            pts += [w, h]
            c.create_polygon(pts, fill=col, outline="", smooth=True)
        # thermometer
        x0, y0 = 26, 16
        c.create_oval(x0 - 3, y0 + 44, x0 + 21, y0 + 68, fill="#e8231a", outline="#fff1e0", width=2)
        c.create_rectangle(x0 + 3, y0, x0 + 15, y0 + 50, fill="#2a0d08", outline="#fff1e0", width=2)
        level = y0 + 34 - 22 * (0.5 + 0.5 * math.sin(self.t * 0.8)) - 8 * self.boost
        c.create_rectangle(x0 + 6, level, x0 + 12, y0 + 50, fill="#e8231a", outline="")
        for k in range(5):
            c.create_line(x0 + 15, y0 + 6 + 9 * k, x0 + 20, y0 + 6 + 9 * k, fill="#fff1e0")
        # title with a soft shadow
        title = self.title
        sub = self.sub
        for dx, dy, col in ((2, 2, "#1a0503"), (0, 0, "#fff4e6")):
            c.create_text(70 + dx, 30 + dy, text=title, anchor="w", fill=col, font=("Segoe UI", 20, "bold"))
        c.create_text(72, 60, text=sub, anchor="w", fill="#ffd9a8", font=("Segoe UI", 10))


class App:
    """mode "full": athermalization of a design (athermal file + clear aperture file).
    mode "ca": analysis of a finished clear aperture file (see Atermal_CA_Analizi.py)."""

    def __init__(self, mode="full", window_title="ZOS-API Atermal Analiz ve Atermalizasyon", header=None,
                 settings_file=None, job_class=None):
        self.mode = mode
        self.header = header or {}
        self.settings_file = settings_file or SETTINGS_FILE
        self.job_class = job_class or AthermalJob
        self.root = tk.Tk()
        self.root.title(window_title)
        self.root.geometry("1280x980")
        apply_theme(self.root)
        self.ui = queue.Queue()
        self.worker = ZosWorker(self.ui)
        self.worker.start()
        self.info = None
        self.surface_labels = []
        self.loaded_path = ""
        self.busy = False

        s = load_settings(self.settings_file)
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
        self.flames = FlameHeader(root, **self.header)
        tk.Frame(root, height=3, bg=TH["accent"]).pack(fill="x")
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
        self.file_info = ttk.Label(f, text="Dosya henüz okunmadı.", style="Hint.TLabel")
        self.file_info.grid(row=1, column=0, columnspan=4, sticky="w", pady=2)
        ttk.Label(f, text="Atermal yapılacak config:").grid(row=2, column=0, sticky="w")
        self.cb_config = ttk.Combobox(f, textvariable=self.v["config_lbl"], state="disabled", width=20)
        self.cb_config.grid(row=2, column=1, sticky="w")
        ttk.Label(f, text="(diğer configler kopyada silinir)", style="Hint.TLabel").grid(row=2, column=2, columnspan=2, sticky="w")
        f.columnconfigure(1, weight=1)

        # 2. TCE
        f = ttk.LabelFrame(left, text="2. Gövde TCE (hava boşlukları)", padding=6)
        if self.mode != "ca":           # the CA file already carries its TCE values
            f.pack(fill="x", pady=3)
        self.tce_info = ttk.Label(f, text="-", style="Hint.TLabel")
        self.tce_info.grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Radiobutton(f, text="TCE girili, mevcut değerleri kullan", variable=self.v["tce_mode"], value="existing",
                        command=self.update_states).grid(row=1, column=0, columnspan=4, sticky="w")
        ttk.Radiobutton(f, text="Girili değil, şu değeri gir:", variable=self.v["tce_mode"], value="enter",
                        command=self.update_states).grid(row=2, column=0, sticky="w")
        self.e_tce = ttk.Entry(f, textvariable=self.v["housing_tce"], width=10)
        self.e_tce.grid(row=2, column=1, sticky="w")
        ttk.Label(f, text="× 1e-6 /°C (Al ≈ 23.6, çelik ≈ 11.5, Ti ≈ 8.6, invar ≈ 1.2); TCE'si 0 olan hava "
                          "boşluklarına yazılır", style="Hint.TLabel", wraplength=380).grid(row=2, column=2, sticky="w")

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
        insert_row_start = 2
        ttk.Label(f, text="Komp yüzeyi bu yüzeyden sonra:").grid(row=3, column=0, sticky="w", padx=(18, 0))
        self.cb_after = ttk.Combobox(f, textvariable=self.v["comp_after_lbl"], state="disabled", width=50)
        self.cb_after.grid(row=3, column=1, sticky="we")
        ttk.Label(f, text="Pickup yüzeyi bu yüzeyden sonra:").grid(row=4, column=0, sticky="w", padx=(18, 0))
        self.cb_pick = ttk.Combobox(f, textvariable=self.v["pickup_after_lbl"], state="disabled", width=50)
        self.cb_pick.grid(row=4, column=1, sticky="we")
        ttk.Label(f, text="Pickup: kompanzatör kalınlığı × (−1), offset 0. Yüzey numaraları dosyanın şu anki halidir.",
                  style="Hint.TLabel").grid(row=5, column=0, columnspan=2, sticky="w", padx=(18, 0))
        f.columnconfigure(1, weight=1)
        if self.mode == "ca":           # the CA file already has its compensator
            for w in f.grid_slaves():
                if int(w.grid_info()["row"]) >= insert_row_start:
                    w.grid_remove()
            ttk.Label(f, text="CA dosyasındaki kompanzatör yüzeyini seçin.", style="Hint.TLabel").grid(
                row=6, column=0, columnspan=2, sticky="w", padx=(18, 0))

        # 4. temperature
        f = ttk.LabelFrame(left, text="4. Sıcaklık (OpticStudio Make Thermal, sort by surface kapalı)", padding=6)
        f.pack(fill="x", pady=3)
        self.entry_row(f, 0, "Nominal sıcaklık (°C):", "nominal_temp", "Basınç (atm):", "pressure")
        self.entry_row(f, 1, "Min sıcaklık (°C):", "t_min", "Max sıcaklık (°C):", "t_max")
        ttk.Label(f, text="Termal config sayısı:").grid(row=2, column=0, sticky="w")
        ttk.Spinbox(f, from_=1, to=50, textvariable=self.v["n_temps"], width=8,
                    command=self.update_states).grid(row=2, column=1, sticky="w")
        if self.mode == "ca":
            ttk.Label(f, text="SDIA/CHZN/MCSD silinir: CA çapları her\nsıcaklıkta fixed kalır.",
                      style="Hint.TLabel").grid(row=2, column=2, columnspan=2, sticky="w")
        else:
            ttk.Checkbutton(f, text="SDIA, CHZN, MCSD operandları kalsın",
                            variable=self.v["keep_diameter_ops"]).grid(row=2, column=2, columnspan=2, sticky="w")
        self.temp_preview = ttk.Label(f, text="", style="Hint.TLabel", wraplength=560)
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
        ttk.Checkbutton(f, text="Assume Axial Symmetry (dönel simetrik say)", variable=self.v["axial_symmetry"]).grid(
            row=3, column=0, columnspan=4, sticky="w")
        ttk.Label(f, text="Merit Function Editor önce tamamen temizlenir; tüm configler ve tüm fieldler.",
                  style="Hint.TLabel").grid(row=4, column=0, columnspan=4, sticky="w")

        # 6. optimization
        f = ttk.LabelFrame(right, text="6. Optimizasyon", padding=6)
        f.pack(fill="x", pady=3)
        ttk.Label(f, text="Algoritma: DLS (local)").grid(row=0, column=0, sticky="w")
        ttk.Label(f, text="Cycles:").grid(row=0, column=2, sticky="w")
        ttk.Combobox(f, textvariable=self.v["cycles"], values=CYCLES, state="readonly", width=12).grid(
            row=0, column=3, sticky="w")
        ttk.Label(f, text="Komp. hareket sınırı ± (mm):").grid(row=1, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["comp_limit"], width=10).grid(row=1, column=1, sticky="w")
        ttk.Label(f, text="0 = sınır yok", style="Hint.TLabel").grid(row=1, column=2, columnspan=2, sticky="w")
        ttk.Label(f, text="Yalnızca kompanzatör optimize edilir; dosyadaki diğer variable'lar kaldırılır.",
                  style="Hint.TLabel", wraplength=470).grid(row=2, column=0, columnspan=4, sticky="w")

        # 7. clear aperture
        f = ttk.LabelFrame(right, text="7. Clear aperture (tüm configlerin max çapı)", padding=6)
        if self.mode != "ca":           # no new clear aperture file in the analysis
            f.pack(fill="x", pady=3)
        ttk.Label(f, text="Üretilebilirlik payı:").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["ca_margin"], width=10).grid(row=0, column=1, sticky="w")
        ttk.Radiobutton(f, text="mm", variable=self.v["ca_margin_type"], value="mm").grid(row=0, column=2, sticky="w")
        ttk.Radiobutton(f, text="% (yarı çapın)", variable=self.v["ca_margin_type"], value="%").grid(
            row=0, column=3, sticky="w")
        ttk.Label(f, text="Pay YARI ÇAPA eklenir (0 = pay yok). Fixed çaplara dokunulmaz.", style="Hint.TLabel",
                  wraplength=470).grid(
            row=1, column=0, columnspan=4, sticky="w")
        ttk.Checkbutton(f, text="Mekanik yarı çap = CA + chip zone olarak güncellensin", variable=self.v["update_mech"]).grid(
            row=2, column=0, columnspan=4, sticky="w")

        # 8. report
        f = ttk.LabelFrame(right, text="8. Rapor (PDF)", padding=6)
        f.pack(fill="x", pady=3)
        ttk.Label(f, text="MTF max frekans:").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["max_freq"], width=10).grid(row=0, column=1, sticky="w")
        ttk.Label(f, text="cyc/mm (afokal: cyc/mrad); 0 = varsayılan", style="Hint.TLabel").grid(
            row=0, column=2, sticky="w", padx=(8, 0))
        ttk.Label(f, text="Tablo frekansları:").grid(row=1, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["table_freqs"], width=10).grid(row=1, column=1, sticky="w")
        ttk.Label(f, text="örn. 10; 20; 33 (boş: max/2, max)", style="Hint.TLabel").grid(
            row=1, column=2, sticky="w", padx=(8, 0))
        ttk.Label(f, text="MTF örnekleme:").grid(row=2, column=0, sticky="w")
        ttk.Combobox(f, textvariable=self.v["sample_size"], values=[str(x) for x in SAMPLE_SIZES], state="readonly",
                     width=8).grid(row=2, column=1, sticky="w")
        ttk.Label(f, text="İzin verilen düşüş:").grid(row=3, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.v["mtf_drop_limit"], width=10).grid(row=3, column=1, sticky="w")
        rb = ttk.Frame(f, style="Panel.TFrame")
        rb.grid(row=3, column=2, sticky="w", padx=(8, 0))
        ttk.Radiobutton(rb, text="mutlak (MTF puanı)", variable=self.v["mtf_drop_mode"], value="absolute").pack(
            side="left")
        ttk.Radiobutton(rb, text="oransal (%)", variable=self.v["mtf_drop_mode"], value="relative").pack(
            side="left", padx=(8, 0))
        ttk.Label(f, text="Nominale göre, aşılırsa uyarı. 0.50 → 0.40: mutlak 10 puan, oransal %20.",
                  style="Hint.TLabel").grid(row=4, column=0, columnspan=3, sticky="w")
        ttk.Checkbutton(f, text="Ek tablolar: EFL, toplam boy, son boşluk (yavaşlatabilir)",
                        variable=self.v["extra_tables"]).grid(row=5, column=0, columnspan=3, sticky="w")

        # run
        f = ttk.Frame(right, padding=(0, 8))
        f.pack(fill="x")
        self.btn_run = ttk.Button(f, text="🔥  ÇALIŞTIR", command=self.run, style="Run.TButton")
        self.btn_run.pack(side="left")
        self.progress = ttk.Progressbar(f, mode="indeterminate", length=220, style="Fire.Horizontal.TProgressbar")
        self.progress.pack(side="left", padx=12)
        self.status = ttk.Label(f, text="Hazır.", style="Bar.TLabel", width=26)
        self.status.pack(side="left")

        # log
        lf = ttk.LabelFrame(main, text="İşlem günlüğü", padding=4)
        lf.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(4, 0))
        self.logbox = ScrolledText(lf, height=12, font=("Consolas", 9), bg="#140c0a", fg="#ffcf9e",
                                   insertbackground="#ffcf9e", relief="flat", borderwidth=0,
                                   selectbackground=TH["accent"])
        self.logbox.vbar.configure(bg=TH["field"], troughcolor=TH["panel"], activebackground=TH["border"],
                                   relief="flat", borderwidth=0)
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
        self.flames.set_busy(busy)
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
            if self.mode != "ca":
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
        if self.mode == "ca":
            # analysis of a finished clear aperture file: its TCE, compensator and fixed diameters are used
            cfg.update(mode="ca", tce_mode="existing", comp_mode="existing", keep_diameter_ops=False)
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
        save_settings(cfg, self.settings_file)
        self.set_busy(True, "Atermalizasyon çalışıyor...")
        self.log("")
        self.log("#" * 70)
        log = lambda msg: self.ui.put(("log", msg))
        job_class = self.job_class
        self.worker.submit(lambda zos: job_class(zos, cfg, log).run(), "run")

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
                    files = [result.get(k) for k in ("ath_path", "ca_path", "report_path")]
                    messagebox.showinfo("Bitti", "%s tamamlandı.%s\n\nKlasör:\n%s\n\n%s" % (
                        "Analiz" if self.mode == "ca" else "Atermalizasyon",
                        ("\n%d uyarı var (raporda)." % n_w) if n_w else "", result["out_dir"],
                        "\n".join(os.path.basename(x) for x in files if x)))
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def on_close(self):
        try:
            save_settings(self.collect(), self.settings_file)
        except Exception:
            pass
        if self.busy and not messagebox.askyesno("Çıkış", "İşlem sürüyor. Yine de kapatılsın mı?"):
            return
        self.worker.stop()
        self.worker.join(timeout=10)
        self.root.destroy()

    def mainloop(self):
        self.root.mainloop()


def load_settings(path=None):
    s = dict(DEFAULTS)
    try:
        with open(path or SETTINGS_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
        for k in s:
            if k in saved:
                s[k] = saved[k]
    except Exception:
        pass
    return s


def save_settings(cfg, path=None):
    try:
        with open(path or SETTINGS_FILE, "w", encoding="utf-8") as f:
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
