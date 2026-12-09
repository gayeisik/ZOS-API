# -*- coding: utf-8 -*-
"""
CA DOSYASI ATERMAL ANALİZİ (ZOS-API, Python, standalone)

NE YAPAR
  Atermal_Analiz.py'nin ürettiği clear aperture (CA) dosyasını, yani üretilecek
  merceği, sıcaklık aralığında analiz eder: çaplar her sıcaklıkta CA değerlerinde
  fixed kalır, kompanzatör her sıcaklıkta yeniden optimize edilir, MTF ve
  kompanzatör hareketi raporlanır. Tasarımı değiştirmez, yeni CA dosyası
  üretmez: yalnızca bakıp görmek içindir. CA dosyasına dokunulmaz.

ARAYÜZ
  Atermal_Analiz.py ile aynı form; TCE, kompanzatör ekleme ve clear aperture
  bölümleri yok (CA dosyasındakiler kullanılır). Ayarlar ayrı bir dosyada
  (.zos_atermal_ca_ayarlar.json) saklanır. Atermal_Analiz.py ve zos_common.py
  bu dosyayla aynı klasörde olmalı.

NASIL ÇALIŞIR
   1. CA dosyası açılır ve hemen çıktı klasörüne "<ad>_CA_ANALIZ" olarak
      kaydedilir; her şey bu kopyada yapılır.
   2. Seçilen config tutulur, MCE temizlenir (CA dosyası zaten tek configtir).
   3. Çap ve aperture kontrolü: hangi yüzeylerin çapı fixed (CA), hangilerinde
      yüzey aperture'ı tanımlı, rapora yazılır. OpticStudio'da yarı çap tek
      başına ışın kesmez; ışını yalnızca yüzey aperture'ları (ör. Floating
      Aperture) keser. Aperture yoksa sonuçlar atermal raporuyla aynı çıkmalıdır.
   4. Tüm variable'lar kaldırılır, odak gibi solve'lar fixed yapılır.
   5. Kompanzatör: CA dosyasındaki yüzey (formdan seçilir).
   6. OpticStudio Make Thermal (sort by surface kapalı). SDIA, CHZN, MCSD
      operandları silinir: çaplar her sıcaklıkta CA değerinde kalır. Bu,
      her config'te kontrol edilir.
   7. Merit function (Optimization Wizard, tüm configler ve fieldler) ve DLS:
      yalnızca kompanzatör (config 1 dışında) optimize edilir.
   8. MTF her sıcaklıkta, MTF düşüşü (mutlak / oransal), isteğe bağlı EFL /
      toplam boy / son boşluk tablosu.
   9. PDF rapor + CSV tablolar.

ÇIKTILAR (CA dosyasının klasöründe ATERMAL_CA_ANALIZ/<ad>_<tarih>/)
  <ad>_CA_ANALIZ.zmx       : CA dosyasının termal configli, kompanzatörü
                             optimize edilmiş kopyası (incelemek için)
  <ad>_CA_Analiz_Rapor.pdf : A4 rapor
  *.csv                    : kompanzatör hareketi, MTF tabloları
"""

import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import Atermal_Analiz as A  # noqa: E402

OUTPUT_FOLDER = "ATERMAL_CA_ANALIZ"
SETTINGS_FILE = os.path.join(os.path.expanduser("~"), ".zos_atermal_ca_ayarlar.json")


class CAAnalysisJob(A.AthermalJob):
    """Athermal analysis of a finished clear aperture file (diameters stay fixed)."""

    def run(self):
        cfg = self.cfg
        total = 10
        self.step(1, total, "CA dosyası açılıyor, kopyası oluşturuluyor")
        self.prepare_files()

        self.step(2, total, "Config seçimi")
        self.keep_config()

        self.step(3, total, "Çap, aperture ve TCE kontrolü")
        self.survey_diameters()
        self.apply_tce()

        self.step(4, total, "Variable ve solve temizliği")
        self.clean_variables_and_solves()

        self.step(5, total, "Kompanzatör")
        self.setup_compensator()

        self.step(6, total, "Termal configler (Make Thermal)")
        self.make_thermal()
        self.check_diameters_kept()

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
            self.log("Ek tablolar (EFL, toplam boy, son boşluk) hesaplanıyor.")
            self.compute_paraxial()

        self.step(10, total, "Rapor")
        A.write_csv_files(self.res)
        A.write_report(self.res, self.res["report_path"])
        self.log("Rapor: %s" % self.res["report_path"])
        self.log("BİTTİ.")
        return self.res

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
            "mode": "ca",
            "src": src,
            "out_dir": out_dir,
            "ath_path": os.path.join(out_dir, base + "_CA_ANALIZ" + ext),
            "ca_path": None,
            "ca_rows": None,
            "report_path": os.path.join(out_dir, base + "_CA_Analiz_Rapor.pdf"),
            "base": base,
            "date": datetime.datetime.now().strftime("%d.%m.%Y %H:%M"),
            "report_title": "CA Dosyası Atermal Analizi - Özet",
            "report_kind": "CA dosyası atermal analizi",
            "ath_label": "Analiz dosyası (termal configli kopya)",
            "src_label": "CA dosyası",
            "extra_summary": [],
        })
        if not self.sys.LoadFile(src, False):
            raise RuntimeError("OpticStudio dosyayı açamadı: %s" % src)
        self.save(self.res["ath_path"])
        self.log("CA dosyası: %s (değiştirilmeyecek)" % src)
        self.log("Analiz kopyası: %s" % self.res["ath_path"])
        try:
            self.res["afocal"] = bool(self.sys.SystemData.Aperture.AFocalImageSpace)
        except Exception:
            self.res["afocal"] = False

    def survey_diameters(self):
        """Which semi-diameters are fixed (the clear apertures) and which surfaces have an aperture."""
        lde = self.sys.LDE
        fixed, free, apertures = [], [], []
        self.ca_values = {}
        for i in range(1, lde.NumberOfSurfaces - 1):
            s = lde.GetSurfaceAt(i)
            if A.cell_solve_name(s.SemiDiameterCell) == "Fixed":
                fixed.append(i)
                self.ca_values[i] = float(s.SemiDiameter)
            else:
                free.append(i)
            try:
                ap = A.enum_str(s.ApertureData.CurrentType)
            except Exception:
                ap = "?"
            if ap not in ("None_", "None", "?", ""):
                apertures.append("S%d (%s)" % (i, ap))
        summary = self.res["extra_summary"]
        summary.append("Çaplar: %d yüzeyde fixed (CA değerleri, her sıcaklıkta aynı kalır)%s" % (
            len(fixed), (", fixed olmayan: " + ", ".join("S%d" % i for i in free)) if free else ""))
        if apertures:
            summary.append("Yüzey aperture'ı tanımlı yüzeyler (ışını keser): %s" % ", ".join(apertures))
        else:
            summary.append("Hiçbir yüzeyde aperture tanımlı değil: OpticStudio'da yarı çap tek başına ışın kesmez, "
                           "bu yüzden sonuçlar atermal raporuyla aynı çıkmalıdır.")
        for line in summary:
            self.log(line)
        if free:
            self.warn("CA dosyasında çapı fixed olmayan yüzeyler var (%s): bunların çapı her sıcaklıkta "
                      "OpticStudio tarafından yeniden hesaplanır." % ", ".join("S%d" % i for i in free))

    def check_diameters_kept(self):
        """After Make Thermal (diameter operands removed) every configuration must have the CA diameters."""
        mce = self.sys.MCE
        lde = self.sys.LDE
        changed = []
        for c in range(1, int(mce.NumberOfConfigurations) + 1):
            mce.SetCurrentConfiguration(c)
            self.sys.UpdateStatus()
            for i, v in self.ca_values.items():
                got = float(lde.GetSurfaceAt(i).SemiDiameter)
                if abs(got - v) > 1e-6:
                    changed.append("S%d config %d: %.4f → %.4f" % (i, c, v, got))
        mce.SetCurrentConfiguration(1)
        self.sys.UpdateStatus()
        if changed:
            self.warn("Make Thermal'den sonra CA çapları değişmiş: %s" % "; ".join(changed[:10]))
        else:
            self.log("Kontrol: CA çapları tüm %d config'te aynı (fixed)." % mce.NumberOfConfigurations)


def main():
    if A.tk is None:
        print("tkinter bulunamadı: Python'u tkinter ile kurun.")
        sys.exit(1)
    A.App(mode="ca", window_title="ZOS-API CA Dosyası Atermal Analizi",
          header={"title": "CA DOSYASI ATERMAL ANALİZİ",
                  "sub": "CA çaplarıyla  •  Make Thermal  •  kompanzatör  •  MTF  •  PDF rapor  (yalnızca analiz)"},
          settings_file=SETTINGS_FILE, job_class=CAAnalysisJob).mainloop()


if __name__ == "__main__":
    main()
