# -*- coding: utf-8 -*-
"""
GHOST VE TOZ ANALİZİ - ARAYÜZ (ZOS-API, Python, standalone)

Ghost_Toz_Analizi.py'yi tek pencereden çalıştırır: dosya ve config seçimi,
tasarım yönü, ghost (çift yansıma) ve toz ayarları, PDF rapor. Lens dosyasına
dokunulmaz; çıktılar <lens klasörü>/GHOST_TOZ/ altına yazılır. Ayarlar bir
sonraki çalıştırma için kullanıcı klasörüne (.zos_ghost_toz_ayarlar.json)
kaydedilir. Tema ve OpticStudio iş parçacığı Narcissus_Arayuz.py ile ortaktır.

GEREKENLER
  OpticStudio (ZOS-API lisansı), Python 3 (64 bit), pythonnet 3, numpy, matplotlib.
"""

import json
import math
import os
import queue
import sys

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText
except ImportError:
    tk = None

from Narcissus_Arayuz import TH, ZosWorker, _karistir, apply_theme, parse_configs, parse_floats

SETTINGS_FILE = os.path.join(os.path.expanduser("~"), ".zos_ghost_toz_ayarlar.json")

DEFAULTS = {
    "file": "",
    "configs": "hepsi",
    "yon": "otomatik",
    "ghost": True,
    "toz": True,
    "R": "1",              # %
    "Rdet": "0",           # %
    "piksel": "15",
    "liste": "30",
    "tozlar": "10, 25, 50, 100",
    "esik": "1",           # %
    "alan": "5",
    "isin": "15",
}


def build_ayar(cfg, n_cfg):
    tozlar = parse_floats(cfg["tozlar"]) or []
    if cfg["toz"] and not tozlar:
        raise ValueError("Toz çapı listesi boş.")
    a = dict(mod="standalone", configler=parse_configs(cfg["configs"], n_cfg), tasarimYonu=cfg["yon"],
             ghost=bool(cfg["ghost"]), toz=bool(cfg["toz"]), R=float(cfg["R"]) / 100.0,
             Rdet=float(cfg["Rdet"]) / 100.0, piksel_um=float(cfg["piksel"]), ghostListe=int(cfg["liste"]),
             tozlar_um=tuple(tozlar), tozEsik=float(cfg["esik"]) / 100.0, alanSayisi=int(cfg["alan"]),
             isinYogunlugu=int(cfg["isin"]))
    if not (a["ghost"] or a["toz"]):
        raise ValueError("En az bir analiz seçin (ghost ya da toz).")
    if not 0 < a["R"] < 1 or not 0 <= a["Rdet"] < 1:
        raise ValueError("Yansıma yüzdeleri 0-100 arasında olmalı.")
    if a["piksel_um"] <= 0 or a["alanSayisi"] < 3 or a["isinYogunlugu"] < 5:
        raise ValueError("Piksel > 0, alan sayısı >= 3, ışın ızgarası >= 5 olmalı.")
    return a


def read_info(app, Z, path):
    s = app.PrimarySystem
    if not s.LoadFile(path, False):
        raise RuntimeError("Dosya açılamadı: %s" % path)
    import zos_common as zc
    n_cfg = int(s.MCE.NumberOfConfigurations)
    out = dict(n_cfg=n_cfg, configs=[])
    for c in range(1, n_cfg + 1):
        s.MCE.SetCurrentConfiguration(c)
        t0 = float(s.LDE.GetSurfaceAt(0).Thickness)
        out["configs"].append(dict(config=c, n_sur=int(s.LDE.NumberOfSurfaces), stop=int(s.LDE.StopSurface),
                                   t0=t0))
    s.MCE.SetCurrentConfiguration(1)
    out["field_type"] = zc.ad(s.SystemData.Fields.GetFieldType())
    try:
        out["units"] = zc.ad(s.SystemData.Units.LensUnits)
    except Exception:
        out["units"] = "?"
    return out


def run_job(app, Z, path, ayar):
    import Ghost_Toz_Analizi as gt
    import zos_common as zc
    zc.stil_ayarla()
    s = app.PrimarySystem
    if not s.LoadFile(path, False):
        raise RuntimeError("Dosya açılamadı: %s" % path)
    pdf = gt.calistir(app, Z, s, ayar)
    return dict(pdf=pdf, klasor=os.path.join(os.path.dirname(path), gt.CIKTI))


class GhostHeader:
    """Üst şerit: mercekten dedektöre giden ışık, iki yüzey arasında sekip dedektöre
    ulaşan soluk bir ghost ışını ve havada süzülen toz taneleri."""

    def __init__(self, parent, height=118):
        self.h = height
        self.c = tk.Canvas(parent, height=height, highlightthickness=0, bg="#070d1c")
        self.c.pack(fill="x", side="top")
        self.t = 0.0
        self.boost = 0.0
        self.target = 0.0
        self.toz = [(0.07 * k * 997 % 1.0, 0.13 * k * 613 % 1.0, 1 + k % 3) for k in range(1, 15)]
        self.c.bind("<Configure>", lambda e: self.draw())
        self.tick()

    def set_busy(self, busy):
        self.target = 1.0 if busy else 0.0

    def tick(self):
        self.t += 0.06
        self.boost += (self.target - self.boost) * 0.06
        self.draw()
        self.c.after(70, self.tick)

    def draw(self):
        c = self.c
        w = max(c.winfo_width(), 400)
        h = self.h
        c.delete("all")
        for k in range(12):
            c.create_rectangle(0, h * k / 12, w, h * (k + 1) / 12 + 1,
                               fill=_karistir("#0b1730", "#050913", k / 11), outline="")
        y0 = h / 2
        L1, L2, D = 40, 120, 190                       # mercek yüzeyleri ve dedektör (x)
        c.create_polygon([L1, y0 - 40, L1 - 9, y0, L1, y0 + 40, L2 - 70, y0 + 40, L2 - 61, y0, L2 - 70, y0 - 40],
                         fill="#1d3f6e", outline="#6fa8e8", smooth=True)
        c.create_rectangle(L2 - 20, y0 - 26, L2 - 12, y0 + 26, fill="#24507e", outline="#6fa8e8")
        c.create_rectangle(D, y0 - 22, D + 6, y0 + 22, fill="#45b8ff", outline="")
        for sgn in (-1, 1):                            # ana ışın demeti
            c.create_line(0, y0 + sgn * 32, L1, y0 + sgn * 32, L2 - 16, y0 + sgn * 12, D, y0,
                          fill="#7fd4ff", width=2)
        p = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(self.t * 1.4)) * (0.4 + 0.6 * self.boost)
        gr = _karistir("#070d1c", "#ff4f9a", p)        # ghost: arka yüzden yansıyıp öne, sonra dedektöre
        c.create_line(L1, y0 - 26, L2 - 16, y0 - 10, L1 + 4, y0 + 6, D, y0 + 18, fill=gr, width=2, dash=(5, 3))
        for (fx, fy, r) in self.toz:                   # toz taneleri
            x = 10 + (fx * (D - 20) + 12 * self.t * (0.3 + fy)) % (D - 20)
            y = 8 + (fy * (h - 16) + 4 * math.sin(self.t + fx * 9)) % (h - 16)
            c.create_oval(x - r, y - r, x + r, y + r, fill="#c9b98f", outline="")
        x0 = 230
        for dx, dy, col in ((2, 2, "#02060d"), (0, 0, "#eaf6ff")):
            c.create_text(x0 + dx, 34 + dy, text="GHOST VE TOZ ANALİZİ", anchor="w", fill=col,
                          font=("Segoe UI", 20, "bold"))
        c.create_text(x0 + 2, 64, anchor="w", fill="#a9c8f0", font=("Segoe UI", 10),
                      text="çift yansıma ghost'ları  •  toz gölgesi ve izin verilen toz boyutu  •  multi-config  •  "
                           "PDF rapor")
        c.create_text(x0 + 2, 92, anchor="w", fill="#7d95c2", font=("Segoe UI", 9, "italic"),
                      text="Ghost: paraksiyel, eksen üzerinde (GFG gibi).  Toz: gerçek ışın izleme, en kötü alan.")


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("ZOS-API Ghost ve Toz Analizi")
        self.root.geometry("1180x860")
        apply_theme(self.root)
        self.ui = queue.Queue()
        self.worker = ZosWorker(self.ui)
        self.worker.start()
        self.info = None
        self.loaded_path = ""
        self.busy = False
        self.last_folder = None
        s = load_settings()
        self.v = {k: (tk.BooleanVar(value=v) if isinstance(v, bool) else tk.StringVar(value=str(v)))
                  for k, v in s.items()}
        self.build()
        self.update_states()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(100, self.poll)

    def build(self):
        root, V = self.root, self.v
        self.header = GhostHeader(root)
        tk.Frame(root, height=3, bg=TH["accent"]).pack(fill="x")
        main = ttk.Frame(root, padding=6)
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=1)
        main.columnconfigure(1, weight=1)
        main.rowconfigure(1, weight=1)
        left, right = ttk.Frame(main), ttk.Frame(main)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 0))

        f = ttk.LabelFrame(left, text="1. Dosya ve configler", padding=6)
        f.pack(fill="x", pady=3)
        f.columnconfigure(0, weight=1)
        ttk.Entry(f, textvariable=V["file"], width=46).grid(row=0, column=0, columnspan=2, sticky="we")
        ttk.Button(f, text="Seç...", command=self.choose_file).grid(row=0, column=2, padx=2)
        ttk.Button(f, text="Dosyayı Oku", command=self.load_file).grid(row=0, column=3, padx=2)
        self.file_info = ttk.Label(f, text="Dosya henüz okunmadı.", style="Hint.TLabel", wraplength=540,
                                   justify="left")
        self.file_info.grid(row=1, column=0, columnspan=4, sticky="w", pady=(4, 2))
        ttk.Label(f, text="Analiz edilecek configler:").grid(row=2, column=0, sticky="w")
        ttk.Entry(f, textvariable=V["configs"], width=16).grid(row=2, column=1, sticky="w")
        ttk.Label(f, text="'hepsi' ya da 1,3-5", style="Hint.TLabel").grid(row=2, column=2, columnspan=2, sticky="w")

        f = ttk.LabelFrame(left, text="2. Tasarım yönü", padding=6)
        f.pack(fill="x", pady=3)
        for k, (val, txt) in enumerate((("otomatik", "Otomatik (obje sonluysa ters)"),
                                        ("duz", "Düz: sahne → dedektör"),
                                        ("ters", "Ters: obje = dedektör"))):
            ttk.Radiobutton(f, text=txt, variable=V["yon"], value=val).grid(row=0, column=k, sticky="w", padx=(0, 10))
        ttk.Label(f, text="Ters tasarımda (Narcissus için kullanılan) yüzey listesi hesapta ters çevrilir, "
                          "sahne sonsuzda kabul edilir.", style="Hint.TLabel", wraplength=540).grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))

        f = ttk.LabelFrame(left, text="3. Ghost (çift yansıma)", padding=6)
        f.pack(fill="x", pady=3)
        ttk.Checkbutton(f, text="Ghost analizi", variable=V["ghost"], command=self.update_states).grid(
            row=0, column=0, columnspan=3, sticky="w")
        self.ghost_w = []
        for r, (lbl, key, hint) in enumerate((("Yüzey yansıması [%]:", "R", "tüm cam-hava yüzeyleri (I.99 = %1)"),
                                              ("Dedektör yansıması [%]:", "Rdet", "0 = dedektör-lens ghost'ları yok"),
                                              ("Listelenecek ghost:", "liste", "en kötü N ghost"))):
            a = ttk.Label(f, text=lbl)
            a.grid(row=r + 1, column=0, sticky="w", padx=(18, 0))
            e = ttk.Entry(f, textvariable=V[key], width=10)
            e.grid(row=r + 1, column=1, sticky="w")
            b = ttk.Label(f, text=hint, style="Hint.TLabel")
            b.grid(row=r + 1, column=2, sticky="w", padx=4)
            self.ghost_w += [a, e, b]

        f = ttk.LabelFrame(right, text="4. Toz", padding=6)
        f.pack(fill="x", pady=3)
        ttk.Checkbutton(f, text="Toz analizi", variable=V["toz"], command=self.update_states).grid(
            row=0, column=0, columnspan=3, sticky="w")
        self.toz_w = []
        for r, (lbl, key, hint) in enumerate((("Toz çapları [µm]:", "tozlar", "virgülle"),
                                              ("Görünürlük eşiği [%]:", "esik", "izin verilen toz buna göre"),
                                              ("Alan örnek sayısı:", "alan", "eksen .. tam alan, >= 3"),
                                              ("Göz bebeği ızgarası (n x n):", "isin", "ayak izi için"))):
            a = ttk.Label(f, text=lbl)
            a.grid(row=r + 1, column=0, sticky="w", padx=(18, 0))
            e = ttk.Entry(f, textvariable=V[key], width=16)
            e.grid(row=r + 1, column=1, sticky="w")
            b = ttk.Label(f, text=hint, style="Hint.TLabel")
            b.grid(row=r + 1, column=2, sticky="w", padx=4)
            self.toz_w += [a, e, b]

        f = ttk.LabelFrame(right, text="5. Dedektör", padding=6)
        f.pack(fill="x", pady=3)
        ttk.Label(f, text="Piksel aralığı [µm]:").grid(row=0, column=0, sticky="w")
        ttk.Entry(f, textvariable=V["piksel"], width=10).grid(row=0, column=1, sticky="w")
        ttk.Label(f, text="ghost ve toz hesabı için",
                  style="Hint.TLabel").grid(row=0, column=2, sticky="w", padx=4)

        f = ttk.Frame(right, padding=(0, 10))
        f.pack(fill="x")
        self.btn_run = ttk.Button(f, text="ÇALIŞTIR", style="Run.TButton", command=self.run)
        self.btn_run.pack(side="left")
        self.btn_folder = ttk.Button(f, text="Çıktı klasörünü aç", command=self.open_folder, state="disabled")
        self.btn_folder.pack(side="left", padx=8)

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

    def update_states(self):
        for w in self.ghost_w:
            w.configure(state="normal" if self.v["ghost"].get() else "disabled")
        for w in self.toz_w:
            w.configure(state="normal" if self.v["toz"].get() else "disabled")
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
        self.worker.submit(lambda app, Z: read_info(app, Z, p), "info")

    def on_info(self, info):
        self.info = info
        satir = ["%d config, alan tipi: %s, lens birimi: %s" % (info["n_cfg"], info["field_type"], info["units"])]
        for c in info["configs"][:8]:
            ters = math.isfinite(c["t0"]) and abs(c["t0"]) < 1e9
            satir.append("Config %d: %d yüzey, stop = S%d, obje %s -> otomatik yön: %s" % (
                c["config"], c["n_sur"], c["stop"], ("%.4g uzakta" % c["t0"]) if ters else "sonsuzda",
                "ters" if ters else "düz"))
        if info["n_cfg"] > 8:
            satir.append("...")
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
        self.worker.submit(lambda app, Z: run_job(app, Z, path, ayar), "run")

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
                    if result["pdf"]:
                        messagebox.showinfo("Bitti", "Ghost ve toz analizi tamamlandı.\n\n" + result["pdf"])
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
