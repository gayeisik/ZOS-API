"""OpticStudio'ya ZOS-API (pythonnet) ile bağlanan arka uç.

Yalnızca Windows'ta, OpticStudio kurulu ve API lisansı geçerliyken çalışır.
Bağlantı, MATLAB scriptlerindeki baglan() ile aynı yolu izler:
registry -> ZOSAPI_NetHelper -> ZOSAPI.dll / ZOSAPI_Interfaces.dll.

İki mod:
  standalone : Arka planda görünmez bir OpticStudio açar (MATLAB scriptleri gibi).
  extension  : Açık OpticStudio penceresine bağlanır; değişiklikleri canlı görürsünüz.
               OpticStudio'da Programming > Interactive Extension'a basmanız gerekir.
"""

from __future__ import annotations

import os

import numpy as np

from . import analysis, genel

PARAMS = ("radius", "thickness", "conic")


class ZemaxBackend:
    def __init__(self, mode: str = "standalone", zemax_dir: str | None = None,
                 cores: int = 8):
        self.mode = mode
        self.cores = cores
        self._connect(zemax_dir)

    # ------------------------------------------------------------------ bağlantı
    def _connect(self, zemax_dir):
        import clr  # pythonnet
        import winreg

        key = winreg.OpenKey(winreg.ConnectRegistry(None, winreg.HKEY_CURRENT_USER),
                             r"Software\Zemax", 0, winreg.KEY_READ)
        zemax_root = winreg.QueryValueEx(key, "ZemaxRoot")[0]
        winreg.CloseKey(key)

        clr.AddReference(os.path.join(zemax_root, r"ZOS-API\Libraries\ZOSAPI_NetHelper.dll"))
        import ZOSAPI_NetHelper

        ok = (ZOSAPI_NetHelper.ZOSAPI_Initializer.Initialize(zemax_dir) if zemax_dir
              else ZOSAPI_NetHelper.ZOSAPI_Initializer.Initialize())
        if not ok:
            raise RuntimeError("OpticStudio kurulumu bulunamadı.")
        zdir = ZOSAPI_NetHelper.ZOSAPI_Initializer.GetZemaxDirectory()
        clr.AddReference(os.path.join(zdir, "ZOSAPI.dll"))
        clr.AddReference(os.path.join(zdir, "ZOSAPI_Interfaces.dll"))
        import ZOSAPI

        self.ZOSAPI = ZOSAPI
        conn = ZOSAPI.ZOSAPI_Connection()
        conn.ConnectionTimeoutSeconds = 20
        if self.mode == "extension":
            app = conn.ConnectAsExtension(0)
        else:
            app = conn.CreateNewApplication()
        if app is None:
            raise RuntimeError("OpticStudio'ya bağlanılamadı. Extension modunda "
                               "Programming > Interactive Extension açık mı?")
        if not app.IsValidLicenseForAPI:
            raise RuntimeError("ZOS-API lisans kontrolü başarısız.")
        self.app = app
        self.system = app.PrimarySystem
        self.current_file = str(self.system.SystemFile or "")

    def close(self):
        if self.mode == "standalone" and getattr(self, "app", None) is not None:
            self.app.CloseApplication()
            self.app = None

    # ------------------------------------------------------------- yardımcılar
    def _surf(self, i: int):
        n = self.system.LDE.NumberOfSurfaces
        if not 0 <= i < n:
            raise ValueError(f"Yüzey {i} yok (0..{n - 1}).")
        return self.system.LDE.GetSurfaceAt(i)

    def _cell(self, surf, param):
        if param not in PARAMS:
            raise ValueError(f"param {PARAMS} içinden biri olmalı.")
        return {"radius": surf.RadiusCell, "thickness": surf.ThicknessCell,
                "conic": surf.ConicCell}[param]

    def _is_var(self, cell) -> bool:
        try:
            return cell.GetSolveData().Type == self.ZOSAPI.Editors.SolveType.Variable
        except Exception:
            return False

    def _operand(self, name, *args):
        t = getattr(self.ZOSAPI.Editors.MFE.MeritOperandType, name)
        full = list(args) + [0] * (8 - len(args))
        return float(self.system.MFE.GetOperandValue(t, *full))

    def _is_afocal(self) -> bool:
        return bool(self.system.SystemData.Aperture.AFocalImageSpace)

    # ------------------------------------------------------------------- araçlar
    def set_afocal(self, afocal: bool = True) -> dict:
        """System Explorer > Aperture > Afocal Image Space kutusunu açar/kapatır."""
        ap = self.system.SystemData.Aperture
        once = bool(ap.AFocalImageSpace)
        ap.AFocalImageSpace = bool(afocal)
        return {"afocal_once": once, "afocal_simdi": self._is_afocal()}

    def get_setting(self, path: str = "") -> dict:
        return genel.ayar_oku(self.system.SystemData, path)

    def set_setting(self, path: str, value) -> dict:
        return genel.ayar_yaz(self.system.SystemData, path, value)

    def run_code(self, code: str) -> dict:
        return genel.kod_calistir(self.system, self.ZOSAPI, code)

    def open_file(self, path: str) -> dict:
        if not self.system.LoadFile(path, False):
            raise RuntimeError(f"Dosya açılamadı: {path}")
        self.current_file = path
        return {"opened": path}

    def save_as(self, path: str) -> dict:
        self.system.SaveAs(path)
        self.current_file = path
        return {"saved": path}

    def save_copy(self, path: str) -> dict:
        """Açık tasarımın bir kopyasını kaydeder; açık dosya ve adı değişmez.
        (SaveAs açık dosyanın adını da değiştirirdi; kullanıcı sonra Ctrl+S yapınca
        kopyaya kaydederdi. Bu yüzden ajan ve Continue bağlantısı bunu kullanır.)"""
        kopya = self.system.CopySystem()
        try:
            kopya.SaveAs(path)
        finally:
            kopya.Close(False)
        return {"saved": path, "note": "Açık dosya değişmedi; kopyası kaydedildi."}

    def get_system_info(self) -> dict:
        sd = self.system.SystemData
        wls = sd.Wavelengths
        flds = sd.Fields
        return {
            "file": self.current_file,
            "units": str(sd.Units.LensUnits),
            "afocal": self._is_afocal(),
            "aperture_type": str(sd.Aperture.ApertureType),
            "aperture_value": float(sd.Aperture.ApertureValue),
            "wavelengths_um": [round(float(wls.GetWavelength(i).Wavelength), 5)
                               for i in range(1, wls.NumberOfWavelengths + 1)],
            "field_type": str(flds.GetFieldType()),
            "fields": [{"x": float(flds.GetField(i).X), "y": float(flds.GetField(i).Y)}
                       for i in range(1, flds.NumberOfFields + 1)],
            "num_surfaces": int(self.system.LDE.NumberOfSurfaces),
            "EFFL": self._operand("EFFL"),
            "WFNO": self._operand("WFNO"),
            "TOTR": self._operand("TOTR"),
            "merit": float(self.system.MFE.CalculateMeritFunction()),
        }

    def get_prescription(self) -> dict:
        out = []
        for i in range(self.system.LDE.NumberOfSurfaces):
            s = self._surf(i)
            out.append({
                "surface": i,
                "type": str(s.TypeName),
                "comment": str(s.Comment or ""),
                "radius": float(s.Radius),
                "thickness": float(s.Thickness),
                "material": str(s.Material or ""),
                "conic": float(s.Conic),
                "semi_diameter": float(s.SemiDiameter),
                "variables": [p for p in PARAMS if self._is_var(self._cell(s, p))],
            })
        return {"surfaces": out}

    def set_surface(self, surface: int, radius=None, thickness=None, material=None,
                    conic=None, comment=None) -> dict:
        s = self._surf(surface)
        if radius is not None:
            s.Radius = float(radius)
        if thickness is not None:
            s.Thickness = float(thickness)
        if material is not None:
            s.Material = str(material)
        if conic is not None:
            s.Conic = float(conic)
        if comment is not None:
            s.Comment = str(comment)
        return {"surface": surface, "radius": float(s.Radius),
                "thickness": float(s.Thickness), "material": str(s.Material or ""),
                "conic": float(s.Conic)}

    def set_variable(self, surface: int, param: str, variable: bool = True) -> dict:
        cell = self._cell(self._surf(surface), param)
        if variable:
            cell.MakeSolveVariable()
        else:
            cell.MakeSolveFixed()
        return {"surface": surface, "param": param, "variable": variable}

    def insert_surface(self, index: int) -> dict:
        self.system.LDE.InsertNewSurfaceAt(index)
        return {"inserted_at": index, "num_surfaces": int(self.system.LDE.NumberOfSurfaces)}

    def remove_surface(self, index: int) -> dict:
        self.system.LDE.RemoveSurfaceAt(index)
        return {"removed": index, "num_surfaces": int(self.system.LDE.NumberOfSurfaces)}

    def get_merit_function(self, max_rows: int = 60) -> dict:
        mfe = self.system.MFE
        merit = float(mfe.CalculateMeritFunction())
        rows = []
        for i in range(1, mfe.NumberOfOperands + 1):
            op = mfe.GetOperandAt(i)
            t = str(op.Type)
            if t in ("BLNK",):
                continue
            rows.append({"row": i, "type": t, "target": float(op.Target),
                         "weight": float(op.Weight), "value": float(op.Value),
                         "contribution_%": round(float(op.Contribution), 3)})
        rows.sort(key=lambda r: -r["contribution_%"])
        return {"merit": merit, "num_operands": int(mfe.NumberOfOperands),
                "top_operands": rows[:max_rows]}

    # ------------------------------------------------------- merit fonksiyonu
    def _insert_operand(self, row, op_type, target=0.0, weight=1.0, params=None):
        Z = self.ZOSAPI.Editors.MFE
        op = self.system.MFE.InsertNewOperandAt(row)
        op.ChangeType(getattr(Z.MeritOperandType, op_type.upper()))
        for k, v in enumerate(params or [], 1):
            if v is None:
                continue
            cell = op.GetOperandCell(getattr(Z.MeritColumn, f"Param{k}"))
            if cell.DataType == self.ZOSAPI.Editors.CellDataType.Integer:
                cell.IntegerValue = int(round(v))
            else:
                cell.DoubleValue = float(v)
        op.Target = float(target)
        op.Weight = float(weight)
        return op

    def build_merit_function(self, criterion="spot", reference="centroid", rings=3,
                             efl_target=None, efl_weight=1.0, max_total_length=None,
                             glass_min=1.0, glass_max=20.0, glass_edge=1.0,
                             air_min=0.1, air_max=1000.0, air_edge=0.1) -> dict:
        """Mevcut merit fonksiyonunu silip Zemax Optimization Wizard ile yenisini kurar,
        üstüne EFL ve toplam uzunluk kısıtlarını ekler."""
        mfe = self.system.MFE
        mfe.DeleteAllRows()
        w = mfe.SEQOptimizationWizard
        w.Type = 0  # RMS
        w.Data = {"wavefront": 0, "spot": 1}[criterion]
        w.Reference = {"centroid": 0, "chief": 1}[reference]
        w.Ring = max(0, min(int(rings), 20) - 1)
        w.Arm = 0   # 6 kol
        w.IsGlassUsed = True
        w.GlassMin, w.GlassMax, w.GlassEdgeThickness = glass_min, glass_max, glass_edge
        w.IsAirUsed = True
        w.AirMin, w.AirMax, w.AirEdgeThickness = air_min, air_max, air_edge
        w.CommonSettings.OK()

        added = []
        row = 1
        if efl_target is not None:
            self._insert_operand(row, "EFFL", efl_target, efl_weight)
            added.append(f"EFFL = {efl_target} (ağırlık {efl_weight})")
            row += 1
        if max_total_length is not None:
            self._insert_operand(row, "TOTR", 0, 0)
            self._insert_operand(row + 1, "OPLT", max_total_length, 1.0, [row])
            added.append(f"TOTR < {max_total_length}")
            row += 2
        return {"criterion": criterion, "reference": reference, "rings": rings,
                "glass_limits": [glass_min, glass_max, glass_edge],
                "air_limits": [air_min, air_max, air_edge],
                "constraints": added,
                "num_operands": int(mfe.NumberOfOperands),
                "merit": float(mfe.CalculateMeritFunction())}

    def add_operand(self, type: str, target: float = 0.0, weight: float = 1.0,
                    params: list | None = None, row: int = 1) -> dict:
        self._insert_operand(row, type, target, weight, params)
        op = self.system.MFE.GetOperandAt(row)
        self.system.MFE.CalculateMeritFunction()
        return {"row": row, "type": str(op.Type), "target": float(op.Target),
                "weight": float(op.Weight), "value": float(op.Value)}

    def optimize(self, algorithm: str = "DLS", cycles: str = "auto") -> dict:
        Z = self.ZOSAPI.Tools.Optimization
        before = float(self.system.MFE.CalculateMeritFunction())
        opt = self.system.Tools.OpenLocalOptimization()
        try:
            opt.Algorithm = (Z.OptimizationAlgorithm.OrthogonalDescent
                             if algorithm.upper() == "OD"
                             else Z.OptimizationAlgorithm.DampedLeastSquares)
            opt.Cycles = {
                "auto": Z.OptimizationCycles.Automatic,
                "1": Z.OptimizationCycles.Fixed_1_Cycle,
                "5": Z.OptimizationCycles.Fixed_5_Cycles,
                "10": Z.OptimizationCycles.Fixed_10_Cycles,
                "50": Z.OptimizationCycles.Fixed_50_Cycles,
            }.get(str(cycles), Z.OptimizationCycles.Automatic)
            opt.NumberOfCores = self.cores
            opt.RunAndWaitForCompletion()
        finally:
            opt.Close()
        after = float(self.system.MFE.CalculateMeritFunction())
        return {"merit_before": before, "merit_after": after}

    def get_mtf_data(self, max_freq_cyc_mm: float, sample: int = 64) -> dict:
        """Polikromatik FFT MTF. Frekans ekseni her zaman cyc/mm döner.

        Afokal sistemde Zemax cyc/mrad verir; MATLAB scriptlerindeki gibi
        ν[cyc/mm] = ν[cyc/mrad] × 1000 / |EFL| ile çevrilir.
        """
        afocal = self._is_afocal()
        scale = 1000.0 / abs(self._operand("EFFL")) if afocal else 1.0
        a = self.system.Analyses.New_FftMtf()
        try:
            st = a.GetSettings()
            st.MaximumFrequency = max_freq_cyc_mm / scale
            st.SampleSize = getattr(self.ZOSAPI.Analysis.SampleSizes,
                                    f"S_{sample}x{sample}")
            st.Wavelength.UseAllWavelengths()
            st.Field.UseAllFields()
            try:
                st.ShowDiffractionLimit = True
            except Exception:
                pass
            a.ApplyAndWaitForCompletion()
            r = a.GetResults()
            series = []
            for k in range(r.NumberOfDataSeries):
                ds = r.GetDataSeries(k)
                x = np.array(list(ds.XData.Data), dtype=float) * scale
                yd = ds.YData.Data
                n0, n1 = yd.GetLength(0), yd.GetLength(1)
                y = np.array([[yd.GetValue(i, j) for j in range(n1)] for i in range(n0)])
                series.append({"label": str(ds.Description), "freq": x,
                               "T": y[:, 0], "S": y[:, 1] if n1 > 1 else y[:, 0]})
        finally:
            a.Close()
        return analysis.split_series(series)

    def get_spot_rms(self) -> dict:
        """Her field için polikromatik RMS spot yarıçapı (RSCE, µm)."""
        flds = self.system.SystemData.Fields
        pts = [(float(flds.GetField(i).X), float(flds.GetField(i).Y))
               for i in range(1, flds.NumberOfFields + 1)]
        rmax = max((x * x + y * y) ** 0.5 for x, y in pts) or 1.0
        out = []
        for i, (x, y) in enumerate(pts, 1):
            v = self._operand("RSCE", 3, 0, x / rmax, y / rmax)
            out.append({"field": i, "x": x, "y": y, "rms_spot_um": round(v * 1000, 3)})
        return {"spots": out, "note": "Afokal sistemlerde RSCE açısal birimdedir."
                if self._is_afocal() else ""}
