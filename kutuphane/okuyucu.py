"""Dosyaları okuyup metin parçalarına (chunk) ayırır.

Desteklenenler:
  .pdf       : bilgisayarda yazılmış PDF'ler (taranmış PDF'lerde metin çıkmaz; uyarı verilir)
  .zmx       : Zemax tasarım dosyaları; Zemax açılmadan, dosya metni okunarak özetlenir
  .txt, .md  : düz metin

Her parça: {"text": ..., "page": sayfa_no veya None}
"""

from __future__ import annotations

import math
import os
import re

PARCA_UZUNLUK = 1500   # karakter

DESTEKLENEN = (".pdf", ".zmx", ".txt", ".md")


# ----------------------------------------------------------------- yardımcı
def _bol(text: str, page, limit: int = PARCA_UZUNLUK) -> list[dict]:
    """Metni paragraflardan bölerek ~limit karakterlik parçalara ayırır."""
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        return []
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n(?=[A-ZÇĞİÖŞÜ0-9])", text) if p.strip()]
    out, buf = [], ""
    for p in paras:
        while len(p) > limit:                       # çok uzun paragraf
            if buf:
                out.append(buf)
                buf = ""
            cut = p.rfind(" ", 0, limit)
            cut = cut if cut > limit // 2 else limit
            out.append(p[:cut])
            p = p[cut:].strip()
        if len(buf) + len(p) + 1 > limit and buf:
            out.append(buf)
            buf = p
        else:
            buf = f"{buf}\n{p}" if buf else p
    if buf:
        out.append(buf)
    return [{"text": t, "page": page} for t in out]


# ---------------------------------------------------------------------- PDF
def oku_pdf(path: str) -> tuple[list[dict], str | None]:
    try:
        import pymupdf
    except ImportError:          # eski sürüm adı
        import fitz as pymupdf
    parts, empty_pages = [], 0
    with pymupdf.open(path) as doc:
        n = doc.page_count
        for i, page in enumerate(doc, 1):
            t = page.get_text("text")
            if len(t.strip()) < 20:
                empty_pages += 1
            parts += _bol(t, i)
    warn = None
    if n and empty_pages / n > 0.5:
        warn = (f"{empty_pages}/{n} sayfada metin yok; dosya taranmış (resim) olabilir. "
                "Yazı tanıma (OCR) gerekir.")
    return parts, warn


# ---------------------------------------------------------------------- ZMX
def _zmx_metin(path: str) -> str:
    raw = open(path, "rb").read()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    if raw[:3] == b"\xef\xbb\xbf":
        return raw[3:].decode("utf-8", "replace")
    if raw[1:2] == b"\x00":                     # BOM'suz UTF-16 LE
        return raw.decode("utf-16-le", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1254", "replace")


def _num(s, default=None):
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def zmx_ozet(path: str) -> dict:
    """Zemax .zmx dosyasından temel bilgileri çıkarır (Zemax gerekmez)."""
    info = {"name": "", "units": "", "aperture": "", "wavelengths": [], "fields": [],
            "notes": [], "surfaces": []}
    cur = None
    for line in _zmx_metin(path).splitlines():
        s = line.strip()
        if not s:
            continue
        key, _, rest = s.partition(" ")
        rest = rest.strip()
        if key == "SURF":
            cur = {"no": int(_num((rest.split() or ["0"])[0], 0)), "radius": math.inf, "thickness": 0.0,
                   "glass": "", "comment": "", "stop": False, "type": "STANDARD", "conic": 0.0}
            info["surfaces"].append(cur)
        elif key == "NAME":
            info["name"] = rest.strip('"')
        elif key == "NOTE":
            txt = rest.split(None, 1)[1] if len(rest.split(None, 1)) > 1 else ""
            if txt.strip():
                info["notes"].append(txt.strip())
        elif key == "UNIT":
            info["units"] = rest.split()[0] if rest else ""
        elif key in ("ENPD", "FNUM", "OBNA", "FLOA") and not info["aperture"]:
            info["aperture"] = f"{key} {rest.split()[0] if rest else ''}"
        elif key == "WAVM":
            p = rest.split()
            if len(p) >= 2 and _num(p[1]):
                info["wavelengths"].append(_num(p[1]))
        elif key == "YFLN":
            info["fields"] = [v for v in (_num(x) for x in rest.split()) if v is not None]
        elif cur is not None:
            if key == "CURV":
                c = _num(rest.split()[0], 0.0)
                cur["radius"] = (1.0 / c) if c else math.inf
            elif key == "DISZ":
                v = rest.split()[0] if rest else "0"
                cur["thickness"] = math.inf if v.upper().startswith("INF") else _num(v, 0.0)
            elif key == "GLAS":
                cur["glass"] = rest.split()[0] if rest else ""
            elif key == "COMM":
                cur["comment"] = rest.strip('"')
            elif key == "STOP":
                cur["stop"] = True
            elif key == "TYPE":
                cur["type"] = rest.split()[0] if rest else ""
            elif key == "CONI":
                cur["conic"] = _num(rest.split()[0], 0.0)
    # YFLN çok sayıda sıfır içerebilir; kullanılan field sayısını bilemiyoruz, sondaki 0'ları at
    while len(info["fields"]) > 1 and info["fields"][-1] == 0:
        info["fields"].pop()
    info["wavelengths"] = [w for w in info["wavelengths"] if w and w > 0]
    return info


def _fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float) and math.isinf(v):
        return "Sonsuz"
    return f"{v:.4g}" if isinstance(v, float) else str(v)


def oku_zmx(path: str) -> tuple[list[dict], str | None]:
    z = zmx_ozet(path)
    glasses = sorted({s["glass"] for s in z["surfaces"]
                      if s["glass"] and s["glass"].upper() not in ("MIRROR",)})
    n_lens = sum(1 for s in z["surfaces"] if s["glass"] and s["glass"].upper() != "MIRROR")
    head = [f"Zemax tasarım dosyası: {os.path.basename(path)}",
            f"Başlık: {z['name'] or '-'}",
            f"Birim: {z['units'] or '-'} | Açıklık: {z['aperture'] or '-'}",
            f"Dalga boyları (µm): {', '.join(_fmt(w) for w in z['wavelengths']) or '-'}",
            f"Field değerleri: {', '.join(_fmt(f) for f in z['fields']) or '-'}",
            f"Yüzey sayısı: {len(z['surfaces'])} | Camlı yüzey sayısı: {n_lens}",
            f"Kullanılan camlar: {', '.join(glasses) or '-'}"]
    if z["notes"]:
        head.append("Notlar: " + " / ".join(z["notes"]))
    rows = ["Yüzey | Tip | Yarıçap | Kalınlık | Cam | Konik | Yorum"]
    for s in z["surfaces"]:
        rows.append(" | ".join([f"{s['no']}{' (STOP)' if s['stop'] else ''}", s["type"],
                                _fmt(s["radius"]), _fmt(s["thickness"]), s["glass"] or "-",
                                _fmt(s["conic"]), s["comment"] or ""]))
    parts = [{"text": "\n".join(head), "page": None}]
    parts += _bol("\n".join(rows).replace("\n", "\n\n"), None)  # tablo uzunsa böl
    warn = None if z["surfaces"] else "Yüzey bulunamadı; dosya biçimi tanınmadı."
    return parts, warn


# --------------------------------------------------------------------- genel
def oku(path: str) -> tuple[list[dict], str | None]:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return oku_pdf(path)
    if ext == ".zmx":
        return oku_zmx(path)
    if ext in (".txt", ".md"):
        with open(path, encoding="utf-8", errors="replace") as fh:
            return _bol(fh.read(), None), None
    raise ValueError(f"Desteklenmeyen dosya türü: {ext}")
