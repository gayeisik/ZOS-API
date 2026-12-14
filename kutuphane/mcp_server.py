"""Kütüphaneyi Continue / OpenCode gibi programlara açan MCP sunucusu.

Continue'nun config.yaml dosyasına eklenir (README_KUTUPHANE.md'ye bakın):

  mcpServers:
    - name: Kutuphane
      command: C:\\...\\python.exe
      args: ["C:\\...\\ZOS-API\\kutuphane\\mcp_server.py",
             "--indeks", "C:\\...\\ZOS-API\\kutuphane_indeks"]

Sunucu yalnızca okur: kütüphanede arar ve sayfa getirir. Dosya değiştirmez.
"""

from __future__ import annotations

import argparse
import os
import sys
import threading

# Script olarak çalıştırılınca da paketi bulabilsin
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kutuphane.indeks import Kutuphane, kaynak_etiketi  # noqa: E402

try:                                        # mcp 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:                         # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

TALIMAT = ("Şirketin optik kütüphanesi: kitaplar, raporlar ve Zemax tasarımları. "
           "Optik sorularda önce kutuphanede_ara ile kaynak bul, cevabında kaynağı "
           "(dosya adı ve sayfa) belirt. Kaynakta olmayanı uydurma.")


class _Gecikmeli:
    """Fihristi arka planda yükler. Büyük fihristin yüklenmesi uzun sürebilir;
    Continue bağlantı kurarken beklemesin diye sunucu hemen açılır, fihrist
    ilk arama anında hazır değilse o arama yüklenmesini bekler."""

    def __init__(self, indeks_dir: str):
        self._k, self._hata = None, None
        self._t = threading.Thread(target=self._yukle, args=(indeks_dir,), daemon=True)
        self._t.start()

    def _yukle(self, d):
        try:
            self._k = Kutuphane(d)
        except Exception as e:  # hatayı araç cevabında göster
            self._hata = e

    def __getattr__(self, name):
        self._t.join()
        if self._hata is not None:
            raise RuntimeError(f"Fihrist yüklenemedi: {self._hata}")
        return getattr(self._k, name)


def sunucu_olustur(indeks_dir: str):
    k = _Gecikmeli(indeks_dir)
    server = _Server(name="kutuphane", instructions=TALIMAT)

    @server.tool()
    def kutuphanede_ara(soru: str, adet: int = 6, tur: str = "") -> str:
        """Şirket kütüphanesinde (kitaplar, raporlar, Zemax tasarımları) arama yapar.
        soru: aranacak konu, anahtar kelimelerle (Türkçe veya İngilizce).
        adet: kaç sonuç (1-15). tur: boş = hepsi, 'pdf' = belgeler, 'zmx' = tasarımlar."""
        if k.parca_sayisi() == 0:
            return ("Kütüphane boş. Kullanıcı önce terminalde "
                    "'python -m kutuphane indeksle <klasör>' komutunu çalıştırmalı.")
        res = k.ara(soru, max(1, min(int(adet), 15)), tur or None)
        if not res:
            return "Kütüphanede ilgili sonuç bulunamadı. Farklı anahtar kelimelerle deneyin."
        return "\n\n".join(f"[{i}] KAYNAK: {kaynak_etiketi(c)}\n{c['text']}"
                           for i, c in enumerate(res, 1))

    @server.tool()
    def sayfa_oku(dosya: str, sayfa: int = 0) -> str:
        """Bir kaynağın belirli sayfasının tamamını getirir (arama sonucunu genişletmek için).
        dosya: dosya adı veya bir kısmı. sayfa: sayfa no (Zemax dosyaları için 0)."""
        parts = k.sayfa(dosya, sayfa or None)
        if not parts:
            return "Bu dosya/sayfa kütüphanede bulunamadı."
        return f"KAYNAK: {kaynak_etiketi(parts[0])}\n\n" + "\n".join(p["text"] for p in parts)

    @server.tool()
    def kutuphane_durumu() -> str:
        """Kütüphanede kaç dosya olduğu ve son güncelleme zamanı."""
        d = k.durum()
        return (f"{d['dosya_sayisi']} dosya, {d['parca_sayisi']} parça, türler: {d['turler']}, "
                f"son güncelleme: {d['son_guncelleme']}")

    return server


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--indeks", default=os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kutuphane_indeks"))
    a = p.parse_args(argv)
    sunucu_olustur(a.indeks).run()


if __name__ == "__main__":
    main()
