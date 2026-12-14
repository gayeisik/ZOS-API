"""Zemax OpticStudio'yu Continue / OpenCode gibi programlara açan MCP sunucusu.

Varsayılan mod "extension": OpticStudio'da AÇIK olan tasarıma bağlanır, yapılan
değişiklikleri Zemax penceresinde canlı görürsünüz. OpticStudio'da önce
Programming > Interactive Extension'a basılmış olmalı.

Continue config.yaml örneği (README_ZEMAX_CONTINUE.md'ye bakın):

  mcpServers:
    - name: Zemax
      command: C:\\...\\python.exe
      connectionTimeout: 120000
      args: ["C:\\...\\ZOS-API\\zemax_agent\\mcp_server.py"]

Güvenlik:
  * Tasarımı değiştiren ilk işlemden önce açık tasarımın yedeği otomatik alınır.
  * Kayıtlar yalnızca çıktı klasörüne, KOPYA olarak yapılır; açık dosyanın üstüne
    yazılmaz, açık dosyanın adı da değişmez.
  * Tüm Zemax çağrıları tek bir iş parçacığında, sırayla çalışır.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zemax_agent.tools import TOOL_NAMES, ToolRunner, _clean  # noqa: E402

try:                                        # mcp 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:                         # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TALIMAT = """Zemax OpticStudio'ya bağlısın; araçlar OpticStudio'da açık olan tasarım
üzerinde çalışır ve kullanıcı değişiklikleri Zemax penceresinde canlı görür.
Kurallar:
- Sayıları ASLA tahmin etme; EFL, MTF, merit gibi her değeri araçlarla Zemax'tan al.
- Önce zemax_ozet / zemax_yuzeyler ile durumu incele.
- Tasarımı değiştirmeden önce kullanıcıya ne yapacağını kısaca söyle.
- Fiziksel olarak anlamsız değer verme (negatif kalınlık, olmayan cam adı vb.).
- MTF'i zemax_mtf_analizi ile ölç; önce/sonra karşılaştır.
- Kalıcı kayıt için zemax_kopya_kaydet kullan (açık dosyanın üstüne yazmaz).
- İstenen iş için özel bir araç yoksa "yapamıyorum" deme ve terminalde kod çalıştırma:
  System Explorer ayarları için zemax_ayar_oku / zemax_ayar_yaz, geri kalan her şey
  (Multi-Configuration, Tolerance, Field/Wavelength ekleme, özel analizler, editör
  hücreleri) için zemax_kod_calistir kullan."""

DEGISTIRENLER = {"set_setting", "run_code", "set_afocal", "set_surface", "set_variable", "insert_surface", "remove_surface",
                 "build_merit_function", "add_operand", "optimize", "open_file"}


class ZemaxBaglanti:
    """Zemax bağlantısını ilk kullanımda kurar; tüm çağrıları tek iş parçacığında yapar."""

    def __init__(self, mode, out_dir, pixel_pitch_um, mtf_targets, mock=False):
        self.mode, self.mock = mode, mock
        self.out_dir, self.pixel, self.targets = out_dir, pixel_pitch_um, mtf_targets
        self._ex = cf.ThreadPoolExecutor(max_workers=1, thread_name_prefix="zemax")
        self.runner = None
        self.yedek_alindi = False

    def _baglan(self):
        if self.runner is not None:
            return
        if self.mock:
            from zemax_agent.mock_backend import MockBackend
            backend = MockBackend()
        else:
            from zemax_agent.zemax_backend import ZemaxBackend
            backend = ZemaxBackend(mode=self.mode)
        self.runner = ToolRunner(backend, self.out_dir, self.pixel, self.targets)

    def _yedek(self, neden: str) -> str:
        ad = f"yedek_{dt.datetime.now():%Y%m%d_%H%M%S}"
        path = os.path.join(self.runner.out_dir, f"{ad}.zmx")
        self.runner.b.save_copy(path)
        self.yedek_alindi = True
        return path

    def _calistir(self, name: str, args: dict) -> str:
        try:
            self._baglan()
        except Exception as e:
            return json.dumps({"error": f"Zemax'a bağlanılamadı: {type(e).__name__}: {e}",
                               "ipucu": "OpticStudio açık mı ve Programming > Interactive "
                                        "Extension'a basıldı mı?"}, ensure_ascii=False)
        ek = {}
        if name in DEGISTIRENLER and not self.yedek_alindi and name != "open_file":
            try:
                ek["otomatik_yedek"] = self._yedek(name)
            except Exception as e:
                ek["yedek_hatasi"] = f"{type(e).__name__}: {e}"
        if name in TOOL_NAMES:
            out = self.runner.run(name, args)
        else:   # ToolRunner'da şeması olmayan ek işlemler
            try:
                if name == "yedek_al":
                    res = {"yedek": self._yedek("kullanıcı")}
                elif name in ("get_setting", "set_setting", "run_code"):
                    res = getattr(self.runner.b, name)(**args)
                elif name == "open_file":
                    res = self.runner.b.open_file(**args)
                    self.yedek_alindi = False
                else:
                    res = {"error": f"Bilinmeyen işlem: {name}"}
            except Exception as e:
                res = {"error": f"{type(e).__name__}: {e}"}
            out = json.dumps(_clean(res), ensure_ascii=False)
        if ek:
            d = json.loads(out)
            out = json.dumps({**(d if isinstance(d, dict) else {"sonuc": d}), **ek},
                             ensure_ascii=False)
        return out

    def calistir(self, islem: str, /, **args) -> str:
        args = {k: v for k, v in args.items() if v is not None}
        return self._ex.submit(self._calistir, islem, args).result()


def sunucu_olustur(z: ZemaxBaglanti):
    s = _Server(name="zemax", instructions=TALIMAT)

    # --------------------------------------------------------------- okuma
    @s.tool()
    def zemax_ozet() -> str:
        """Açık tasarımın özeti: birim, afokal mi, açıklık, dalga boyları, fieldler,
        EFL (EFFL), F/# (WFNO), toplam uzunluk (TOTR), merit değeri, dosya adı."""
        return z.calistir("get_system_info")

    @s.tool()
    def zemax_yuzeyler() -> str:
        """Lens Data Editor: her yüzeyin yarıçap, kalınlık, cam, konik, yarı çap ve
        hangi parametrelerin değişken olduğu."""
        return z.calistir("get_prescription")

    @s.tool()
    def zemax_merit_fonksiyonu() -> str:
        """Merit değeri ve en çok katkı yapan operandlar."""
        return z.calistir("get_merit_function")

    @s.tool()
    def zemax_mtf_analizi(etiket: str = "mtf") -> str:
        """Polikromatik FFT MTF hesaplar; her field için Nyquist/4, /2 ve Nyquist'te
        T/S MTF, en kötü değerler ve ilk analize göre fark. Grafik (PNG) ve veri (CSV)
        çıktı klasörüne kaydedilir. etiket: dosya adı için kısa ad, ör. 'once', 'sonra'."""
        return z.calistir("analyze_mtf", tag=etiket)

    @s.tool()
    def zemax_spot() -> str:
        """Her field için polikromatik RMS spot yarıçapı (µm)."""
        return z.calistir("get_spot_rms")

    # ----------------------------------------------------------- değiştirme
    @s.tool()
    def zemax_afokal_ayarla(afokal: bool = True) -> str:
        """System Explorer > Aperture > 'Afocal Image Space' kutusunu açar (afokal=true)
        veya kapatır (afokal=false). Yalnızca bu ayarı değiştirir; yüzeylere dokunmaz.
        Açıkken MTF cyc/mrad, spot açısal birimde hesaplanır. Kullanıcı istemeden çağırma."""
        return z.calistir("set_afocal", afocal=afokal)

    @s.tool()
    def zemax_yuzey_degistir(yuzey: int, yaricap: float | None = None,
                             kalinlik: float | None = None, cam: str | None = None,
                             konik: float | None = None) -> str:
        """Bir yüzeyin değerlerini değiştirir; yalnızca verilen alanlar değişir.
        cam: ör. 'N-BK7'; hava için boş string ''."""
        return z.calistir("set_surface", surface=yuzey, radius=yaricap, thickness=kalinlik,
                          material=cam, conic=konik)

    @s.tool()
    def zemax_degisken_yap(yuzey: int, parametre: str, degisken: bool = True) -> str:
        """Optimizasyon için bir parametreyi değişken yapar (degisken=False: sabitler).
        parametre: 'radius', 'thickness' veya 'conic'."""
        return z.calistir("set_variable", surface=yuzey, param=parametre, variable=degisken)

    @s.tool()
    def zemax_yuzey_ekle(sira: int) -> str:
        """Verilen sıraya yeni (düz, kalınlığı 0) bir yüzey ekler."""
        return z.calistir("insert_surface", index=sira)

    @s.tool()
    def zemax_yuzey_sil(sira: int) -> str:
        """Verilen sıradaki yüzeyi siler."""
        return z.calistir("remove_surface", index=sira)

    @s.tool()
    def zemax_merit_kur(kriter: str = "spot", referans: str = "centroid", halka: int = 3,
                        efl_hedef: float | None = None,
                        max_toplam_uzunluk: float | None = None,
                        cam_min: float = 1.0, cam_max: float = 20.0, cam_kenar: float = 1.0,
                        hava_min: float = 0.1, hava_max: float = 1000.0,
                        hava_kenar: float = 0.1) -> str:
        """DİKKAT: mevcut merit fonksiyonunu SİLER ve Optimization Wizard ile yenisini
        kurar (kriter: 'spot' veya 'wavefront'; referans: 'centroid' veya 'chief'),
        cam/hava kalınlık sınırları ve isteğe bağlı EFL hedefi / maksimum toplam uzunluk
        ekler. Afokal sistemlerde efl_hedef verme. Kullanıcı istemeden çağırma."""
        return z.calistir("build_merit_function", criterion=kriter, reference=referans,
                          rings=halka, efl_target=efl_hedef,
                          max_total_length=max_toplam_uzunluk, glass_min=cam_min,
                          glass_max=cam_max, glass_edge=cam_kenar, air_min=hava_min,
                          air_max=hava_max, air_edge=hava_kenar)

    @s.tool()
    def zemax_operand_ekle(tip: str, hedef: float = 0.0, agirlik: float = 1.0,
                           parametreler: list[float] | None = None, satir: int = 1) -> str:
        """Merit fonksiyonuna tek operand ekler (ör. REAY, DIMX, MNCG, AXCL).
        parametreler: Zemax'taki Param1..Param8 sırasıyla."""
        return z.calistir("add_operand", type=tip, target=hedef, weight=agirlik,
                          params=parametreler, row=satir)

    @s.tool()
    def zemax_optimize(algoritma: str = "DLS", dongu: str = "auto") -> str:
        """Yerel optimizasyon (mevcut merit fonksiyonu ve değişkenlerle).
        algoritma: 'DLS' veya 'OD'. dongu: 'auto', '1', '5', '10', '50'."""
        return z.calistir("optimize", algorithm=algoritma, cycles=dongu)

    # ----------------------------------------------------- genel araçlar
    @s.tool()
    def zemax_ayar_oku(yol: str = "") -> str:
        """System Explorer'daki (SystemData) herhangi bir ayarı okur. yol boşsa ana
        başlıkları listeler; bir başlık verilirse (ör. "Aperture") içindeki ayarları
        listeler. Örnekler: "Aperture.AFocalImageSpace", "Aperture.ApertureType",
        "Fields.NumberOfFields", "Fields.GetField(2).Y",
        "Wavelengths.GetWavelength(1).Wavelength", "Units.LensUnits"."""
        return z.calistir("get_setting", path=yol)

    @s.tool()
    def zemax_ayar_yaz(yol: str, deger: str) -> str:
        """System Explorer'daki (SystemData) bir ayarı değiştirir. Önce zemax_ayar_oku ile
        yolu ve mevcut değeri doğrula. Açık/kapalı için "true"/"false", seçenekli
        ayarlar için Zemax'taki adı (ör. ApertureType için "FloatByStopSize") yaz.
        Kullanıcı istemeden çağırma."""
        return z.calistir("set_setting", path=yol, value=deger)

    @s.tool()
    def zemax_kod_calistir(kod: str) -> str:
        """Özel araç olmayan işler için açık tasarım üzerinde kısa bir ZOS-API Python kodu
        çalıştırır. Hazır isimler: system (=TheSystem, açık tasarım), ZOSAPI, np, math,
        sonuc (dict; buraya koyduğun değerler geri döner). print() çıktısı da döner.
        Örnekler: system.LDE.GetSurfaceAt(3).Radius, system.MCE (Multi-Configuration),
        system.TDE (Tolerance), system.SystemData.Fields.AddField(0, 5, 1.0),
        system.MFE.GetOperandAt(1).Value, system.Analyses.New_Analysis(...) (işin
        bitince analizin .Close()'unu çağır).
        Engelli: import, dosya işlemleri, Save/SaveAs/LoadFile, tasarımı kapatma.
        Kaydetmek için zemax_kopya_kaydet kullan. Kodu kısa tut; uzun döngü yazma.
        Kullanıcı istemeden tasarımı değiştiren kod çalıştırma."""
        return z.calistir("run_code", code=kod)

    # ---------------------------------------------------------- dosya işleri
    @s.tool()
    def zemax_kopya_kaydet(ad: str) -> str:
        """Açık tasarımın KOPYASINI çıktı klasörüne kaydeder (ad: uzantısız dosya adı).
        Açık dosyanın üstüne yazmaz, açık dosyanın adını değiştirmez."""
        return z.calistir("save_design", name=ad)

    @s.tool()
    def zemax_yedek_al() -> str:
        """Açık tasarımın o anki halinin yedeğini çıktı klasörüne kaydeder."""
        return z.calistir("yedek_al")

    @s.tool()
    def zemax_dosya_ac(yol: str) -> str:
        """DİKKAT: OpticStudio'da açık olan tasarımı kapatıp verilen .zmx dosyasını açar;
        kaydedilmemiş değişiklikler kaybolur. Yalnızca kullanıcı açıkça isterse çağır."""
        return z.calistir("open_file", path=yol)

    return s


def _ayarlar(config_path: str | None) -> dict:
    if config_path and os.path.exists(config_path):
        import yaml
        with open(config_path, encoding="utf-8") as fh:
            return yaml.safe_load(fh) or {}
    return {}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--config", default=os.path.join(ROOT, "config.yaml"),
                   help="Piksel aralığı ve MTF hedefleri için (isteğe bağlı)")
    p.add_argument("--mode", choices=["extension", "standalone"], default=None,
                   help="Varsayılan: extension (açık OpticStudio'ya bağlanır)")
    p.add_argument("--out", default=os.path.join(ROOT, "zemax_ciktilari"))
    p.add_argument("--pixel", type=float, default=None, help="Piksel aralığı (µm)")
    p.add_argument("--mock", action="store_true", help="Zemax yerine sahte arka uç (test)")
    a = p.parse_args(argv)

    cfg = _ayarlar(a.config)
    acfg = cfg.get("analysis", {})
    mode = a.mode or cfg.get("zemax", {}).get("mcp_mode", "extension")
    pixel = a.pixel or float(acfg.get("pixel_pitch_um", 15))
    z = ZemaxBaglanti(mode, a.out, pixel, acfg.get("mtf_targets"), mock=a.mock)
    sunucu_olustur(z).run()


if __name__ == "__main__":
    main()
