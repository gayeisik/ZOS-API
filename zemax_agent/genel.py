"""Her şey için ayrı araç yazmamak için genel araçlar.

ayar_oku / ayar_yaz : SystemData altındaki herhangi bir ayar (System Explorer'daki
                      her şey), ör. "Aperture.AFocalImageSpace", "Aperture.ApertureValue",
                      "Fields.GetField(2).Y", "Wavelengths.GetWavelength(1).Wavelength".
kod_calistir        : Açık tasarım üzerinde kısa bir ZOS-API Python kodu çalıştırır.
                      Dosya kaydetme/kapatma, dosya sistemi ve import engellidir.
"""

from __future__ import annotations

import contextlib
import io
import math
import re
import traceback

import numpy as np

_ADIM = re.compile(r"^(\w+)(?:\((\s*-?\d+\s*(?:,\s*-?\d+\s*)*)?\))?$")


def _git(kok, yol: str):
    """Noktalı yolu izler; 'GetField(2)' gibi tamsayı argümanlı Get... çağrılarına izin verir."""
    obj = kok
    for parca in [p.strip() for p in yol.split(".") if p.strip()]:
        m = _ADIM.match(parca)
        if not m:
            raise ValueError(f"Yol parçası anlaşılmadı: {parca!r}")
        ad, argstr = m.group(1), m.group(2)
        if ad.startswith("_"):
            raise ValueError("Gizli alanlara erişilemez.")
        hedef = getattr(obj, ad)
        if "(" in parca:
            if not ad.startswith("Get"):
                raise ValueError("Yol içinde yalnızca Get... ile başlayan çağrılar kullanılabilir.")
            args = [int(a) for a in argstr.split(",")] if argstr else []
            hedef = hedef(*args)
        obj = hedef
    return obj


def _enum_mu(v) -> bool:
    try:
        return bool(v.GetType().IsEnum)
    except Exception:
        return False


def _deger(v):
    if isinstance(v, (bool, int, float, str)) or v is None:
        return v
    if _enum_mu(v):
        return str(v)
    return None


def ayar_oku(kok, yol: str = "") -> dict:
    obj = _git(kok, yol)
    d = _deger(obj)
    if d is not None or obj is None:
        return {"yol": yol, "deger": d}
    # bir nesne: basit özelliklerini listele
    ozellikler, alt = {}, []
    for ad in dir(obj):
        if ad.startswith("_") or ad[0].islower():
            continue
        try:
            v = getattr(obj, ad)
        except Exception:
            continue
        if callable(v):
            if ad.startswith("Get"):
                alt.append(ad + "(...)")
            continue
        dv = _deger(v)
        if dv is not None:
            ozellikler[ad] = dv
        elif v is not None:
            alt.append(ad)
    return {"yol": yol or "(SystemData)", "ayarlar": ozellikler,
            "alt_nesneler": sorted(alt)[:80]}


def _cevir(mevcut, deger):
    if isinstance(mevcut, bool):
        if isinstance(deger, bool):
            return deger
        s = str(deger).strip().lower()
        if s in ("true", "1", "evet", "açık", "acik", "on", "yes"):
            return True
        if s in ("false", "0", "hayır", "hayir", "kapalı", "kapali", "off", "no"):
            return False
        raise ValueError(f"Açık/kapalı değeri anlaşılmadı: {deger!r}")
    if isinstance(mevcut, int):
        return int(float(deger))
    if isinstance(mevcut, float):
        return float(deger)
    if isinstance(mevcut, str):
        return str(deger)
    if _enum_mu(mevcut):
        import System  # pythonnet
        return System.Enum.Parse(mevcut.GetType(), str(deger), True)
    raise ValueError("Bu basit bir ayar değil; zemax_kod_calistir ile yapın.")


def ayar_yaz(kok, yol: str, deger) -> dict:
    if "." in yol:
        ust_yol, ad = yol.rsplit(".", 1)
    else:
        ust_yol, ad = "", yol
    ust = _git(kok, ust_yol)
    once = getattr(ust, ad)
    setattr(ust, ad, _cevir(once, deger))
    return {"yol": yol, "once": _deger(once), "simdi": _deger(getattr(ust, ad))}


# Açık dosyanın üstüne yazmayı, dosyayı kapatmayı ve bilgisayarda dosya işlemlerini engelle.
YASAK = [
    (r"\b(import|__import__|exec|eval|compile|globals|locals|getattr|setattr|open)\b",
     "import / exec / eval / open / getattr kullanılamaz (np ve math hazır)"),
    (r"\b(os|sys|shutil|subprocess|pathlib|System\.IO)\b", "dosya sistemi erişimi yok"),
    (r"\.(Save|SaveAs|LoadFile|New|CloseApplication|MakeSequential|MakeNonSequential|"
     r"ConvertToNSC|CopySystem)\s*\(", "dosya kaydetme/açma/kapatma yok; "
     "kayıt için zemax_kopya_kaydet kullanın"),
    (r"\.Close\s*\(\s*(True|False|1|0)", "tasarım kapatılamaz"),
    (r"__\w+__", "gizli alanlara erişim yok"),
]


def kod_kontrol(kod: str) -> str | None:
    for desen, neden in YASAK:
        if re.search(desen, kod):
            return neden
    return None


def kod_calistir(system, zosapi, kod: str, sinir: int = 8000) -> dict:
    sorun = kod_kontrol(kod)
    if sorun:
        return {"error": f"Kod çalıştırılmadı: {sorun}."}
    ortam = {"system": system, "TheSystem": system, "ZOSAPI": zosapi,
             "np": np, "math": math, "sonuc": {}}
    cikti = io.StringIO()
    try:
        with contextlib.redirect_stdout(cikti):
            exec(compile(kod, "<zemax_kod>", "exec"), ortam)
    except Exception as e:
        iz = traceback.format_exception(type(e), e, e.__traceback__)
        return {"error": f"{type(e).__name__}: {e}",
                "satir": "".join(iz[-3:])[-1500:],
                "cikti": cikti.getvalue()[-2000:]}
    out = cikti.getvalue()
    return {"cikti": out[:sinir] + (" ...(kısaltıldı)" if len(out) > sinir else ""),
            "sonuc": {k: (v if isinstance(v, (bool, int, float, str, list, dict)) or v is None
                          else str(v)) for k, v in ortam["sonuc"].items()}}
