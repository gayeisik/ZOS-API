"""Zemax MCP sunucusu: sahte arka uçla gerçek stdio bağlantısı üzerinden uçtan uca test."""

import asyncio
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_zemax_mcp_mock(tmp_path):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=[os.path.join(ROOT, "zemax_agent", "mcp_server.py"), "--mock",
                  "--out", str(tmp_path), "--config", "yok.yaml"])
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                assert {"zemax_ozet", "zemax_optimize", "zemax_mtf_analizi",
                        "zemax_kopya_kaydet", "zemax_merit_kur"} <= names

                async def call(n, **a):
                    res = await s.call_tool(n, a)
                    return json.loads(res.content[0].text)

                info = await call("zemax_ozet")
                assert info["num_surfaces"] == 8
                once = await call("zemax_mtf_analizi", etiket="once")
                assert "worst" in once
                # ilk değiştiren işlem otomatik yedek almalı
                r1 = await call("zemax_merit_kur", efl_hedef=40)
                assert "otomatik_yedek" in r1
                r2 = await call("zemax_degisken_yap", yuzey=6, parametre="radius")
                assert "otomatik_yedek" not in r2          # yalnızca bir kez
                opt = await call("zemax_optimize")
                assert opt["merit_after"] < opt["merit_before"]
                assert abs((await call("zemax_ozet"))["EFFL"] - 40) < 1e-3
                sonra = await call("zemax_mtf_analizi", etiket="sonra")
                assert "vs_baseline" in sonra
                af = await call("zemax_afokal_ayarla", afokal=True)
                assert af["afocal_simdi"] is True
                assert (await call("zemax_ozet"))["afocal"] is True
                liste = await call("zemax_ayar_oku", yol="Aperture")
                assert liste["ayarlar"]["AFocalImageSpace"] is True
                yaz = await call("zemax_ayar_yaz", yol="Aperture.AFocalImageSpace",
                                 deger="false")
                assert yaz["once"] is True and yaz["simdi"] is False
                yaz = await call("zemax_ayar_yaz", yol="Aperture.ApertureValue", deger="12.5")
                assert yaz["simdi"] == 12.5
                kod = await call("zemax_kod_calistir",
                                 kod="a = system.SystemData.Aperture\n"
                                     "print('EPD', a.ApertureValue)\nsonuc['x'] = 2 * 3")
                assert "EPD 12.5" in kod["cikti"] and kod["sonuc"]["x"] == 6
                for kotu in ("import os", "system.Save()", "open('a.txt')",
                             "system.Close(False)", "system.SaveAs('x.zmx')"):
                    r = await call("zemax_kod_calistir", kod=kotu)
                    assert "çalıştırılmadı" in r["error"], kotu
                hata_kod = await call("zemax_kod_calistir", kod="system.Yok.Bir")
                assert "AttributeError" in hata_kod["error"]
                kayit = await call("zemax_kopya_kaydet", ad="deneme 1")
                assert kayit["saved"].endswith("deneme_1.zmx")
                hata = await call("zemax_yuzey_degistir", yuzey=99, yaricap=5)
                assert "error" in hata

    asyncio.run(run())
    assert (tmp_path / "MTF_once.png").exists() and (tmp_path / "MTF_sonra.csv").exists()
