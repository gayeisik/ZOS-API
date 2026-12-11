"""Fihrist (arama dizini): BM25 ile anahtar kelime araması.

Hiçbir model veya internet gerektirmez; tamamen yerel çalışır.
Türkçe ekler için basit bir kök kısaltma kullanılır ("aberasyonun" ~ "aberasyon"),
Türkçe karakterler sadeleştirilir ("ışık" ~ "isik"), böylece arama esnek olur.

Yapı (indeks klasörü):
  onbellek/<hash>.pkl : her dosyanın okunmuş parçaları (dosya değişmedikçe yeniden okunmaz)
  fihrist.pkl         : tüm parçalar + ters dizin
"""

from __future__ import annotations

import fnmatch
import hashlib
import math
import os
import pickle
import re
import time
from collections import Counter, defaultdict

from . import okuyucu

SURUM = 1
_FOLD = str.maketrans("ıışğüöçâîû", "iisguocaiu")
_TOKEN = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")
_DUR = set("""
ve veya ile için bir bu şu o da de ki mi mu mı mü ne gibi daha çok en olan olarak
ise ama fakat hem her ya yani kadar sonra önce göre ayrıca bunu buna bunun şunu
the a an of and or to in on for is are be with as by at from that this it its
which can was were will not into than then also these those such
""".translate(_FOLD).split())

K1, B = 1.5, 0.75

# Varsayılan olarak atlanan dosyalar: Zemax Monte Carlo kopyaları (MC_T0001.zmx vb.)
VARSAYILAN_HARIC = ("MC_*",)


def normalize(text: str) -> str:
    return text.replace("İ", "i").replace("I", "i").lower().translate(_FOLD)


def tokens(text: str) -> list[str]:
    out = []
    for t in _TOKEN.findall(normalize(text)):
        if t in _DUR or len(t) < 2:
            continue
        if t.isalpha() and len(t) > 6:
            t = t[:6]          # kaba kök: aberrasyon/aberration/aberasyonu -> ortak önek
        out.append(t)
    return out


class Kutuphane:
    def __init__(self, indeks_dir: str):
        self.dir = os.path.abspath(indeks_dir)
        self.cache_dir = os.path.join(self.dir, "onbellek")
        self.chunks: list[dict] = []          # {"file", "page", "text"}
        self.postings: dict[str, list] = {}   # terim -> [(chunk_id, tf)]
        self.lengths: list[int] = []
        self.files: dict[str, dict] = {}      # yol -> {"mtime", "size", "warn", "n"}
        self.built_at = None
        p = os.path.join(self.dir, "fihrist.pkl")
        if os.path.exists(p):
            with open(p, "rb") as fh:
                d = pickle.load(fh)
            if d.get("surum") == SURUM:
                self.__dict__.update({k: d[k] for k in
                                      ("chunks", "postings", "lengths", "files", "built_at")})

    # ---------------------------------------------------------------- dizinleme
    def _cache_path(self, path):
        h = hashlib.sha1(os.path.abspath(path).lower().encode("utf-8")).hexdigest()[:16]
        return os.path.join(self.cache_dir, f"{h}.pkl")

    def indeksle(self, klasorler: list[str], log=print,
                 haric: tuple[str, ...] = VARSAYILAN_HARIC) -> dict:
        """haric: atlanacak dosya adı kalıpları (büyük/küçük harf duyarsız), ör. ("MC_*",)."""
        os.makedirs(self.cache_dir, exist_ok=True)
        kaliplar = [h.lower() for h in haric]
        bulunan, atlanan = [], 0
        for k in klasorler:
            for root, _, files in os.walk(k):
                for f in files:
                    if not f.lower().endswith(okuyucu.DESTEKLENEN) or f.startswith("~$"):
                        continue
                    if any(fnmatch.fnmatch(f.lower(), kp) for kp in kaliplar):
                        atlanan += 1
                        continue
                    bulunan.append(os.path.abspath(os.path.join(root, f)))
        bulunan.sort()
        log(f"{len(bulunan)} dosya bulundu, {atlanan} dosya atlandı ({', '.join(haric) or '-'}).")

        stats = {"toplam": len(bulunan), "yeni_veya_degisen": 0, "hata": 0, "uyari": 0,
                 "atlanan": atlanan}
        files, all_chunks = {}, []
        for i, path in enumerate(bulunan, 1):
            st = os.stat(path)
            cp = self._cache_path(path)
            old = self.files.get(path)
            data = None
            if old and old["mtime"] == st.st_mtime and old["size"] == st.st_size \
                    and os.path.exists(cp):
                with open(cp, "rb") as fh:
                    data = pickle.load(fh)
            if data is None:
                stats["yeni_veya_degisen"] += 1
                log(f"[{i}/{len(bulunan)}] okunuyor: {os.path.basename(path)}")
                try:
                    parts, warn = okuyucu.oku(path)
                except Exception as e:
                    stats["hata"] += 1
                    log(f"   HATA: {type(e).__name__}: {e}")
                    continue
                data = {"parts": parts, "warn": warn}
                with open(cp, "wb") as fh:
                    pickle.dump(data, fh)
                if warn:
                    log(f"   UYARI: {warn}")
            if data["warn"]:
                stats["uyari"] += 1
            files[path] = {"mtime": st.st_mtime, "size": st.st_size, "warn": data["warn"],
                           "n": len(data["parts"])}
            for p in data["parts"]:
                all_chunks.append({"file": path, "page": p["page"], "text": p["text"]})

        # Artık kullanılmayan önbellek dosyalarını sil (ör. önceden okunmuş MC dosyaları)
        gecerli = {os.path.basename(self._cache_path(p)) for p in files}
        for f in os.listdir(self.cache_dir):
            if f.endswith(".pkl") and f not in gecerli:
                os.remove(os.path.join(self.cache_dir, f))

        postings = defaultdict(list)
        lengths = []
        for cid, c in enumerate(all_chunks):
            tf = Counter(tokens(c["text"] + " " + os.path.basename(c["file"])))
            lengths.append(sum(tf.values()))
            for t, n in tf.items():
                postings[t].append((cid, n))

        self.chunks, self.postings, self.lengths = all_chunks, dict(postings), lengths
        self.files, self.built_at = files, time.strftime("%Y-%m-%d %H:%M")
        with open(os.path.join(self.dir, "fihrist.pkl"), "wb") as fh:
            pickle.dump({"surum": SURUM, "chunks": self.chunks, "postings": self.postings,
                         "lengths": self.lengths, "files": self.files,
                         "built_at": self.built_at}, fh, protocol=pickle.HIGHEST_PROTOCOL)
        stats["parca"] = len(all_chunks)
        return stats

    # ------------------------------------------------------------------- arama
    def ara(self, soru: str, adet: int = 6, tur: str | None = None) -> list[dict]:
        """tur: None (hepsi), 'pdf', 'zmx' veya 'txt'."""
        if not self.chunks:
            return []
        N = len(self.chunks)
        avg = sum(self.lengths) / N
        scores = defaultdict(float)
        for t in set(tokens(soru)):
            plist = self.postings.get(t)
            if not plist:
                continue
            idf = math.log(1 + (N - len(plist) + 0.5) / (len(plist) + 0.5))
            for cid, tf in plist:
                dl = self.lengths[cid]
                scores[cid] += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * dl / avg))
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        out, per_file = [], Counter()
        for cid, sc in ranked:
            c = self.chunks[cid]
            if tur and not c["file"].lower().endswith("." + tur.lower().lstrip(".")):
                continue
            if per_file[c["file"]] >= 3:        # tek bir kitap sonuçları doldurmasın
                continue
            per_file[c["file"]] += 1
            out.append({**c, "score": round(sc, 3), "id": cid})
            if len(out) >= adet:
                break
        return out

    def sayfa(self, dosya: str, sayfa: int | None) -> list[dict]:
        """Dosya adının bir kısmı + sayfa no ile o sayfanın tüm parçaları."""
        d = normalize(dosya)
        return [c for c in self.chunks
                if d in normalize(os.path.basename(c["file"])) and c["page"] == sayfa]

    def durum(self) -> dict:
        tur = Counter(os.path.splitext(f)[1].lower() for f in self.files)
        return {"dosya_sayisi": len(self.files), "parca_sayisi": len(self.chunks),
                "turler": dict(tur), "son_guncelleme": self.built_at,
                "uyarili_dosyalar": [os.path.basename(f) for f, v in self.files.items()
                                     if v["warn"]][:50]}


def kaynak_etiketi(c: dict) -> str:
    name = os.path.basename(c["file"])
    return f"{name}, s.{c['page']}" if c.get("page") else name
