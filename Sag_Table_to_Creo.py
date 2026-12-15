# -*- coding: utf-8 -*-
"""
SAG TABLE -> CREO (Python, ZOS-API)

NE YAPAR
  OpticStudio'daki Sag Table analizinden bir yüzeyin Y-Coord ve Sag
  sütunlarını alır ve Creo'ya aktarılabilecek dosyalara yazar.

İKİ KULLANIM ŞEKLİ
  1) ZOS-API ile (OpticStudio açık olmalı):
       a) Interactive Extension: dosyayı OpticStudio'da açın,
          Programming -> Interactive Extension'a basın, sonra:
              python Sag_Table_to_Creo.py --surface 3
       b) Standalone: OpticStudio arka planda açılır, dosya yüklenir:
              python Sag_Table_to_Creo.py --mode standalone --lens "C:\\lens.zmx" --surface 3
  2) ZOS-API'siz: Sag Table penceresinde Text sekmesi -> Save (Save As Text)
     ile kaydedilen .txt dosyasından:
              python Sag_Table_to_Creo.py --txt "C:\\sag_table.txt"

  Argüman verilmezse aşağıdaki AYARLAR bölümündeki değerler kullanılır;
  lens/txt yolu boşsa dosya seçme penceresi açılır.

ÇIKTILAR (girdi dosyasının yanında, "<ad>_S<yüzey>" ön ekiyle)
  *_sag.csv : Y-Coord, Sag (iki sütun, başlıklı) -> Excel / Creo tablosu
  *_sag.pts : Creo "Point - Offset Coordinate System" -> Import için
              (her satır: X Y Z, boşlukla ayrılmış)
  *_sag.ibl : Creo "Datum Curve - From File" için (noktalardan eğri)

  Noktalar Zemax eksenleriyle yazılır: X = 0, Y = Y-Coord, Z = Sag
  (Z optik eksen). Creo'da başka bir düzlem isterseniz PTS_AXES'i değiştirin.
  Birimler lens birimidir (genelde mm).

GEREKSİNİM
  pip install pythonnet   (yalnızca ZOS-API modu için)
"""

import argparse
import csv
import os
import re
import sys
import tempfile

# ----------------------------------------------------------------------------
# AYARLAR (komut satırı argümanı verilmezse bunlar kullanılır)
# ----------------------------------------------------------------------------
MODE = "extension"      # "extension" | "standalone" | "txt"
LENS_FILE = ""          # standalone modunda .zmx/.zos yolu (boşsa pencere açılır)
TXT_FILE = ""           # txt modunda Sag Table text dosyası (boşsa pencere açılır)
SURFACE = 1             # Sag Table'ın alınacağı yüzey numarası
OUT_DIR = ""            # boşsa girdi dosyasının klasörü
PTS_AXES = ("0", "y", "sag")   # .pts/.ibl için (X, Y, Z) sütunları:
                               # "y", "sag", "-y", "-sag" veya "0"


# ----------------------------------------------------------------------------
# ZOS-API bağlantısı
# ----------------------------------------------------------------------------
def connect_zosapi(mode):
    """OpticStudio'ya bağlanır; (ZOSAPI modülü, TheApplication) döner."""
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
    if mode == "extension":
        app = conn.ConnectAsExtension(0)
        if app is None:
            raise RuntimeError(
                "Interactive Extension'a bağlanılamadı. OpticStudio'da "
                "Programming -> Interactive Extension'a bastığınızdan emin olun.")
    else:
        app = conn.CreateNewApplication()
        if app is None:
            raise RuntimeError("OpticStudio başlatılamadı.")

    if not app.IsValidLicenseForAPI:
        raise RuntimeError("Lisans ZOS-API kullanımına izin vermiyor: %s" % app.LicenseStatus)
    return ZOSAPI, app


def export_sag_table_text(ZOSAPI, system, surface, txt_path):
    """Sag Table analizini çalıştırıp sonucunu text dosyasına yazar."""
    idm = getattr(ZOSAPI.Analysis.AnalysisIDM, "SagTable", None)
    if idm is None:
        names = [n for n in dir(ZOSAPI.Analysis.AnalysisIDM) if "sag" in n.lower()]
        raise RuntimeError("AnalysisIDM.SagTable bulunamadı. Mevcut 'Sag' analizleri: %s" % names)

    analysis = system.Analyses.New_Analysis(idm)
    try:
        settings = analysis.GetSettings()
        # Yüzey seçimi: bu ayar API'de her sürümde açık olmayabilir.
        # Ayarlanamazsa analiz, dosyanın kayıtlı Sag Table ayarlarını kullanır
        # (OpticStudio'da Sag Table -> Settings -> Save ile kaydedilenler).
        try:
            settings.Surface.SetSurfaceNumber(surface)
        except Exception:
            print("UYARI: Yüzey numarası API ile ayarlanamadı; kayıtlı Sag Table "
                  "ayarlarındaki yüzey kullanılacak. Çıktıdaki yüzey numarasını kontrol edin.")
        analysis.ApplyAndWaitForCompletion()
        results = analysis.GetResults()
        if not results.GetTextFile(txt_path):
            raise RuntimeError("Sag Table text dosyasına yazılamadı: %s" % txt_path)
    finally:
        analysis.Close()


# ----------------------------------------------------------------------------
# Text dosyasını okuma
# ----------------------------------------------------------------------------
def read_text(path):
    """Zemax text çıktıları genelde UTF-16'dır; kodlamayı BOM'dan anlar."""
    with open(path, "rb") as f:
        raw = f.read()
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8")
    if raw[1:2] == b"\x00":            # BOM'suz UTF-16 LE
        return raw.decode("utf-16-le")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1254")


_NUM = re.compile(r"^[-+]?(\d+([.,]\d*)?|[.,]\d+)([eE][-+]?\d+)?$")


def to_float(tok):
    if not _NUM.match(tok):
        raise ValueError(tok)
    return float(tok.replace(",", "."))


def parse_sag_table(text):
    """
    Sag Table metninden (y, sag) listesi, yüzey numarası ve birim bilgisini döner.
    Başlık satırı "Y-Coord" ile başlar; altındaki sayısal satırların 1. sütunu
    Y-Coord, 2. sütunu Sag'dir (sonraki sütunlar BFS, Deviation vb.).
    """
    lines = text.splitlines()
    header_idx = None
    for i, line in enumerate(lines):
        low = line.lower()
        if re.search(r"\by[\s-]*coord", low) and "sag" in low:
            header_idx = i
            break
    if header_idx is None:
        raise RuntimeError("Text içinde 'Y-Coord ... Sag' başlık satırı bulunamadı.")

    header_low = lines[header_idx].lower()
    if header_low.find("sag") < re.search(r"y[\s-]*coord", header_low).start():
        raise RuntimeError("Beklenmeyen sütun sırası: %s" % lines[header_idx].strip())

    data = []
    for line in lines[header_idx + 1:]:
        toks = line.split()
        if not toks:
            if data:
                break          # tablo bitti
            continue
        try:
            y, sag = to_float(toks[0]), to_float(toks[1])
        except (ValueError, IndexError):
            if data:
                break
            continue           # başlıkla tablo arasındaki birim satırı vb.
        data.append((y, sag))

    if not data:
        raise RuntimeError("Sag Table içinde sayısal veri bulunamadı.")

    surface = None
    m = re.search(r"surface\s*:?\s*(\d+)", text, re.IGNORECASE)
    if m:
        surface = int(m.group(1))
    units = None
    m = re.search(r"units\s+are\s+(\w+)", text, re.IGNORECASE)
    if m:
        units = m.group(1)
    return data, surface, units


# ----------------------------------------------------------------------------
# Creo dosyaları
# ----------------------------------------------------------------------------
def axis_value(spec, y, sag):
    sign = -1.0 if spec.startswith("-") else 1.0
    key = spec.lstrip("+-")
    if key == "y":
        return sign * y
    if key == "sag":
        return sign * sag
    if key == "0":
        return 0.0
    raise ValueError("PTS_AXES içinde geçersiz değer: %s" % spec)


def write_outputs(data, out_prefix, axes):
    csv_path = out_prefix + "_sag.csv"
    pts_path = out_prefix + "_sag.pts"
    ibl_path = out_prefix + "_sag.ibl"

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Y-Coord", "Sag"])
        for y, sag in data:
            w.writerow(["%.10g" % y, "%.10g" % sag])

    pts = [tuple(axis_value(a, y, sag) for a in axes) for y, sag in data]

    with open(pts_path, "w", encoding="ascii") as f:
        for p in pts:
            f.write("%.10f %.10f %.10f\n" % p)

    with open(ibl_path, "w", encoding="ascii") as f:
        f.write("Open\nArclength\nBegin section ! 1\nBegin curve ! 1\n")
        for i, p in enumerate(pts, 1):
            f.write("%d %.10f %.10f %.10f\n" % ((i,) + p))

    return csv_path, pts_path, ibl_path


# ----------------------------------------------------------------------------
def pick_file(title, patterns):
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    path = filedialog.askopenfilename(title=title, filetypes=patterns)
    root.destroy()
    return path


def main():
    ap = argparse.ArgumentParser(description="Zemax Sag Table (Y-Coord, Sag) -> Creo")
    ap.add_argument("--mode", choices=["extension", "standalone", "txt"])
    ap.add_argument("--lens", help="standalone modunda lens dosyası")
    ap.add_argument("--txt", help="kaydedilmiş Sag Table text dosyası (txt modu)")
    ap.add_argument("--surface", type=int, help="yüzey numarası")
    ap.add_argument("--out", help="çıktı klasörü")
    args = ap.parse_args()

    mode = "txt" if args.txt else (args.mode or MODE)
    surface = args.surface if args.surface is not None else SURFACE
    out_dir = args.out or OUT_DIR

    if mode == "txt":
        txt_path = args.txt or TXT_FILE or pick_file(
            "Sag Table text dosyasını seçin", [("Text", "*.txt"), ("Tümü", "*.*")])
        if not txt_path:
            return
        base = os.path.splitext(os.path.basename(txt_path))[0]
        out_dir = out_dir or os.path.dirname(os.path.abspath(txt_path))
    else:
        ZOSAPI, app = connect_zosapi(mode)
        try:
            system = app.PrimarySystem
            if mode == "standalone":
                lens = args.lens or LENS_FILE or pick_file(
                    "Zemax dosyasını seçin", [("Zemax", "*.zmx *.zos"), ("Tümü", "*.*")])
                if not lens:
                    return
                system.LoadFile(lens, False)
            lens_path = system.SystemFile
            base = os.path.splitext(os.path.basename(lens_path))[0] if lens_path else "zemax"
            out_dir = out_dir or (os.path.dirname(lens_path) if lens_path else os.getcwd())

            nsurf = system.LDE.NumberOfSurfaces
            if not 0 <= surface < nsurf:
                raise RuntimeError("Yüzey %d yok (sistemde 0..%d)." % (surface, nsurf - 1))

            txt_path = os.path.join(tempfile.gettempdir(), "sag_table_%d.txt" % os.getpid())
            export_sag_table_text(ZOSAPI, system, surface, txt_path)
        finally:
            if mode == "standalone":
                app.CloseApplication()

    data, txt_surface, units = parse_sag_table(read_text(txt_path))

    if mode != "txt" and txt_surface is not None and txt_surface != surface:
        print("UYARI: Sag Table yüzey %d için hesaplanmış, istenen yüzey %d. "
              "OpticStudio'da Sag Table ayarlarında yüzeyi seçip Save'e basın "
              "ve tekrar çalıştırın." % (txt_surface, surface))
    surf_tag = txt_surface if txt_surface is not None else surface

    os.makedirs(out_dir, exist_ok=True)
    prefix = os.path.join(out_dir, "%s_S%d" % (base, surf_tag))
    paths = write_outputs(data, prefix, PTS_AXES)

    print("Yüzey %s, %d nokta, birim: %s" % (surf_tag, len(data), units or "lens birimi"))
    print("Y-Coord aralığı: %.6g .. %.6g   Sag aralığı: %.6g .. %.6g" % (
        min(d[0] for d in data), max(d[0] for d in data),
        min(d[1] for d in data), max(d[1] for d in data)))
    for p in paths:
        print("Yazıldı:", p)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("HATA:", e)
        sys.exit(1)
