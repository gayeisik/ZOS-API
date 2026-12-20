# -*- coding: utf-8 -*-
"""
NARCISSUS ANALİZİ - ARAYÜZ (ZOS-API, Python, standalone)

NE YAPAR
  Narcissus_Birebir.py ve Narcissus_Gelismis.py'yi tek pencereden çalıştırır:
  dosya ve config seçimi, sıcaklıklar, tasarım hazırlığı, ghost dosyalarının
  üretimi, analiz sürümü ve PDF rapor. Orijinal dosyaya dokunulmaz; tüm
  işlemler <lens klasörü>/NARCISSUS/Config_c/ altındaki kopyalarda yapılır.

ARAYÜZ
  Tek pencerelik form (tkinter). "Dosyayı Oku" ile config sayısı, stop yüzeyi,
  dalga boyları ve alan tipi okunur. Ayarlar bir sonraki çalıştırma için
  kullanıcı klasörüne (.zos_narcissus_ayarlar.json) kaydedilir.

NASIL ÇALIŞIR (her config için)
   1. Tek config'lik kopya (MakeSingleConfiguration).
   2. Tasarım hazırlığı (makaledeki koşullar): solve/pickup'lar fixed,
      dedektör ile soğuk durak (LDE'deki stop) arasındaki yüzeyler silinir ->
      stop = yüzey 1; etkisiz coordinate break'ler ve dummy yüzeyler (iki
      tarafı hava) silinir, kalınlıkları önceki yüzeye eklenir; tilt/decenter
      varsa durur; kaplamasız yüzeyler raporlanır (istenirse kaplama atanır).
   3. Ghost dosyaları: her yüzey (2 .. son) için OpticStudio "Make Double Pass"
      ile tek yansımalı ghost sistemi kurulur, yansıtıcıya ghost kaplaması
      (makaledeki ayar I.99) verilir, GHsss000.zmx olarak kaydedilir.
      İstenirse Ghost Focus Generator ile elle üretilmiş dosyalar kullanılır.
   4. Seçilen sürüm(ler)le NITD analizi, config başına PNG/TXT ve tüm configler
      için A4 PDF rapor.

GEREKENLER
  OpticStudio (ZOS-API lisansı), Python 3 (64 bit), pythonnet 3, numpy, matplotlib.
"""

import contextlib
import io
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
except ImportError:
    tk = None

SETTINGS_FILE = os.path.join(os.path.expanduser("~"), ".zos_narcissus_ayarlar.json")

DEFAULTS = {
    "file": "",
    "configs": "hepsi",            # "hepsi" ya da "1,3-5"
    "govde": "300",
    "govde_mce": False,            # True: config'in sistem sıcaklığı
    "dedektor": "80",
    "ortam": "300",
    "ortam_mce": False,
    "surum": "ikisi",              # birebir | gelismis | ikisi
    "ghost_kaynagi": "otomatik",   # otomatik | mevcut
    "ghost_kaplama": "I.99",
    "apertur": True,
    "kaplama_ata": "",
    "alan_sayisi": "21",
    "isin": "21",
    "tepki": "",
    "tau_atm": "1.0",
    "bant": "",
    "vig_cfg": "",
}


def parse_configs(text, n_cfg):
    """'hepsi' / '' -> None; '1,3-5' -> [1, 3, 4, 5]."""
    t = (text or "").strip().lower()
    if t in ("", "hepsi", "all", "tümü", "tumu"):
        return None
    out = []
    for parca in re.split(r"[,\s;]+", t):
        if not parca:
            continue
        if "-" in parca:
            a, b = parca.split("-", 1)
            out += list(range(int(a), int(b) + 1))
        else:
            out.append(int(parca))
    kotu = [c for c in out if not 1 <= c <= max(1, n_cfg)]
    if kotu:
        raise ValueError("Dosyada olmayan config: %s (config sayısı %d)" % (kotu, n_cfg))
    return sorted(set(out))


def parse_floats(text):
    t = (text or "").strip()
    if not t:
        return None
    return [float(x) for x in re.split(r"[,\s;]+", t) if x]


def parse_temp(text, mce, ad):
    """'300' -> 300.0; '290, 300, 310' -> liste; mce=True -> 'MCE'."""
    if mce:
        return "MCE"
    v = parse_floats(text)
    if not v:
        raise ValueError("%s sıcaklığı boş." % ad)
    return v[0] if len(v) == 1 else v


def build_ayar(cfg, n_cfg):
    """Arayüz değerlerinden scriptlerin 'ayar' sözlüğü."""
    bant = parse_floats(cfg["bant"])
    if bant is not None and len(bant) != 2:
        raise ValueError("Bant iki sayı olmalı: alt, üst [um].")
    return dict(
        mod="standalone",
        configler=parse_configs(cfg["configs"], n_cfg),
        govde=parse_temp(cfg["govde"], cfg["govde_mce"], "Gövde"),
        dedektor=parse_temp(cfg["dedektor"], False, "Dedektör"),
        ortam=parse_temp(cfg["ortam"], cfg["ortam_mce"], "Ortam"),
        ghostKaynagi=cfg["ghost_kaynagi"],
        ghostKaplama=cfg["ghost_kaplama"].strip() or "I.99",
        aperturCevir=bool(cfg["apertur"]),
        kaplamaAta=cfg["kaplama_ata"].strip() or None,
        kopyalariYenile=False,
        vigCfg=cfg["vig_cfg"].strip() or None,
        vigCfgGhost=cfg["vig_cfg"].strip() or None,
        grafikGoster=False,
        alanSayisi=int(cfg["alan_sayisi"]),
        isinYogunlugu=int(cfg["isin"]),
        tepki=parse_floats(cfg["tepki"]),
        tauAtm=float(cfg["tau_atm"]),
        bant=tuple(bant) if bant else None,
    )


# =============================================================================
# OpticStudio iş parçacığı (tüm .NET çağrıları burada)
# =============================================================================
class _QueueWriter(io.TextIOBase):
    def __init__(self, q):
        self.q = q
        self.buf = ""

    def write(self, s):
        self.buf += s
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            self.q.put(("log", line))
        return len(s)


class ZosWorker(threading.Thread):
    def __init__(self, ui_queue):
        super().__init__(daemon=True)
        self.jobs = queue.Queue()
        self.ui = ui_queue
        self.app = None

    def run(self):
        zc = None
        while True:
            item = self.jobs.get()
            if item is None:
                break
            func, tag = item
            try:
                with contextlib.redirect_stdout(_QueueWriter(self.ui)):
                    import zos_common as zc
                    if self.app is None:
                        print("OpticStudio başlatılıyor (standalone)...")
                        self.app = zc.baglan("standalone")
                        print("OpticStudio bağlantısı hazır.")
                    result = func(self.app, zc.ZOSAPI)
                self.ui.put((tag, result, None))
            except BaseException as exc:   # SystemExit (zc.hata_cik) dahil
                self.ui.put((tag, None, "%s\n\n%s" % (exc, traceback.format_exc())))
        if self.app is not None and zc is not None:
            try:
                zc.kapat(self.app)
            except Exception:
                pass

    def submit(self, func, tag):
        self.jobs.put((func, tag))

    def stop(self):
        self.jobs.put(None)


def read_file_info(app, Z, path):
    import narcissus_ortak as nc
    import zos_common as zc
    s = app.PrimarySystem
    if not s.LoadFile(path, False):
        raise RuntimeError("Dosya açılamadı: %s" % path)
    n_cfg = int(s.MCE.NumberOfConfigurations)
    info = dict(n_cfg=n_cfg, configs=[])
    for c in range(1, n_cfg + 1):
        s.MCE.SetCurrentConfiguration(c)
        stop = int(s.LDE.StopSurface)
        t0 = float(s.LDE.GetSurfaceAt(0).Thickness)
        info["configs"].append(dict(
            config=c, n_sur=nc.nsur(s), stop=stop, t0=t0,
            temp=float(s.SystemData.Environment.Temperature),
            stop_comment=str(s.LDE.GetSurfaceAt(stop).Comment).strip() if stop > 0 else ""))
    s.MCE.SetCurrentConfiguration(1)
    info["waves"] = nc.wavelengths(s)
    info["field_type"] = zc.ad(s.SystemData.Fields.GetFieldType())
    return info


def run_job(app, Z, path, ayar, surum):
    import narcissus_ortak as nc
    import Narcissus_Birebir as nb
    import Narcissus_Gelismis as ng
    import zos_common as zc
    zc.stil_ayarla()
    s = app.PrimarySystem
    if not s.LoadFile(path, False):
        raise RuntimeError("Dosya açılamadı: %s" % path)
    analizler = []
    if surum in ("birebir", "ikisi"):
        analizler.append(nb.analiz_tanimi(app, Z, ayar))
    if surum in ("gelismis", "ikisi"):
        analizler.append(ng.analiz_tanimi(app, Z, ayar))
    pdfler = nc.calistir(app, Z, s, ayar, analizler)
    return dict(pdfler=pdfler, klasor=os.path.join(os.path.dirname(path), nc.CIKTI_KLASOR))


# =============================================================================
# ARAYÜZ
# =============================================================================
# "Soğuk" tema: soğutulmuş dedektör (koyu lacivert, buz mavisi vurgular)
TH = {
    "bg": "#0b1220", "panel": "#121c30", "field": "#1b2942", "border": "#2c4a73",
    "text": "#e4eefb", "hint": "#8fb0d6", "title": "#7fd4ff", "accent": "#1f8fe0",
    "accent2": "#45b8ff", "disabled": "#5c6f8c",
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
    style.configure("Run.TButton", background=TH["accent"], foreground="white", bordercolor=TH["accent2"],
                    font=("Segoe UI", 12, "bold"), padding=(26, 8))
    style.map("Run.TButton", background=[("active", TH["accent2"]), ("disabled", "#173250")],
              foreground=[("disabled", "#7f97b5")])
    style.configure("Cold.Horizontal.TProgressbar", background=TH["accent2"], troughcolor=TH["field"],
                    bordercolor=TH["border"], lightcolor=TH["accent2"], darkcolor=TH["accent"])


class ColdHeader:
    """Üst şerit: 'termal görüntü' üzerinde narcissus lekesi (iş sürerken belirginleşir)."""

    def __init__(self, parent, height=92):
        self.h = height
        self.c = tk.Canvas(parent, height=height, highlightthickness=0, bg="#050a14")
        self.c.pack(fill="x", side="top")
        self.t = 0.0
        self.boost = 0.0
        self.target = 0.0
        self.c.bind("<Configure>", lambda e: self.draw())
        self.tick()

    def set_busy(self, busy):
        self.target = 1.0 if busy else 0.0

    def tick(self):
        self.t += 0.06
        self.boost += (self.target - self.boost) * 0.08
        self.draw()
        self.c.after(70, self.tick)

    def draw(self):
        c = self.c
        w = max(c.winfo_width(), 400)
        h = self.h
        c.delete("all")
        # arka plan: sıcak sahne (ironbow) -> soğuk sağ taraf
        n = 48
        for k in range(n):
            f = k / (n - 1)
            r = int(90 * (1 - f) + 10 * f + 25 * math.sin(self.t * 0.5 + 6 * f) ** 2)
            g = int(30 * (1 - f) + 22 * f)
            b = int(40 * (1 - f) + 60 * f)
            c.create_rectangle(w * k / n, 0, w * (k + 1) / n + 1, h, fill="#%02x%02x%02x" % (r, g, b), outline="")
        # FPA görüntüsü: merkezde koyu narcissus lekesi
        x0, y0, s = 14, 10, h - 20
        steps = 14
        derin = 0.55 + 0.35 * self.boost + 0.08 * math.sin(self.t * 1.3)
        for k in range(steps, 0, -1):
            f = k / steps
            sic = 1 - derin * math.exp(-((1 - f) * 2.2) ** 2 / 0.9)
            r = int(255 * min(1, 0.3 + 0.9 * sic))
            g = int(255 * min(1, max(0, 1.3 * sic - 0.35)))
            b = int(255 * max(0, 0.9 * sic - 0.55))
            pad = (1 - f) * s / 2
            c.create_oval(x0 + pad, y0 + pad, x0 + s - pad, y0 + s - pad, fill="#%02x%02x%02x" % (r, g, b),
                          outline="")
        c.create_rectangle(x0, y0, x0 + s, y0 + s, outline="#9fd8ff", width=2)
        title = "NARCISSUS ANALİZİ"
        sub = "tasarım hazırlığı  •  ghost dosyaları  •  NITD (birebir / gelişmiş)  •  multi-config  •  PDF rapor"
        for dx, dy, col in ((2, 2, "#02060d"), (0, 0, "#eaf6ff")):
            c.create_text(x0 + s + 22 + dx, 30 + dy, text=title, anchor="w", fill=col, font=("Segoe UI", 20, "bold"))
        c.create_text(x0 + s + 24, 60, text=sub, anchor="w", fill="#a9d8ff", font=("Segoe UI", 10))


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("ZOS-API Narcissus Analizi")
        self.root.geometry("1220x900")
        apply_theme(self.root)
        self.ui = queue.Queue()
        self.worker = ZosWorker(self.ui)
        self.worker.start()
        self.info = None
        self.loaded_path = ""
        self.busy = False
        self.last_folder = None

        s = load_settings()
        self.v = {}
        for k, val in s.items():
            self.v[k] = tk.BooleanVar(value=val) if isinstance(val, bool) else tk.StringVar(value=str(val))
        self.build()
        self.update_states()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(100, self.poll)
        if s.get("file") and os.path.isfile(s["file"]):
            self.log("Son dosya: %s ('Dosyayı Oku' ile yükleyin)" % s["file"])

    # ---------------------------------------------------------------- layout
    def build(self):
        root = self.root
        self.header = ColdHeader(root)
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
        V = self.v

        # 1. dosya
        f = ttk.LabelFrame(left, text="1. Dosya ve configler", padding=6)
        f.pack(fill="x", pady=3)
        f.columnconfigure(0, weight=1)
        ttk.Entry(f, textvariable=V["file"], width=48).grid(row=0, column=0, columnspan=2, sticky="we")
        ttk.Button(f, text="Seç...", command=self.choose_file).grid(row=0, column=2, padx=2)
        ttk.Button(f, text="Dosyayı Oku", command=self.load_file).grid(row=0, column=3, padx=2)
        self.file_info = ttk.Label(f, text="Dosya henüz okunmadı.", style="Hint.TLabel", wraplength=560,
                                   justify="left")
        self.file_info.grid(row=1, column=0, columnspan=4, sticky="w", pady=(4, 2))
        ttk.Label(f, text="Analiz edilecek configler:").grid(row=2, column=0, sticky="w")
        ttk.Entry(f, textvariable=V["configs"], width=16).grid(row=2, column=1, sticky="w")
        ttk.Label(f, text="'hepsi' ya da 1,3-5", style="Hint.TLabel").grid(row=2, column=2, columnspan=2, sticky="w")

        # 2. sıcaklıklar
        f = ttk.LabelFrame(left, text="2. Sıcaklıklar [K]", padding=6)
        f.pack(fill="x", pady=3)
        ttk.Label(f, text="Gövde:").grid(row=0, column=0, sticky="w")
        self.e_govde = ttk.Entry(f, textvariable=V["govde"], width=18)
        self.e_govde.grid(row=0, column=1, sticky="w")
        ttk.Checkbutton(f, text="config'in sistem sıcaklığı (MCE TEMP)", variable=V["govde_mce"],
                        command=self.update_states).grid(row=0, column=2, sticky="w", padx=6)
        ttk.Label(f, text="Dedektör:").grid(row=1, column=0, sticky="w")
        ttk.Entry(f, textvariable=V["dedektor"], width=18).grid(row=1, column=1, sticky="w")
        ttk.Label(f, text="Ortam:").grid(row=2, column=0, sticky="w")
        self.e_ortam = ttk.Entry(f, textvariable=V["ortam"], width=18)
        self.e_ortam.grid(row=2, column=1, sticky="w")
        ttk.Checkbutton(f, text="config'in sistem sıcaklığı (MCE TEMP)", variable=V["ortam_mce"],
                        command=self.update_states).grid(row=2, column=2, sticky="w", padx=6)
        ttk.Label(f, text="Tek değer tüm configlere; virgülle ayrılmış liste config başına (seçilen config sırasıyla).",
                  style="Hint.TLabel", wraplength=560).grid(row=3, column=0, columnspan=3, sticky="w", pady=(4, 0))

        # 3. hazırlık ve ghost
        f = ttk.LabelFrame(left, text="3. Tasarım hazırlığı ve ghost dosyaları", padding=6)
        f.pack(fill="x", pady=3)
        ttk.Radiobutton(f, text="Otomatik: kopyada hazırlık + ghost dosyalarını kod üretsin (önerilen)",
                        variable=V["ghost_kaynagi"], value="otomatik", command=self.update_states).grid(
            row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text="Stop (LDE) öncesi yüzeyler silinir, etkisiz coordinate break ve dummy yüzeyler kaldırılır,\n"
                          "her yüzey için Make Double Pass ile tek yansımalı ghost dosyası kurulur.",
                  style="Hint.TLabel").grid(row=1, column=0, columnspan=3, sticky="w", padx=(18, 0))
        ttk.Label(f, text="Ghost yansıtıcı kaplaması:").grid(row=2, column=0, sticky="w", padx=(18, 0))
        self.e_gk = ttk.Entry(f, textvariable=V["ghost_kaplama"], width=10)
        self.e_gk.grid(row=2, column=1, sticky="w")
        ttk.Label(f, text="I.99 = %1 yansıtma (makaledeki ayar)", style="Hint.TLabel").grid(row=2, column=2, sticky="w")
        self.c_ap = ttk.Checkbutton(f, text="Yarı çapları dairesel apertüre çevir (soğuk dönüşü çaplar sınırlar)",
                                    variable=V["apertur"])
        self.c_ap.grid(row=3, column=0, columnspan=3, sticky="w", padx=(18, 0))
        ttk.Label(f, text="Kaplamasız yüzeylere ata:").grid(row=4, column=0, sticky="w", padx=(18, 0))
        self.e_ka = ttk.Entry(f, textvariable=V["kaplama_ata"], width=10)
        self.e_ka.grid(row=4, column=1, sticky="w")
        ttk.Label(f, text="boş = atama, sadece uyar", style="Hint.TLabel").grid(row=4, column=2, sticky="w")
        ttk.Radiobutton(f, text="Mevcut: Ghost Focus Generator ile elle üretilmiş dosyaları kullan (hazırlık yapılmaz)",
                        variable=V["ghost_kaynagi"], value="mevcut", command=self.update_states).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Label(f, text="Tek config: lens klasöründe; multi-config: NARCISSUS/Config_c klasörlerinde.",
                  style="Hint.TLabel").grid(row=6, column=0, columnspan=3, sticky="w", padx=(18, 0))

        # 4. sürüm
        f = ttk.LabelFrame(right, text="4. Analiz sürümü", padding=6)
        f.pack(fill="x", pady=3)
        for k, (val, txt) in enumerate((("ikisi", "İkisi de (iki ayrı PDF)"),
                                        ("birebir", "Birebir: Narcissus.zpl ile aynı"),
                                        ("gelismis", "Gelişmiş: ışın ışın, spektral"))):
            ttk.Radiobutton(f, text=txt, variable=V["surum"], value=val, command=self.update_states).grid(
                row=0, column=k, sticky="w", padx=(0, 10))

        # 5. gelişmiş ayarlar
        f = ttk.LabelFrame(right, text="5. Gelişmiş sürüm ayarları", padding=6)
        f.pack(fill="x", pady=3)
        self.gel_widgets = []
        rows = (("Alan örnek sayısı:", "alan_sayisi", "0 .. tam alan"),
                ("Göz bebeği ızgarası (n x n):", "isin", "daire içindeki ışınlar"),
                ("Dedektör tepkisi:", "tepki", "dalga boyu başına; boş = sabit"),
                ("Atmosfer geçirgenliği:", "tau_atm", "1 = orijinal varsayım"),
                ("Bant [um]:", "bant", "alt, üst; boş = ilk / son dalga boyu"))
        for r, (lbl, key, hint) in enumerate(rows):
            a = ttk.Label(f, text=lbl)
            a.grid(row=r, column=0, sticky="w")
            e = ttk.Entry(f, textvariable=V[key], width=18)
            e.grid(row=r, column=1, sticky="w")
            b = ttk.Label(f, text=hint, style="Hint.TLabel")
            b.grid(row=r, column=2, sticky="w", padx=4)
            self.gel_widgets += [a, e, b]

        # 6. birebir ayarlar
        f = ttk.LabelFrame(right, text="6. Birebir sürüm ayarları", padding=6)
        f.pack(fill="x", pady=3)
        f.columnconfigure(1, weight=1)
        a = ttk.Label(f, text="Vignetting Plot ayar dosyası (.CFG):")
        a.grid(row=0, column=0, sticky="w")
        e = ttk.Entry(f, textvariable=V["vig_cfg"], width=30)
        e.grid(row=0, column=1, sticky="we")
        b = ttk.Button(f, text="Seç...", command=self.choose_cfg)
        b.grid(row=0, column=2, padx=2)
        c = ttk.Label(f, text="Boş = OpticStudio'nun varsayılan ayarı. Makaledeki örnek: Ray Density 50, Field Density 100.",
                      style="Hint.TLabel", wraplength=520)
        c.grid(row=1, column=0, columnspan=3, sticky="w")
        self.bir_widgets = [a, e, b, c]

        # çalıştır
        f = ttk.Frame(right, padding=(0, 10))
        f.pack(fill="x")
        self.btn_run = ttk.Button(f, text="ÇALIŞTIR", style="Run.TButton", command=self.run)
        self.btn_run.pack(side="left")
        self.btn_folder = ttk.Button(f, text="Çıktı klasörünü aç", command=self.open_folder, state="disabled")
        self.btn_folder.pack(side="left", padx=8)

        # alt: durum + log
        bottom = ttk.Frame(main)
        bottom.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(6, 0))
        bottom.columnconfigure(0, weight=1)
        bottom.rowconfigure(2, weight=1)
        self.status = ttk.Label(bottom, text="Hazır.", style="Bar.TLabel")
        self.status.grid(row=0, column=0, sticky="w")
        self.pb = ttk.Progressbar(bottom, mode="indeterminate", style="Cold.Horizontal.TProgressbar")
        self.pb.grid(row=1, column=0, sticky="we", pady=2)
        self.txt = ScrolledText(bottom, height=14, bg="#070d18", fg="#cfe6ff", insertbackground="#cfe6ff",
                                font=("Consolas", 9), relief="flat")
        self.txt.grid(row=2, column=0, sticky="nsew")

    # ---------------------------------------------------------------- helpers
    def update_states(self):
        V = self.v
        self.e_govde.configure(state="disabled" if V["govde_mce"].get() else "normal")
        self.e_ortam.configure(state="disabled" if V["ortam_mce"].get() else "normal")
        oto = V["ghost_kaynagi"].get() == "otomatik"
        for w in (self.e_gk, self.c_ap, self.e_ka):
            w.configure(state="normal" if oto else "disabled")
        surum = V["surum"].get()
        for w in self.gel_widgets:
            w.configure(state="normal" if surum in ("gelismis", "ikisi") else "disabled")
        for w in self.bir_widgets:
            w.configure(state="normal" if surum in ("birebir", "ikisi") else "disabled")
        self.btn_run.configure(state="disabled" if (self.busy or self.info is None) else "normal")

    def log(self, msg):
        self.txt.insert("end", str(msg) + "\n")
        self.txt.see("end")

    def set_busy(self, busy, text=""):
        self.busy = busy
        self.header.set_busy(busy)
        if busy:
            self.pb.start(12)
        else:
            self.pb.stop()
        self.status.configure(text=text)
        self.update_states()

    def choose_file(self):
        p = filedialog.askopenfilename(title="Zemax dosyası", filetypes=[("Zemax", "*.zmx *.zos"), ("Tümü", "*.*")])
        if p:
            self.v["file"].set(p)

    def choose_cfg(self):
        p = filedialog.askopenfilename(title="Vignetting Plot ayar dosyası", filetypes=[("CFG", "*.cfg"), ("Tümü", "*.*")])
        if p:
            self.v["vig_cfg"].set(p)

    def open_folder(self):
        if self.last_folder and os.path.isdir(self.last_folder):
            try:
                os.startfile(self.last_folder)
            except Exception as e:
                messagebox.showerror("Hata", str(e))

    def load_file(self):
        p = self.v["file"].get().strip().strip('"')
        if not os.path.isfile(p):
            messagebox.showerror("Hata", "Dosya bulunamadı:\n%s" % p)
            return
        self.set_busy(True, "Dosya okunuyor...")
        self.worker.submit(lambda app, Z: read_file_info(app, Z, p), "info")

    def on_info(self, info):
        self.info = info
        satir = ["%d config, alan tipi: %s, dalga boyları: %s um" % (
            info["n_cfg"], info["field_type"], ", ".join("%g" % w for w in info["waves"]))]
        for c in info["configs"][:8]:
            satir.append("Config %d: %d yüzey, stop = S%d%s, obje (dedektör) mesafesi %.4g, T = %.1f °C%s" % (
                c["config"], c["n_sur"] + 1, c["stop"], (' "%s"' % c["stop_comment"]) if c["stop_comment"] else "",
                c["t0"], c["temp"], "" if c["stop"] == 1 else "  -> S1..S%d silinecek" % (c["stop"] - 1)))
        if info["n_cfg"] > 8:
            satir.append("...")
        if any(abs(c["t0"]) > 1e9 for c in info["configs"]):
            satir.append("UYARI: obje sonsuzda; tasarım ters (dedektör = obje) olmalı.")
        self.file_info.configure(text="\n".join(satir))

    def collect(self):
        return {k: (v.get() if isinstance(v, tk.BooleanVar) else v.get().strip()) for k, v in self.v.items()}

    def run(self):
        cfg = self.collect()
        try:
            ayar = build_ayar(cfg, self.info["n_cfg"])
        except Exception as e:
            messagebox.showerror("Ayar hatası", str(e))
            return
        save_settings(cfg)
        path = self.loaded_path
        self.txt.delete("1.0", "end")
        self.set_busy(True, "Analiz sürüyor...")
        self.worker.submit(lambda app, Z: run_job(app, Z, path, ayar, cfg["surum"]), "run")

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
                elif tag == "info":
                    self.loaded_path = self.v["file"].get().strip().strip('"')
                    self.on_info(result)
                elif tag == "run":
                    self.last_folder = result["klasor"]
                    self.btn_folder.configure(state="normal")
                    pdf = [p for p in result["pdfler"].values() if p]
                    if pdf:
                        messagebox.showinfo("Bitti", "Narcissus analizi tamamlandı.\n\n" + "\n".join(pdf))
                    else:
                        messagebox.showwarning("Bitti", "Analiz edilen config yok; PDF yazılmadı. Log'a bakın.")
                self.update_states()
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
            if k in saved and type(saved[k]) is type(s[k]):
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
