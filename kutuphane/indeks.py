"""Fihrist (arama dizini): SQLite FTS5 ile anahtar kelime araması (BM25 sıralama).

Hiçbir model veya internet gerektirmez; tamamen yerel çalışır.
Fihrist diskteki bir SQLite veritabanıdır: açılması anlıktır, milyonlarca parça
belleğe yüklenmeden aranır.

Türkçe ekler için basit bir kök kısaltma kullanılır ("aberasyonun" ~ "aberasyon"),
Türkçe karakterler sadeleştirilir ("ışık" ~ "isik"), böylece arama esnek olur.

Yapı (indeks klasörü):
  onbellek/<hash>.pkl : her dosyanın okunmuş parçaları (dosya değişmedikçe yeniden okunmaz)
  fihrist.sqlite      : dosyalar, parçalar ve arama dizini
  (eski sürümün fihrist.pkl dosyası, ilk dizinlemede önbellekten dönüştürülüp silinir)
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
import pickle
import re
import sqlite3
import threading
import time
from collections import Counter

from . import okuyucu

_FOLD = str.maketrans("ıışğüöçâîû", "iisguocaiu")
_TOKEN = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")
_DUR = set("""
ve veya ile için bir bu şu o da de ki mi mu mı mü ne gibi daha çok en olan olarak
ise ama fakat hem her ya yani kadar sonra önce göre ayrıca bunu buna bunun şunu
the a an of and or to in on for is are be with as by at from that this it its
which can was were will not into than then also these those such
""".translate(_FOLD).split())

# Varsayılan olarak atlanan dosyalar: Zemax Monte Carlo kopyaları (MC_T0001.zmx vb.)
VARSAYILAN_HARIC = ("MC_*",)

_SEMA = """
CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, mtime REAL, size INTEGER,
                                 warn TEXT, n INTEGER);
CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, file TEXT NOT NULL,
                                  page INTEGER, text TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS chunks_file ON chunks(file);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""
# Arama dizini metni ayrıca saklamaz (metin zaten chunks tablosunda): ~%40 daha az disk.
# contentless_delete SQLite 3.43+ ister; daha eskiyse metni de saklayan sürüme düşülür.
_FTS = ("CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(terms, content='', "
        "contentless_delete=1, tokenize=\"unicode61 tokenchars '-.'\")",
        "CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(terms, "
        "tokenize=\"unicode61 tokenchars '-.'\")")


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
        os.makedirs(self.dir, exist_ok=True)
        self.db_path = os.path.join(self.dir, "fihrist.sqlite")
        self._lock = threading.Lock()
        self.db = sqlite3.connect(self.db_path, check_same_thread=False)
        self.db.executescript(_SEMA)
        hata = None
        for ddl in _FTS:
            try:
                self.db.execute(ddl)
                hata = None
                break
            except sqlite3.OperationalError as e:
                hata = e
        if hata is not None:
            raise RuntimeError(f"SQLite tam metin arama (FTS5) kullanılamıyor: {hata}. "
                               "Python'u python.org'dan kurulmuş bir sürümle deneyin.")
        self.db.commit()

    # ---------------------------------------------------------------- yardımcı
    def _cache_path(self, path):
        h = hashlib.sha1(os.path.abspath(path).lower().encode("utf-8")).hexdigest()[:16]
        return os.path.join(self.cache_dir, f"{h}.pkl")

    def _dosya_sil(self, path):
        self.db.execute("DELETE FROM fts WHERE rowid IN (SELECT id FROM chunks WHERE file=?)",
                        (path,))
        self.db.execute("DELETE FROM chunks WHERE file=?", (path,))
        self.db.execute("DELETE FROM files WHERE path=?", (path,))

    def _dosya_ekle(self, path, st, data):
        self.db.execute("INSERT INTO files(path, mtime, size, warn, n) VALUES(?,?,?,?,?)",
                        (path, st.st_mtime, st.st_size, data["warn"], len(data["parts"])))
        ad = os.path.basename(path)
        for p in data["parts"]:
            cid = self.db.execute("INSERT INTO chunks(file, page, text) VALUES(?,?,?)",
                                  (path, p["page"], p["text"])).lastrowid
            self.db.execute("INSERT INTO fts(rowid, terms) VALUES(?,?)",
                            (cid, " ".join(tokens(p["text"] + " " + ad))))

    # ---------------------------------------------------------------- dizinleme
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

        stats = {"toplam": len(bulunan), "yeni_veya_degisen": 0, "onbellekten": 0,
                 "hata": 0, "uyari": 0, "atlanan": atlanan}
        with self._lock:
            db = self.db
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            eski = {p: (m, s) for p, m, s in db.execute("SELECT path, mtime, size FROM files")}
            kume = set(bulunan)
            silinen = [p for p in eski if p not in kume]
            for p in silinen:
                self._dosya_sil(p)
            if silinen:
                log(f"{len(silinen)} dosya artık yok veya atlanıyor; fihristten çıkarıldı.")

            t0 = time.time()
            for i, path in enumerate(bulunan, 1):
                try:
                    st = os.stat(path)
                except OSError as e:
                    stats["hata"] += 1
                    log(f"   HATA: {path}: {e}")
                    continue
                if eski.get(path) == (st.st_mtime, st.st_size):
                    continue                                  # değişmemiş, dokunma
                cp = self._cache_path(path)
                data = None
                if os.path.exists(cp) and os.path.getmtime(cp) >= st.st_mtime:
                    try:
                        with open(cp, "rb") as fh:
                            data = pickle.load(fh)
                        stats["onbellekten"] += 1
                    except Exception:
                        data = None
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
                if path in eski:
                    self._dosya_sil(path)
                self._dosya_ekle(path, st, data)
                if i % 250 == 0:
                    db.commit()
                    log(f"[{i}/{len(bulunan)}] fihriste yazıldı ({time.time() - t0:.0f} sn)")
            db.execute("INSERT OR REPLACE INTO meta VALUES('built_at', ?)",
                       (time.strftime("%Y-%m-%d %H:%M"),))
            db.commit()
            stats["uyari"] = db.execute("SELECT COUNT(*) FROM files WHERE warn IS NOT NULL"
                                        ).fetchone()[0]
            stats["parca"] = db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]

        # Artık kullanılmayan önbellek dosyalarını sil (ör. önceden okunmuş MC dosyaları)
        gecerli = {os.path.basename(self._cache_path(p)) for p in bulunan}
        for f in os.listdir(self.cache_dir):
            if f.endswith(".pkl") and f not in gecerli:
                os.remove(os.path.join(self.cache_dir, f))
        # Eski sürümün tek parça fihristi artık gereksiz
        eski_pkl = os.path.join(self.dir, "fihrist.pkl")
        if os.path.exists(eski_pkl):
            os.remove(eski_pkl)
            log("Eski fihrist.pkl dosyası yeni biçime dönüştürüldü ve silindi.")
        return stats

    # ------------------------------------------------------------------- arama
    def ara(self, soru: str, adet: int = 6, tur: str | None = None) -> list[dict]:
        """tur: None (hepsi), 'pdf', 'zmx' veya 'txt'."""
        terimler = list(dict.fromkeys(tokens(soru)))
        if not terimler:
            return []
        q = " OR ".join(f'"{t}"' for t in terimler)
        limit = max(adet * 15, 100) if not tur else 3000
        with self._lock:
            rows = self.db.execute(
                "SELECT c.id, c.file, c.page, c.text, f.rank FROM "
                "(SELECT rowid, rank FROM fts WHERE fts MATCH ? ORDER BY rank LIMIT ?) f "
                "JOIN chunks c ON c.id = f.rowid ORDER BY f.rank", (q, limit)).fetchall()
        out, per_file = [], Counter()
        uzanti = "." + tur.lower().lstrip(".") if tur else None
        for cid, path, page, text, rank in rows:
            if uzanti and not path.lower().endswith(uzanti):
                continue
            if per_file[path] >= 3:             # tek bir kitap sonuçları doldurmasın
                continue
            per_file[path] += 1
            out.append({"id": cid, "file": path, "page": page, "text": text,
                        "score": round(-rank, 3)})
            if len(out) >= adet:
                break
        return out

    def sayfa(self, dosya: str, sayfa: int | None) -> list[dict]:
        """Dosya adının bir kısmı + sayfa no ile o sayfanın tüm parçaları."""
        d = normalize(dosya)
        with self._lock:
            adaylar = [p for (p,) in self.db.execute("SELECT path FROM files")
                       if d in normalize(os.path.basename(p))]
            out = []
            for p in adaylar[:5]:
                out += [{"file": p, "page": pg, "text": t} for pg, t in self.db.execute(
                    "SELECT page, text FROM chunks WHERE file=? AND page IS ? ORDER BY id",
                    (p, sayfa))]
        return out

    def parca_sayisi(self) -> int:
        with self._lock:
            return self.db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]

    def dosya_listesi(self) -> list[str]:
        with self._lock:
            return [p for (p,) in self.db.execute("SELECT path FROM files ORDER BY path")]

    def durum(self) -> dict:
        with self._lock:
            files = self.db.execute("SELECT path, warn FROM files").fetchall()
            parca = self.db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            row = self.db.execute("SELECT value FROM meta WHERE key='built_at'").fetchone()
        tur = Counter(os.path.splitext(p)[1].lower() for p, _ in files)
        return {"dosya_sayisi": len(files), "parca_sayisi": parca, "turler": dict(tur),
                "son_guncelleme": row[0] if row else None,
                "uyarili_dosyalar": [os.path.basename(p) for p, w in files if w][:50]}


def kaynak_etiketi(c: dict) -> str:
    name = os.path.basename(c["file"])
    return f"{name}, s.{c['page']}" if c.get("page") else name
