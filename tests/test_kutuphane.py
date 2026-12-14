"""Kütüphane testleri: örnek PDF + örnek Zemax dosyası -> fihrist -> arama -> MCP."""

import asyncio
import os
import sys

import pytest

from kutuphane import okuyucu
from kutuphane.indeks import Kutuphane, tokens

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ZMX = """VERS 240101 0 0
MODE SEQ
NAME Cooke triplet ornek
NOTE 0 Kenar alanda MTF dusuk, L2 toleransa hassas
UNIT MM X W X CM MR CPMM
ENPD 10
WAVM 1 0.486 1
WAVM 2 0.5876 1
WAVM 3 0.656 1
YFLN 0 14 20 0 0 0 0 0 0 0 0 0
SURF 0
  TYPE STANDARD
  CURV 0.0
  DISZ INFINITY
SURF 1
  TYPE STANDARD
  CURV 4.5425638E-002
  DISZ 3.259
  GLAS N-SK16 0 0 1.62 60.3
SURF 2
  TYPE STANDARD
  CURV -2.29484E-003
  DISZ 6.008
SURF 3
  STOP
  TYPE STANDARD
  COMM "L2 on"
  CURV -4.50187E-002
  DISZ 1.0
  GLAS F2 0 0 1.62 36.4
SURF 4
  CURV 4.92805E-002
  DISZ 42.2
SURF 5
  TYPE STANDARD
  CURV 0.0
  DISZ 0
"""

PAGES = [
    "Bölüm 5: Alan eğriliği ve Petzval toplamı\n\nPetzval toplamını azaltmak için pozitif "
    "ve negatif elemanlar arasında boşluk bırakılır. Cooke triplette ortadaki negatif "
    "flint eleman alan eğriliğini düzeltir.",
    "Bölüm 6: Koma\n\nKoma, eksen dışı noktalarda kuyruklu yıldız biçiminde bir lekedir. "
    "Durdurucunun (stop) konumu değiştirilerek veya bükülme (bending) ile azaltılır.",
    "Ekler\n\nCam kataloğu: N-BK7, N-SK16, F2 camlarının kırılma indisleri ve Abbe sayıları.",
]


def _pdf(path):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    font = "Helvetica"
    for f in ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
              r"C:\Windows\Fonts\arial.ttf"):
        if os.path.exists(f):
            pdfmetrics.registerFont(TTFont("T", f))
            font = "T"
            break
    c = canvas.Canvas(path, pagesize=A4)
    for page in PAGES:
        y = 800
        c.setFont(font, 11)
        for line in page.split("\n"):
            while line:
                c.drawString(50, y, line[:90])
                line, y = line[90:], y - 16
            y -= 6
        c.showPage()
    c.save()


@pytest.fixture()
def lib(tmp_path):
    src = tmp_path / "malzeme"
    (src / "Kitaplar").mkdir(parents=True)
    (src / "Zemax").mkdir()
    _pdf(str(src / "Kitaplar" / "Lens_Tasarimi.pdf"))
    (src / "Zemax" / "triplet.zmx").write_bytes(ZMX.encode("utf-16"))   # BOM'lu UTF-16
    (src / "Kitaplar" / "notlar.md").write_text("Tolerans analizinde Monte Carlo 500 deneme.",
                                                 encoding="utf-8")
    k = Kutuphane(str(tmp_path / "indeks"))
    st = k.indeksle([str(src)], log=lambda *_: None)
    return k, st, src, tmp_path


def test_index_and_search(lib):
    k, st, src, _ = lib
    assert st["toplam"] == 3 and st["hata"] == 0
    r = k.ara("petzval alan eğriliğini nasıl azaltırım")
    assert r and r[0]["file"].endswith("Lens_Tasarimi.pdf") and r[0]["page"] == 1
    r = k.ara("koma stop konumu")
    assert r[0]["page"] == 2
    # Türkçe karakter olmadan da bulmalı
    assert k.ara("egriligi")[0]["page"] == 1
    # tasarım dosyası cam adıyla bulunur
    r = k.ara("N-SK16 triplet", tur="zmx")
    assert r and r[0]["file"].endswith("triplet.zmx")
    assert "Yarıçap" in "".join(c["text"] for c in k.sayfa("triplet", None))


def test_incremental_reindex(lib):
    k, st, src, tmp = lib
    st2 = Kutuphane(k.dir).indeksle([str(src)], log=lambda *_: None)
    assert st2["yeni_veya_degisen"] == 0 and st2["parca"] == st["parca"]
    # bir dosya değişirse yalnızca o yeniden okunur, eski parçaları silinir
    md = src / "Kitaplar" / "notlar.md"
    md.write_text("Tolerans analizinde kompansatör olarak arka odak kullanılır.", encoding="utf-8")
    os.utime(md, (md.stat().st_atime, md.stat().st_mtime + 10))
    st3 = Kutuphane(k.dir).indeksle([str(src)], log=lambda *_: None)
    assert st3["yeni_veya_degisen"] == 1 and st3["parca"] == st["parca"]
    k3 = Kutuphane(k.dir)
    assert k3.ara("kompansator")[0]["file"].endswith("notlar.md")
    assert not k3.ara("monte carlo 500 deneme", tur="md")


def test_zmx_parse(tmp_path):
    p = tmp_path / "a.zmx"
    p.write_bytes(ZMX.encode("utf-16"))
    z = okuyucu.zmx_ozet(str(p))
    assert z["name"] == "Cooke triplet ornek"
    assert z["wavelengths"] == [0.486, 0.5876, 0.656]
    assert z["fields"] == [0, 14, 20]
    s1 = z["surfaces"][1]
    assert s1["glass"] == "N-SK16" and abs(s1["radius"] - 22.014) < 0.01
    assert z["surfaces"][3]["stop"] and z["surfaces"][3]["comment"] == "L2 on"


def test_tokens_turkish():
    assert tokens("Aberasyonların") == tokens("aberasyon")
    assert tokens("IŞIK ışık") == ["isik", "isik"]


def test_mcp_server_stdio(lib):
    """Gerçek MCP bağlantısı: sunucuyu ayrı işlem olarak başlat, araçları çağır."""
    mcp = pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    k, *_ = lib

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=[os.path.join(ROOT, "kutuphane", "mcp_server.py"), "--indeks", k.dir])
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                assert {"kutuphanede_ara", "sayfa_oku", "kutuphane_durumu"} <= names
                res = await s.call_tool("kutuphanede_ara", {"soru": "koma"})
                text = res.content[0].text
                assert "Lens_Tasarimi.pdf, s.2" in text
                res = await s.call_tool("kutuphane_durumu", {})
                assert "3 dosya" in res.content[0].text

    asyncio.run(run())


def test_mc_files_skipped_and_cleaned(tmp_path):
    src = tmp_path / "Proje1"
    src.mkdir()
    for name in ("nominal.zmx", "MC_T0001.zmx", "mc_t0002.ZMX"):
        (src / name).write_bytes(ZMX.encode("utf-16"))
    k = Kutuphane(str(tmp_path / "idx"))
    # önce MC dahil oku (kullanıcının ilk çalıştırması gibi)
    st = k.indeksle([str(src)], log=lambda *_: None, haric=())
    assert st["toplam"] == 3 and len(os.listdir(k.cache_dir)) == 3
    # sonra varsayılan ayarla: MC'ler atlanır ve önbellekten silinir
    st = k.indeksle([str(src)], log=lambda *_: None)
    assert st["toplam"] == 1 and st["atlanan"] == 2
    assert len(os.listdir(k.cache_dir)) == 1
    assert [os.path.basename(f) for f in k.dosya_listesi()] == ["nominal.zmx"]
    assert all(r["file"].endswith("nominal.zmx") for r in k.ara("triplet"))


def test_migration_from_old_pickle_uses_cache(lib):
    """Eski sürüm: fihrist.pkl + önbellek var, SQLite yok -> dosyalar yeniden okunmadan dönüşür."""
    k, st, src, tmp = lib
    import shutil
    eski = tmp / "eski_indeks"
    shutil.copytree(os.path.join(k.dir, "onbellek"), eski / "onbellek")
    (eski / "fihrist.pkl").write_bytes(b"eski")
    k2 = Kutuphane(str(eski))
    st2 = k2.indeksle([str(src)], log=lambda *_: None)
    assert st2["yeni_veya_degisen"] == 0 and st2["onbellekten"] == 3
    assert st2["parca"] == st["parca"] and not (eski / "fihrist.pkl").exists()
    assert k2.ara("koma")[0]["page"] == 2
