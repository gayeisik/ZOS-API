"""Zemax olmadan test için sahte arka uç.

Yalnızca ajanın, dil modeli bağlantısının ve araç çağrılarının çalıştığını
denemek içindir. EFL paraksiyel ışın izlemeyle gerçekten hesaplanır, ama MTF
ve merit değerleri basit bir yaklaşımdır: optik sonuç olarak kullanmayın.
"""

from __future__ import annotations

import copy
import math

import numpy as np

from types import SimpleNamespace as _NS

from . import analysis, genel

GLASS_N = {"": 1.0, "AIR": 1.0, "N-BK7": 1.5168, "N-SK16": 1.6204, "SK16": 1.6204,
           "F2": 1.6200, "N-F2": 1.6200, "N-SF5": 1.6727, "N-LAK9": 1.6910,
           "N-SF11": 1.7847, "N-BAF10": 1.6700}

PARAMS = ("radius", "thickness", "conic")


def _surf(r, t, m="", comment=""):
    return {"radius": r, "thickness": t, "material": m, "conic": 0.0,
            "comment": comment, "variables": []}


class MockBackend:
    def __init__(self, target_efl: float = 50.0, **_):
        self.target_efl = target_efl
        self.current_file = "MOCK_Cooke_Triplet.zmx"
        self.surfaces = [
            _surf(math.inf, math.inf, comment="OBJ"),
            _surf(22.014, 3.259, "N-SK16"),
            _surf(-435.76, 6.008),
            _surf(-22.213, 1.0, "F2", "STO"),
            _surf(20.292, 4.75),
            _surf(79.684, 2.952, "N-SK16"),
            _surf(-18.395, 42.2),
            _surf(math.inf, 0.0, comment="IMA"),
        ]
        self.epd = 10.0
        # Genel ayar araçlarını denemek için SystemData benzeri küçük bir ağaç
        self.system = _NS(SystemData=_NS(Aperture=_NS(AFocalImageSpace=False,
                                                       ApertureValue=10.0)))
        self.wavelengths = [0.486, 0.587, 0.656]
        self.fields_y = [0.0, 14.0, 20.0]

    def close(self):
        pass

    # ----------------------------------------------------------- yardımcılar
    def _check(self, i):
        if not 0 <= i < len(self.surfaces):
            raise ValueError(f"Yüzey {i} yok (0..{len(self.surfaces) - 1}).")

    def _efl(self) -> float:
        y, u, n = 1.0, 0.0, 1.0
        for s in self.surfaces[1:-1]:
            n2 = GLASS_N.get(s["material"].upper(), 1.6)
            c = 0.0 if math.isinf(s["radius"]) or s["radius"] == 0 else 1.0 / s["radius"]
            u = (n * u - y * (n2 - n) * c) / n2
            n = n2
            y += s["thickness"] * u
        return -1.0 / u if u else math.inf

    def _merit(self) -> float:
        err = (self._efl() - self.target_efl) / self.target_efl
        return err * err + 0.01

    # ----------------------------------------------------------------- araçlar
    def open_file(self, path):
        self.current_file = path
        return {"opened": path, "note": "mock: dosya gerçekte okunmadı"}

    def save_as(self, path):
        self.current_file = path
        return {"saved": path, "note": "mock: dosya yazılmadı"}

    def save_copy(self, path):
        return {"saved": path, "note": "mock: dosya yazılmadı"}

    def get_system_info(self):
        efl = self._efl()
        return {"file": self.current_file, "units": "Millimeters", "afocal": self.system.SystemData.Aperture.AFocalImageSpace,
                "aperture_type": "EntrancePuptilDiameter", "aperture_value": self.epd,
                "wavelengths_um": self.wavelengths, "field_type": "Angle",
                "fields": [{"x": 0.0, "y": y} for y in self.fields_y],
                "num_surfaces": len(self.surfaces), "EFFL": round(efl, 4),
                "WFNO": round(efl / self.epd, 3),
                "TOTR": round(sum(s["thickness"] for s in self.surfaces[1:-1]), 3),
                "merit": round(self._merit(), 6)}

    def get_prescription(self):
        out = []
        for i, s in enumerate(self.surfaces):
            d = {"surface": i, "type": "Standard", **copy.deepcopy(s)}
            for k in ("radius", "thickness"):
                if math.isinf(d[k]):
                    d[k] = "Infinity"
            out.append(d)
        return {"surfaces": out}

    def set_afocal(self, afocal=True):
        ap = self.system.SystemData.Aperture
        once, ap.AFocalImageSpace = ap.AFocalImageSpace, bool(afocal)
        return {"afocal_once": once, "afocal_simdi": ap.AFocalImageSpace}

    def get_setting(self, path=""):
        return genel.ayar_oku(self.system.SystemData, path)

    def set_setting(self, path, value):
        return genel.ayar_yaz(self.system.SystemData, path, value)

    def run_code(self, code):
        return genel.kod_calistir(self.system, None, code)

    def set_surface(self, surface, radius=None, thickness=None, material=None,
                    conic=None, comment=None):
        self._check(surface)
        s = self.surfaces[surface]
        for k, v in (("radius", radius), ("thickness", thickness), ("conic", conic)):
            if v is not None:
                s[k] = float(v)
        if material is not None:
            s["material"] = str(material)
        if comment is not None:
            s["comment"] = str(comment)
        return {"surface": surface, **{k: s[k] for k in ("radius", "thickness", "material", "conic")}}

    def set_variable(self, surface, param, variable=True):
        self._check(surface)
        if param not in PARAMS:
            raise ValueError(f"param {PARAMS} içinden biri olmalı.")
        v = self.surfaces[surface]["variables"]
        if variable and param not in v:
            v.append(param)
        if not variable and param in v:
            v.remove(param)
        return {"surface": surface, "param": param, "variable": variable}

    def insert_surface(self, index):
        self.surfaces.insert(index, _surf(math.inf, 0.0))
        return {"inserted_at": index, "num_surfaces": len(self.surfaces)}

    def remove_surface(self, index):
        self._check(index)
        if index in (0, len(self.surfaces) - 1):
            raise ValueError("Obje ve görüntü yüzeyi silinemez.")
        self.surfaces.pop(index)
        return {"removed": index, "num_surfaces": len(self.surfaces)}

    def get_merit_function(self, max_rows=60):
        return {"merit": self._merit(), "num_operands": 1,
                "top_operands": [{"row": 1, "type": "EFFL", "target": self.target_efl,
                                  "weight": 1.0, "value": self._efl(),
                                  "contribution_%": 100.0}]}

    def build_merit_function(self, criterion="spot", efl_target=None, max_total_length=None,
                             **kw):
        if efl_target is not None:
            self.target_efl = float(efl_target)
        self.extra_ops = []
        return {"criterion": criterion, "constraints":
                [f"EFFL = {efl_target}"] if efl_target is not None else [],
                "merit": self._merit(), "note": "mock"}

    def add_operand(self, type, target=0.0, weight=1.0, params=None, row=1):
        getattr(self, "extra_ops", []).append(type)
        return {"row": row, "type": type.upper(), "target": target, "weight": weight,
                "note": "mock: merit'e etkisi yok"}

    def optimize(self, algorithm="DLS", cycles="auto"):
        before = self._merit()
        rad_vars = [s for s in self.surfaces if "radius" in s["variables"]]
        if rad_vars:
            s = rad_vars[-1]
            # Basit sekant: son değişken yarıçapı hedef EFL'e çek
            r0, r1 = s["radius"], s["radius"] * 1.02
            for _ in range(30):
                s["radius"] = r0
                f0 = self._efl() - self.target_efl
                s["radius"] = r1
                f1 = self._efl() - self.target_efl
                if abs(f1) < 1e-6 or f1 == f0:
                    break
                r0, r1 = r1, r1 - f1 * (r1 - r0) / (f1 - f0)
            s["radius"] = r1
        return {"merit_before": before, "merit_after": self._merit(),
                "note": "" if rad_vars else "Değişken yarıçap yok; hiçbir şey değişmedi."}

    def get_mtf_data(self, max_freq_cyc_mm, sample=64):
        fno = abs(self._efl()) / self.epd
        cutoff = 1.0 / (0.000587 * fno)
        f = np.linspace(0, max_freq_cyc_mm, 101)
        x = np.clip(f / cutoff, 0, 1)
        dl = 2 / np.pi * (np.arccos(x) - x * np.sqrt(1 - x * x))
        a = 3.0 + 60.0 * self._merit()
        series = []
        for i, y in enumerate(self.fields_y, 1):
            k = 1 + y / 20.0
            series.append({"label": f"Field {i}: {y:.1f} (deg)", "freq": f,
                           "T": dl * np.exp(-a * k * x), "S": dl * np.exp(-a * 0.8 * k * x)})
        series.append({"label": "Diff. Limit", "freq": f, "T": dl, "S": dl})
        return analysis.split_series(series)

    def get_spot_rms(self):
        m = self._merit()
        return {"spots": [{"field": i, "x": 0.0, "y": y,
                           "rms_spot_um": round(3 + 200 * m * (1 + y / 20), 3)}
                          for i, y in enumerate(self.fields_y, 1)],
                "note": "mock değer"}
