"""Dil modelinin çağırabileceği araçlar: şemalar ve çalıştırıcı.

Güvenlik kuralları burada uygulanır:
  * Kayıt yalnızca çıktı klasörüne yapılır; orijinal dosyanın üstüne yazılmaz.
  * Model rastgele Python/komut çalıştıramaz; yalnızca aşağıdaki araçlar vardır.
"""

from __future__ import annotations

import json
import math
import os
import re

from . import analysis


def _fn(name, desc, props=None, required=None):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props or {},
                       "required": required or []}}}


_NUM = {"type": "number"}
_INT = {"type": "integer"}

TOOL_SCHEMAS = [
    _fn("get_system_info", "Sistem özeti: birimler, afokal mi, açıklık, dalga boyları, "
        "fieldler, EFFL, WFNO, toplam uzunluk (TOTR), merit değeri."),
    _fn("set_afocal", "Afocal Image Space ayarını açar (true) veya kapatır (false). "
        "Açıkken MTF cyc/mrad, spot açısal birimde hesaplanır.",
        {"afocal": {"type": "boolean"}}, ["afocal"]),
    _fn("get_prescription", "Lens Data Editor: her yüzeyin yarıçap, kalınlık, malzeme, "
        "konik, yarı çap ve hangi parametrelerin değişken olduğu."),
    _fn("set_surface", "Bir yüzeyin değerlerini değiştirir. Yalnızca verilen alanlar değişir.",
        {"surface": _INT, "radius": _NUM, "thickness": _NUM,
         "material": {"type": "string", "description": "Cam adı, ör. N-BK7. Hava için boş string."},
         "conic": _NUM, "comment": {"type": "string"}}, ["surface"]),
    _fn("set_variable", "Optimizasyon için bir parametreyi değişken yapar veya sabitler.",
        {"surface": _INT, "param": {"type": "string", "enum": ["radius", "thickness", "conic"]},
         "variable": {"type": "boolean"}}, ["surface", "param"]),
    _fn("insert_surface", "Verilen indekse yeni (düz, kalınlığı 0) bir yüzey ekler.",
        {"index": _INT}, ["index"]),
    _fn("remove_surface", "Verilen indeksteki yüzeyi siler.", {"index": _INT}, ["index"]),
    _fn("get_merit_function", "Merit değeri ve en çok katkı yapan operandlar."),
    _fn("build_merit_function",
        "Mevcut merit fonksiyonunu SİLER ve Zemax Optimization Wizard ile yenisini kurar "
        "(RMS spot veya wavefront, cam/hava kalınlık sınırları), üstüne isteğe bağlı EFL "
        "hedefi ve maksimum toplam uzunluk kısıtı ekler. Afokal sistemlerde efl_target verme.",
        {"criterion": {"type": "string", "enum": ["spot", "wavefront"]},
         "reference": {"type": "string", "enum": ["centroid", "chief"]},
         "rings": {"type": "integer", "description": "Pupil halka sayısı, genelde 3"},
         "efl_target": _NUM, "efl_weight": _NUM,
         "max_total_length": {"type": "number", "description": "TOTR üst sınırı (lens birimi)"},
         "glass_min": _NUM, "glass_max": _NUM, "glass_edge": _NUM,
         "air_min": _NUM, "air_max": _NUM, "air_edge": _NUM}),
    _fn("add_operand", "Merit fonksiyonuna tek bir operand ekler (ör. REAY, DIMX, MNCG, "
        "AXCL). params: Zemax'taki Param1..Param8 sırasıyla.",
        {"type": {"type": "string"}, "target": _NUM, "weight": _NUM,
         "params": {"type": "array", "items": {"type": "number"}},
         "row": {"type": "integer", "description": "Eklenecek satır, varsayılan 1"}},
        ["type"]),
    _fn("optimize","Zemax yerel optimizasyonu çalıştırır (mevcut merit fonksiyonu ve "
        "değişkenlerle).",
        {"algorithm": {"type": "string", "enum": ["DLS", "OD"]},
         "cycles": {"type": "string", "enum": ["auto", "1", "5", "10", "50"]}}),
    _fn("analyze_mtf", "Zemax'ta polikromatik FFT MTF hesaplar, Python'da özetler: her field "
        "için Nyquist/4, /2 ve Nyquist'te T/S MTF, en kötü değerler ve hedef kontrolü. "
        "Grafik ve CSV çıktı klasörüne kaydedilir.",
        {"tag": {"type": "string", "description": "Dosya adı etiketi, ör. 'baslangic' veya 'iter3'"}}),
    _fn("get_spot_rms", "Her field için polikromatik RMS spot yarıçapı."),
    _fn("save_design", "Mevcut tasarımı çıktı klasörüne yeni bir .zmx olarak kaydeder.",
        {"name": {"type": "string", "description": "Dosya adı (uzantısız)"}}, ["name"]),
]

TOOL_NAMES = {s["function"]["name"] for s in TOOL_SCHEMAS}


def _clean(o):
    """JSON'a uygun hale getir (inf/nan -> string)."""
    if isinstance(o, float):
        return o if math.isfinite(o) else str(o)
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


class ToolRunner:
    def __init__(self, backend, out_dir: str, pixel_pitch_um: float,
                 mtf_targets: dict | None = None):
        self.b = backend
        self.out_dir = os.path.abspath(out_dir)
        os.makedirs(self.out_dir, exist_ok=True)
        self.nyq = analysis.nyquist_cyc_mm(pixel_pitch_um)
        self.targets = mtf_targets or {}
        self.baseline = None
        self.last = None
        self.saved: list[str] = []

    def run(self, name: str, args: dict) -> str:
        try:
            if name not in TOOL_NAMES:
                res = {"error": f"Bilinmeyen araç: {name}"}
            else:
                fn = getattr(self, f"t_{name}", None) or getattr(self.b, name)
                res = fn(**(args or {}))
        except Exception as e:  # hatayı modele geri ver, o düzeltsin
            res = {"error": f"{type(e).__name__}: {e}"}
        return json.dumps(_clean(res), ensure_ascii=False)

    # Python tarafında ek iş yapan araçlar
    def t_analyze_mtf(self, tag: str = "mtf"):
        tag = re.sub(r"[^\w\-]", "_", tag)[:40] or "mtf"
        data = self.b.get_mtf_data(max_freq_cyc_mm=self.nyq * 1.2)
        summ = analysis.summarize_mtf(data, self.nyq)
        analysis.save_csv(data, os.path.join(self.out_dir, f"MTF_{tag}.csv"))
        analysis.plot_mtf(data, os.path.join(self.out_dir, f"MTF_{tag}.png"),
                          self.nyq, title=f"MTF - {tag}")
        if self.targets:
            summ["targets"] = analysis.check_targets(summ, self.targets)
        if self.baseline is None:
            self.baseline = summ
        else:
            summ["vs_baseline"] = analysis.compare(self.baseline, summ)
        self.last = summ
        return summ

    def t_save_design(self, name: str):
        name = re.sub(r"[^\w\-]", "_", name)[:60] or "tasarim"
        path = os.path.join(self.out_dir, f"{name}.zmx")
        res = self.b.save_copy(path)
        self.saved.append(path)
        return res
