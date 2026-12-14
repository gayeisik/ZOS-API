"""Kütüphane komutları.

  python -m kutuphane indeksle  C:\\Egitim_Malzemesi  [başka klasörler...]
  python -m kutuphane ara       "koma nasıl düzeltilir"
  python -m kutuphane sor       "Cooke triplette alan eğriliği nasıl azaltılır?"
  python -m kutuphane durum

İndeks varsayılan olarak ./kutuphane_indeks klasöründe tutulur (--indeks ile değişir).
"sor" komutu config.yaml'daki şirket modelini kullanır (zemax_agent ile aynı dosya).
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from .indeks import Kutuphane, kaynak_etiketi

VARSAYILAN_INDEKS = "kutuphane_indeks"

SOR_TALIMAT = """Sen bir optik mühendisliği asistanısın. Aşağıda şirket kütüphanesinden
(kitaplar, raporlar, Zemax tasarımları) bulunan kaynak parçalar var.
Kurallar:
- Cevabını YALNIZCA bu kaynaklara dayandır. Kaynaklarda yoksa "kütüphanede bulamadım" de.
- Her bilginin sonunda kaynağını köşeli parantezle göster, ör. [2].
- Türkçe, açık ve kısa yaz. Formül veya sayı veriyorsan kaynaktaki haliyle ver.
"""


def kaynaklari_yaz(sonuclar, max_chars=1500) -> str:
    out = []
    for i, c in enumerate(sonuclar, 1):
        out.append(f"[{i}] {kaynak_etiketi(c)}\n{c['text'][:max_chars]}")
    return "\n\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(prog="kutuphane")
    p.add_argument("--indeks", default=VARSAYILAN_INDEKS, help="İndeks klasörü")
    sub = p.add_subparsers(dest="komut", required=True)
    a = sub.add_parser("indeksle", help="Klasörlerdeki dosyaları oku ve fihrist çıkar")
    a.add_argument("klasorler", nargs="+")
    a.add_argument("--haric", action="append", default=None, metavar="KALIP",
                   help="Atlanacak dosya adı kalıbı, ör. --haric \"*_eski*\" (birden çok verilebilir). "
                        "Varsayılan: MC_*")
    a.add_argument("--mc-dahil", action="store_true",
                   help="Monte Carlo (MC_*) dosyalarını da oku")
    a = sub.add_parser("ara", help="Kütüphanede ara (model kullanmaz)")
    a.add_argument("soru")
    a.add_argument("-n", type=int, default=6)
    a.add_argument("--tur", choices=["pdf", "zmx", "txt", "md"])
    a = sub.add_parser("sor", help="Kütüphaneye bakarak şirket modeline sor")
    a.add_argument("soru")
    a.add_argument("-n", type=int, default=6)
    a.add_argument("--config", default="config.yaml")
    sub.add_parser("durum", help="Kütüphanede ne var?")
    args = p.parse_args(argv)

    k = Kutuphane(args.indeks)

    if args.komut == "indeksle":
        for d in args.klasorler:
            if not os.path.isdir(d):
                sys.exit(f"Klasör bulunamadı: {d}")
        from .indeks import VARSAYILAN_HARIC
        haric = [] if args.mc_dahil else list(VARSAYILAN_HARIC)
        haric += args.haric or []
        st = k.indeksle(args.klasorler, haric=tuple(haric))
        print(f"\nBitti. {st['toplam']} dosya ({st['yeni_veya_degisen']} yeni/değişen, "
              f"{st['onbellekten']} önbellekten, "
              f"{st['atlanan']} atlandı), "
              f"{st['parca']} parça. Hata: {st['hata']}, uyarı: {st['uyari']}.")
        print(f"İndeks: {k.dir}")
        return

    if k.parca_sayisi() == 0:
        sys.exit("Kütüphane boş. Önce: python -m kutuphane indeksle <klasör>")

    if args.komut == "durum":
        print(json.dumps(k.durum(), ensure_ascii=False, indent=2))
    elif args.komut == "ara":
        res = k.ara(args.soru, args.n, args.tur)
        if not res:
            print("Sonuç bulunamadı.")
        for i, c in enumerate(res, 1):
            print(f"\n[{i}] {kaynak_etiketi(c)}  (puan {c['score']})")
            print("    " + c["text"][:400].replace("\n", " ") + " ...")
    elif args.komut == "sor":
        import yaml
        from openai import OpenAI
        res = k.ara(args.soru, args.n)
        if not res:
            sys.exit("Kütüphanede ilgili bir şey bulunamadı.")
        with open(args.config, encoding="utf-8") as fh:
            llm = (yaml.safe_load(fh) or {})["llm"]
        client = OpenAI(base_url=llm["base_url"],
                        api_key=os.environ.get(llm.get("api_key_env", "LLM_API_KEY"), "yok"))
        cevap = client.chat.completions.create(
            model=llm["model"], temperature=0.2,
            messages=[{"role": "system", "content": SOR_TALIMAT},
                      {"role": "user", "content": f"KAYNAKLAR:\n{kaynaklari_yaz(res)}\n\n"
                                                  f"SORU: {args.soru}"}],
        ).choices[0].message.content
        print(cevap)
        print("\nKaynaklar:")
        for i, c in enumerate(res, 1):
            print(f"  [{i}] {kaynak_etiketi(c)}")


if __name__ == "__main__":
    main()
