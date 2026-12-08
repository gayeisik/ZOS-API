# -*- coding: utf-8 -*-
"""
MCE_Thermal_Pickup.py

Multi-Configuration Editor'de (MCE) secilen operandlarin secilen
konfigurasyonlardaki hucrelerini, secilen kaynak konfigurasyondan
THERMAL PICKUP ("T") solve'una cevirir.

Ornek: Config 4 nominal (20 C), Config 5..15 farkli sicakliklar ise
    SOURCE_CONFIG  = 4
    TARGET_CONFIGS = "5-15"
    OPERAND_ROWS   = "8-25"      (ya da OPERAND_TYPES = ["THIC", "CRVT"])
yazip calistirmak yeterli.

Iki calisma modu var (MODE):
  "standalone" (HIZLI, onerilen): OpticStudio arayuzu olmadan arka planda
      INPUT_FILE'i acar, isler, OUTPUT_FILE olarak kaydeder. Orijinal dosyaya
      dokunmaz. Sonra OUTPUT_FILE'i OpticStudio'da acarsin.
  "extension": Acik dosya uzerinde calisir (Programming > Interactive
      Extension'a tiklamak gerekir). Arayuzle haberlestigi icin yavastir;
      script ekran guncellemelerini kapatarak bunu azaltir.

Gerekenler: Windows, OpticStudio, Python 3 + pythonnet  (pip install pythonnet)
"""

import os
import sys
import time
import winreg

import clr

# =============================================================================
# AYARLAR
# =============================================================================

# "standalone" (hizli) ya da "extension" (acik dosya uzerinde, yavas)
MODE = "standalone"

# Sadece standalone modda kullanilir.
INPUT_FILE = r"C:\Users\...\HERE_OK_MTF_DUZELTME_OK.ZMX"
OUTPUT_FILE = None      # None -> INPUT_FILE adinin sonuna _TPICKUP eklenir

# Thermal pickup'in yapilacagi kaynak konfigurasyon (genelde nominal sicaklik).
SOURCE_CONFIG = 4

# Pickup yapilacak hedef konfigurasyonlar.
#   "5-15"        -> 5'ten 15'e kadar
#   "5,6,9-13"    -> karisik
#   "all"         -> kaynak haric tum konfigurasyonlar
TARGET_CONFIGS = "all"

# Hangi MCE satirlari (operandlar)? Asagidakilerden biri ya da ikisi birlikte
# kullanilabilir; ikisi de verilirse ikisini de saglayan satirlar secilir.
#   OPERAND_ROWS  : "8-25", "8,10,12-20", "all"
#   OPERAND_TYPES : ["THIC", "CRVT", "PRAM"]  ya da None (tip filtresi yok)
OPERAND_ROWS = "all"
OPERAND_TYPES = None

# Bu tiplerdeki satirlara asla dokunulmaz (sicaklik/basinc vb. degerleri
# her konfigurasyonda elle girilmis olmali).
EXCLUDE_TYPES = ["TEMP", "PRES", "CONF", "WAVE", "WLWT", "PRWV",
                 "XFIE", "YFIE", "FLWT", "FLTP", "NOTE", "MOFF"]

# Hucre zaten baska bir solve'a (Config Pickup, Variable, ...) sahipse ustune
# yazilsin mi? False ise sadece Fixed hucreler cevrilir.
OVERWRITE_EXISTING = True

# True: hicbir sey degistirmez, sadece ne yapacagini listeler.
DRY_RUN = False

# Sadece extension modda: True ise is bitince acik dosyayi kaydeder.
SAVE_AT_END = False

# Satir listesini (tip, parametre, kaynak deger) yazdir. Kapatmak biraz hizlandirir.
VERBOSE = True


# =============================================================================
# YARDIMCILAR
# =============================================================================

def parse_list(spec, n_max, exclude=None):
    """ "5-15, 18" / "all" / [5, 6] -> [5, 6, ..., 15, 18] """
    if spec is None or (isinstance(spec, str) and spec.strip().lower() == "all"):
        out = list(range(1, n_max + 1))
    elif isinstance(spec, (list, tuple, range)):
        out = [int(x) for x in spec]
    else:
        out = []
        for part in str(spec).replace(";", ",").split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                a, b = part.split("-", 1)
                out.extend(range(int(a), int(b) + 1))
            else:
                out.append(int(part))
    out = sorted(set(x for x in out if 1 <= x <= n_max and x != exclude))
    return out


def connect():
    """MODE'a gore standalone ya da Interactive Extension baglantisi kurar."""
    key = winreg.OpenKey(winreg.ConnectRegistry(None, winreg.HKEY_CURRENT_USER),
                         r"Software\Zemax", 0, winreg.KEY_READ)
    zemax_root = winreg.QueryValueEx(key, "ZemaxRoot")[0]
    winreg.CloseKey(key)

    clr.AddReference(os.path.join(zemax_root, r"ZOS-API\Libraries\ZOSAPI_NetHelper.dll"))
    import ZOSAPI_NetHelper
    if not ZOSAPI_NetHelper.ZOSAPI_Initializer.Initialize():
        raise RuntimeError("ZOS-API baslatilamadi (ZOSAPI_Initializer).")
    zos_dir = ZOSAPI_NetHelper.ZOSAPI_Initializer.GetZemaxDirectory()
    clr.AddReference(os.path.join(zos_dir, "ZOSAPI.dll"))
    clr.AddReference(os.path.join(zos_dir, "ZOSAPI_Interfaces.dll"))
    import ZOSAPI

    conn = ZOSAPI.ZOSAPI_Connection()
    if MODE == "standalone":
        app = conn.CreateNewApplication()
        if app is None:
            raise RuntimeError("Standalone OpticStudio baslatilamadi.")
    else:
        app = conn.ConnectAsExtension(0)
        if app is None:
            raise RuntimeError("Baglanilamadi. OpticStudio'da Programming > "
                               "Interactive Extension'a tikladin mi?")
    if not app.IsValidLicenseForAPI:
        raise RuntimeError("Lisans ZOS-API icin gecerli degil.")
    return ZOSAPI, conn, app, app.PrimarySystem


def thermal_solve_type(ZOSAPI):
    """SolveType enum'undaki thermal pickup degerini bulur (surumden bagimsiz)."""
    st = ZOSAPI.Editors.SolveType
    for name in ("ThermalPickup", "ConfigThermalPickup", "MCEThermalPickup"):
        if hasattr(st, name):
            return getattr(st, name), name
    names = [n for n in dir(st) if "ickup" in n]
    raise RuntimeError("SolveType icinde thermal pickup bulunamadi. Pickup iceren "
                       "isimler: %s" % ", ".join(names))


_SUB_ATTR = None      # "_S_ThermalPickup" vb.; ilk hucrede bulunur
_HAS_OPERAND = None


def set_thermal_pickup(cell, st_enum, source_cfg, row):
    global _SUB_ATTR, _HAS_OPERAND
    sd = cell.CreateSolveType(st_enum)
    if _SUB_ATTR is None:
        for attr in ("_S_ThermalPickup", "_S_ConfigThermalPickup"):
            if hasattr(sd, attr):
                _SUB_ATTR = attr
                break
        if _SUB_ATTR is None:
            raise RuntimeError("Solve nesnesinde thermal pickup arayuzu yok.")
        _HAS_OPERAND = hasattr(getattr(sd, _SUB_ATTR), "Operand")
    sub = getattr(sd, _SUB_ATTR)
    sub.Configuration = source_cfg
    if _HAS_OPERAND:                # bazi surumlerde var: ayni satiri gosterir
        sub.Operand = row
    cell.SetSolveData(sd)


def cell_text(cell):
    try:
        return "%.6g" % cell.DoubleValue
    except Exception:
        try:
            return str(cell.Value)
        except Exception:
            return "?"


# =============================================================================
# ANA AKIS
# =============================================================================

def main():
    ZOSAPI, conn, app, TheSystem = connect()
    try:
        run(ZOSAPI, app, TheSystem)
    finally:
        if MODE == "standalone":
            app.CloseApplication()


def run(ZOSAPI, app, TheSystem):
    t0 = time.time()
    if MODE == "standalone":
        if not os.path.isfile(INPUT_FILE):
            raise FileNotFoundError("INPUT_FILE bulunamadi: %s" % INPUT_FILE)
        if not TheSystem.LoadFile(INPUT_FILE, False):
            raise RuntimeError("Dosya acilamadi: %s" % INPUT_FILE)

    # Her degisiklikte sistemi/pencereleri yeniden hesaplamayi kapat
    # (yavasligin ana sebebi bu).
    old_update = None
    try:
        old_update = TheSystem.UpdateMode
        TheSystem.UpdateMode = ZOSAPI.LensUpdateMode.None_ if hasattr(
            ZOSAPI.LensUpdateMode, "None_") else getattr(ZOSAPI.LensUpdateMode, "None")
    except Exception:
        pass
    old_show = None
    if MODE != "standalone":
        try:
            old_show = app.ShowChangesInUI
            app.ShowChangesInUI = False
        except Exception:
            pass
    try:
        apply(ZOSAPI, TheSystem)
    finally:
        if old_update is not None:
            try:
                TheSystem.UpdateMode = old_update
            except Exception:
                pass
        if old_show is not None:
            try:
                app.ShowChangesInUI = old_show
            except Exception:
                pass

    if not DRY_RUN:
        TheSystem.MCE.SetCurrentConfiguration(SOURCE_CONFIG)
        if MODE == "standalone":
            out = OUTPUT_FILE or os.path.splitext(INPUT_FILE)[0] + "_TPICKUP.zmx"
            TheSystem.SaveAs(out)
            print("Kaydedildi: %s" % out)
        elif SAVE_AT_END:
            TheSystem.Save()
            print("Dosya kaydedildi.")
        else:
            print("Degisiklikler acik dosyada. Kontrol edip OpticStudio'dan kaydet.")
    print("Sure: %.1f s" % (time.time() - t0))


def apply(ZOSAPI, TheSystem):
    mce = TheSystem.MCE
    n_cfg = mce.NumberOfConfigurations
    n_ops = mce.NumberOfOperands
    print("Dosya          : %s" % TheSystem.SystemFile)
    print("Konfigurasyon  : %d   MCE satiri: %d" % (n_cfg, n_ops))

    if not 1 <= SOURCE_CONFIG <= n_cfg:
        raise ValueError("SOURCE_CONFIG=%d gecersiz (1..%d)." % (SOURCE_CONFIG, n_cfg))

    targets = parse_list(TARGET_CONFIGS, n_cfg, exclude=SOURCE_CONFIG)
    rows = parse_list(OPERAND_ROWS, n_ops)
    want_types = set(t.upper() for t in OPERAND_TYPES) if OPERAND_TYPES else None
    excl_types = set(t.upper() for t in EXCLUDE_TYPES)

    st_enum, st_name = thermal_solve_type(ZOSAPI)

    # --- secilecek satirlari belirle --------------------------------------
    sel = []
    if VERBOSE:
        print("\nSatir  Tip    Param1 Param2 Param3   Kaynak(C%d)" % SOURCE_CONFIG)
    for r in rows:
        op = mce.GetOperandAt(r)
        typ = str(op.TypeName).strip().upper()
        if typ in excl_types or (want_types and typ not in want_types):
            continue
        sel.append((op, r, typ))
        if not VERBOSE:
            continue
        src = op.GetOperandCell(SOURCE_CONFIG)
        print("%5d  %-5s  %6d %6d %6d   %s [%s]" % (
            r, typ, op.Param1, op.Param2, op.Param3,
            cell_text(src), src.GetSolveData().Type.ToString()))

    print("\nKaynak config : %d" % SOURCE_CONFIG)
    print("Hedef config  : %s" % targets)
    print("Secilen satir : %d adet" % len(sel))
    if not sel or not targets:
        print("Yapilacak is yok.")
        return

    # --- uygula ------------------------------------------------------------
    done, skipped, failed = 0, [], []
    for op, r, typ in sel:
        for c in targets:
            cell = op.GetOperandCell(c)
            cur_sd = cell.GetSolveData()
            cur = cur_sd.Type.ToString()
            if cur == st_name:
                # zaten ayni kaynaktan thermal pickup ise dokunma
                try:
                    if getattr(cur_sd, _SUB_ATTR or "_S_ThermalPickup").Configuration == SOURCE_CONFIG:
                        continue
                except Exception:
                    pass
            elif not OVERWRITE_EXISTING and cur != "Fixed":
                skipped.append((r, typ, c, cur))
                continue

            if DRY_RUN:
                print("  [DRY] satir %d (%s) config %d : %s -> T(%d)"
                      % (r, typ, c, cur, SOURCE_CONFIG))
                done += 1
                continue
            try:
                set_thermal_pickup(cell, st_enum, SOURCE_CONFIG, r)
                new = cell.GetSolveData().Type.ToString()
                if new != st_name:
                    failed.append((r, typ, c, "OpticStudio kabul etmedi (%s)" % new))
                else:
                    done += 1
            except Exception as e:
                failed.append((r, typ, c, str(e).splitlines()[0]))

    print("\n%s %d hucre thermal pickup yapildi." % ("[DRY_RUN]" if DRY_RUN else "", done))
    if skipped:
        print("Atlanan (mevcut solve korundu, OVERWRITE_EXISTING=False): %d" % len(skipped))
        for r, typ, c, cur in skipped:
            print("  satir %d %-5s config %d : %s" % (r, typ, c, cur))
    if failed:
        print("BASARISIZ: %d  (bu operand tipi thermal pickup desteklemiyor olabilir)" % len(failed))
        for r, typ, c, msg in failed:
            print("  satir %d %-5s config %d : %s" % (r, typ, c, msg))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("HATA: %s" % exc)
        sys.exit(1)
