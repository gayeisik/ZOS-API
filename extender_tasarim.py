# -*- coding: utf-8 -*-
"""
EXTENDER TASARIMI - ASAMA 1 (ZOS-API, Python, Interactive Extension)

15-300 mm surekli zoom MWIR objektifin onune konacak 2x afokal extender'i
speclerden otomatik kurar ve optimize eder.

TERSTEN TASARIM
  Isik objektif tarafindan girer: objektifin giris pupili = STOP (S1).
  Extender'dan gecer ve dis dunyaya kolime cikar. Objektif de tersten
  tasarlandigi icin objektif dosyasi sonradan STOP'un yerine eklenebilir.
  Ters yonde extender 1/2x afokaldir:
      objektif tarafi (obje uzayi)   : cap D_ep,  aci theta
      dunya tarafi    (goruntu uzayi) : cap 2 D_ep, aci ~theta/2
  AMAG hedefi: Galile +0.5 (duz goruntu), Kepler -0.5 (ters goruntu).

YUZEY DUZENI
  S1  STOP = objektif giris pupili   (kalinlik = pupil derinligi, MCE ile)
  S2  objektif on vertex duzlemi     (kalinlik = extender boslugu >= 4.2, degisken)
  S3.. arka grup (objektife yakin) + on grup (dunyaya bakan)
       her grup 2 eleman: Silicon + Cleartran (ince lens akromat baslangici)
  Son yuzey dis dunyaya bakar: KURESEL, Marginal Ray Angle = 0 solve (afokallik).

ADIMLAR
  1) Paraksiyel on kontrol (ince lens): her form ve aday icin uzunluk, on
     lens capi, F sayisi; pupil derinligine gore on lens capi tablosu.
     Kepler 90 mm'ye sigmiyorsa (F sayisi < sinir) atlanir.
  2) Her aday icin sistem kurulur (malzeme indisleri Zemax'tan okunur,
     akromat guc dagilimi bunlarla hesaplanir).
  3) Merit function: AMAG, max yari cap, toplam vertex uzunlugu, bosluk +
     wizard (RMS dalga cephesi, centroid, cam/hava sinirlari).
  4) Local optimizasyon (DLS). Sonra mekanik zarf kontrolu: kenar sag'lari
     dahil uc-uca uzunluk ve kenar boslugu. Asim varsa sinir sikilastirilip
     tekrar optimize edilir.
  5) Ciktilar: her aday icin .zmx, ozet CSV. En iyi tasarim OpticStudio'ya
     yuklenir.

KULLANIM
  1) OpticStudio'daki acik calismayi kaydet (sistem silinecek).
  2) OpticStudio: Programming > Interactive Extension.
  3) python extender_tasarim.py
  AYAR["adim_adim"] = True iken her adimda durur, OpticStudio'da bakip Enter'a
  basarak devam edersin.

NOT: Kod ve yorumlarda Turkce karakter kullanilmadi.
"""
import csv
import math
import os
import sys
import traceback
from datetime import datetime

# =============================================================================
# AYARLAR
# =============================================================================
AYAR = {
    "buyutme": 2.0,                      # extender acisal buyutmesi (ileri yon)
    "dalga_boylari": [3.6, 4.25, 4.9],   # um
    "birincil_dalga": 2,                 # dalga_boylari icindeki sira (1'den)

    # Objektifin zoom konumlari. Her biri bir MCE konfigurasyonu olur.
    #   hfov, vfov     : objektifin TAM yatay / dikey gorus acisi [derece]
    #   giris_pupil_cap: o konumda objektifin giris pupil capi [mm]
    #   ep_derinlik    : objektif giris pupilinin objektif ON VERTEX'ine gore
    #                    konumu [mm]; + = vertex'in arkasinda (objektifin icinde)
    # !!! DOLDUR: Genis uc pupil capi ve iki konumun pupil derinligi bilinmiyor.
    #     36.6 / 0.0 yer tutucudur. Genis uctaki gercek pupil capi (15/F#)
    #     36.6'dan cok kucukse on lens bu varsayimdakinden kucuk cikar. Pupil
    #     derinligi arttikca on lens hizla buyur (on kontrol tablosuna bak).
    "konfigurasyonlar": [
        {"ad": "Tele_300",  "hfov": 1.95, "vfov": 1.47, "giris_pupil_cap": 36.6, "ep_derinlik": 0.0},
        {"ad": "Genis_15",  "hfov": 37.7, "vfov": 28.8, "giris_pupil_cap": 36.6, "ep_derinlik": 0.0},
    ],
    # Alan noktalari: yari kosegen acinin TANJANTININ oranlari (radyal, y-ekseni)
    "alan_oranlari": [0.0, 0.5, 0.7071, 0.866, 1.0],

    # Mekanik sinirlar
    "max_uzunluk": 90.0,       # extender uc-uca (kenar sag'lari dahil) [mm], bosluk haric
    "min_bosluk": 4.2,         # objektif on vertex ile extender arasi min [mm]
    "on_lens_max_cap": 158.0,  # [mm] mekanik
    "mekanik_pay_cap": 2.0,    # mekanik cap - acik aciklik capi [mm]

    # Malzemeler (Zemax INFRARED katalogu)
    "katalog": "INFRARED",
    "malzeme": {"si": "SILICON", "zns": "CLEARTRAN"},

    # Formlar. Eleman listeleri isik yonunde (objektif -> dunya) siralidir.
    # On grubun SON elemani dis dunyaya bakar (dayanikli oldugu icin Si).
    "galile": {
        "dene": True,
        "negatif_odaklar": [45.0, 55.0, 65.0],   # |f_arka| adaylari [mm]
        "arka_grup": ["si", "zns"],              # negatif grup
        "on_grup": ["zns", "si"],                # pozitif grup
    },
    "kepler": {
        "dene": True,
        "min_fno": 1.0,        # grup F sayisi bunun altindaysa atlanir
        "zorla": False,        # True: on kontrol uygun demese de dene
        "arka_grup": ["si", "zns"],
        "on_grup": ["zns", "si"],
    },
    "cam_payi_tahmini": 25.0,  # on kontrolde eleman kalinliklari toplami tahmini [mm]

    # Wizard sinirlari [mm]
    "cam": {"min_merkez": 3.0, "max_merkez": 20.0, "min_kenar": 2.0},
    "hava": {"min_merkez": 0.5, "max_merkez": 200.0, "min_kenar": 0.5},
    "grup_ici_hava": 2.0,

    # Optimizasyon
    "duzeltme_tur": 4,         # zarf asiminda tekrar optimizasyon sayisi
    "hammer_sure": 0,          # >0 ise local sonrasi Hammer [saniye]
    "cekirdek": os.cpu_count() or 4,

    "baglanti_modu": "extension",  # "extension" (canli izleme) veya "standalone"
    "adim_adim": True,         # her adimda durup Enter bekle
    "cikti_klasoru": None,     # None: bu dosyanin yaninda Extender_Tasarim_Cikti
}

DIFRAKSIYON_SINIRI = 1.0 / 14.0  # dalga, RMS


# =============================================================================
# YARDIMCILAR
# =============================================================================
def bekle(mesaj):
    if AYAR["adim_adim"]:
        input("\n>> " + mesaj + "  [Enter ile devam]")


def yari_kosegen_tan(cfg):
    th = math.tan(math.radians(cfg["hfov"] / 2.0))
    tv = math.tan(math.radians(cfg["vfov"] / 2.0))
    return math.hypot(th, tv)


def alan_acilari(cfg):
    t = yari_kosegen_tan(cfg)
    return [math.degrees(math.atan(o * t)) for o in AYAR["alan_oranlari"]]


def sag(c, h, k=0.0):
    if c == 0.0:
        return 0.0
    arg = 1.0 - (1.0 + k) * c * c * h * h
    if arg < 0.0:   # h yari capi asiyor: yarikure siniri
        return math.copysign(1.0 / abs(c), c)
    return c * h * h / (1.0 + math.sqrt(arg))


def egrilik(R):
    if R == 0.0 or math.isinf(R) or abs(R) > 1e12:
        return 0.0
    return 1.0 / R


def acik_sd_siniri():
    return (AYAR["on_lens_max_cap"] - AYAR["mekanik_pay_cap"]) / 2.0


# =============================================================================
# 1) PARAKSIYEL ON KONTROL
# =============================================================================
def ince_lens_izi(f_arka, cfg, ep_derinlik=None):
    """Ters yonde ince lens izi. Grup SD tahminleri (chief + marginal)."""
    M = AYAR["buyutme"]
    d = M * abs(f_arka) + f_arka           # Galile: (M-1)|f|, Kepler: (M+1)f
    ep = cfg["ep_derinlik"] if ep_derinlik is None else ep_derinlik
    P = ep + AYAR["min_bosluk"]             # stop -> arka grup
    u0 = yari_kosegen_tan(cfg)
    r = cfg["giris_pupil_cap"] / 2.0
    y_arka = P * u0
    u1 = u0 - y_arka / f_arka
    y_on = y_arka + d * u1
    ym_on = r * (1.0 - d / f_arka)
    return {"d": d, "sd_arka": abs(y_arka) + r, "sd_on": abs(y_on) + abs(ym_on)}


def aday_olustur(tip, f_arka):
    M = AYAR["buyutme"]
    ayar = AYAR[tip]
    cfgs = AYAR["konfigurasyonlar"]
    izler = [ince_lens_izi(f_arka, c) for c in cfgs]
    return {
        "ad": "%s_f%.0f" % (tip.capitalize(), abs(f_arka)),
        "tip": tip,
        "f_arka": f_arka,
        "f_on": M * abs(f_arka),
        "d": izler[0]["d"],
        "amag": (1.0 if tip == "galile" else -1.0) / M,
        "arka": ayar["arka_grup"],
        "on": ayar["on_grup"],
        "sd_arka": max(i["sd_arka"] for i in izler),
        "sd_on": min(max(i["sd_on"] for i in izler), acik_sd_siniri()),
        "sd_on_paraks": max(i["sd_on"] for i in izler),
    }


def on_kontrol():
    M = AYAR["buyutme"]
    cfgs = AYAR["konfigurasyonlar"]
    D = max(c["giris_pupil_cap"] for c in cfgs)
    L = AYAR["max_uzunluk"]
    cam = AYAR["cam_payi_tahmini"]
    adaylar = []

    print("=" * 78)
    print("1) PARAKSIYEL ON KONTROL (ince lens, ters yon)")
    print("=" * 78)
    for c in cfgs:
        a = alan_acilari(c)[-1]
        print("  %-10s yari kosegen: objektif tarafi %.2f deg -> dunya tarafi %.2f deg, EPD %.1f"
              % (c["ad"], a, math.degrees(math.atan(math.tan(math.radians(a)) / M)),
                 c["giris_pupil_cap"]))
    print("  Extender giris acikligi (dunya tarafi): %.1f mm" % (M * D))

    # Kepler
    if AYAR["kepler"]["dene"]:
        F = (L - cam) / (M + 1.0)
        fno = F / D if F > 0 else 0.0
        print("\n  KEPLER: f_arka = (%.0f - %.0f)/(%.0f+1) = %.1f mm -> grup F/# = %.2f"
              % (L, cam, M, F, fno))
        if fno >= AYAR["kepler"]["min_fno"] or AYAR["kepler"]["zorla"]:
            adaylar.append(aday_olustur("kepler", F))
            print("    -> denenecek")
        else:
            print("    -> ATLANDI: F/%.2f < F/%.2f, 2 elemanli gruplarla gerceklesmez."
                  % (fno, AYAR["kepler"]["min_fno"]))

    # Galile
    if AYAR["galile"]["dene"]:
        print("\n  GALILE: f_on = %.0f x |f_arka|, aralik d = (%.0f-1) x |f_arka|" % (M, M))
        derinlikler = [0.0, 10.0, 20.0, 30.0, 40.0]
        print("    %-8s %-8s %-8s %-10s %-9s | on lens acik cap [mm], pupil derinligi:"
              % ("|f_arka|", "f_on", "d", "~uzunluk", "F/# grup"))
        print("    " + " " * 47 + "| " + "  ".join("%5.0f" % x for x in derinlikler))
        for Fn in AYAR["galile"]["negatif_odaklar"]:
            aday = aday_olustur("galile", -Fn)
            caplar = []
            for x in derinlikler:
                caplar.append(2 * max(ince_lens_izi(-Fn, c, x)["sd_on"] for c in cfgs))
            print("    %-8.0f %-8.0f %-8.0f %-10.0f %-9.2f | %s"
                  % (Fn, M * Fn, aday["d"], aday["d"] + cam, Fn / D,
                     "  ".join("%5.0f" % x for x in caplar)))
            if 2 * aday["sd_on_paraks"] > acik_sd_siniri() * 2:
                print("      ! ayarlardaki pupil derinliginde paraksiyel on cap %.0f mm > %.0f mm"
                      " (optimizasyon sinirlamaya calisacak)"
                      % (2 * aday["sd_on_paraks"], 2 * acik_sd_siniri()))
            adaylar.append(aday)
    return adaylar


# =============================================================================
# 2) SISTEMIN KURULMASI
# =============================================================================
class Tasarimci:
    def __init__(self, z):
        self.z = z
        self.Z = z.ZOSAPI
        self.s = z.sistem

    # ------------------------------------------------------------------ temel
    def indeks(self, yuzey, dalga):
        T = self.Z.Editors.MFE.MeritOperandType
        return self.s.MFE.GetOperandValue(T.INDX, yuzey, dalga, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    def sistem_verisi(self, aday):
        Z, sd = self.Z, self.s.SystemData
        cfgs = AYAR["konfigurasyonlar"]
        sd.TitleNotes.Title = "Extender %s (ters yon)" % aday["ad"]
        sd.Aperture.ApertureType = Z.SystemData.ZemaxApertureType.EntrancePupilDiameter
        sd.Aperture.ApertureValue = cfgs[0]["giris_pupil_cap"]
        sd.Advanced.AFocalImageSpace = True
        sd.MaterialCatalogs.AddCatalog(AYAR["katalog"])

        wl = sd.Wavelengths
        dbs = AYAR["dalga_boylari"]
        wl.GetWavelength(1).Wavelength = dbs[0]
        for w in dbs[1:]:
            wl.AddWavelength(w, 1.0)
        wl.GetWavelength(AYAR["birincil_dalga"]).MakePrimary()

        f = sd.Fields
        f.SetFieldType(Z.SystemData.FieldType.Angle)
        acilar = alan_acilari(cfgs[0])
        f.GetField(1).Y = acilar[0]
        for a in acilar[1:]:
            f.AddField(0.0, a, 1.0)

    def lens_kur(self, aday):
        lde = self.s.LDE
        cfgs = AYAR["konfigurasyonlar"]
        mats = AYAR["malzeme"]
        elemanlar = list(aday["arka"]) + list(aday["on"])
        n = len(elemanlar)
        for _ in range(1 + 2 * n):
            lde.InsertNewSurfaceAt(2)
        ILK, SON = 3, 2 + 2 * n
        self.ILK, self.SON, self.n_arka = ILK, SON, len(aday["arka"])

        s1 = lde.GetSurfaceAt(1)
        s1.Comment = "OBJ GIRIS PUPILI (STOP)"
        s1.Thickness = cfgs[0]["ep_derinlik"]
        lde.GetSurfaceAt(2).Comment = "OBJEKTIF ON VERTEX"
        for i, m in enumerate(elemanlar):
            grup = "ARKA" if i < len(aday["arka"]) else "ON"
            a = lde.GetSurfaceAt(ILK + 2 * i)
            a.Material = mats[m]
            a.Comment = "%s E%d %s" % (grup, i + 1, mats[m])
        lde.GetSurfaceAt(SON).Comment = "DIS DUNYA YUZEYI (kuresel)"

        # Indisler ve Abbe sayilari (Zemax'tan)
        nd = len(AYAR["dalga_boylari"])
        pw = AYAR["birincil_dalga"]
        V, n_p = {}, {}
        for i, m in enumerate(elemanlar):
            if m in V:
                continue
            yz = ILK + 2 * i
            np_ = self.indeks(yz, pw)
            if np_ < 1.01:
                raise RuntimeError("'%s' malzemesi bulunamadi (indeks %.4f). AYAR['malzeme'] "
                                   "ve katalog adini kontrol et." % (mats[m], np_))
            dn = self.indeks(yz, 1) - self.indeks(yz, nd)
            n_p[m] = np_
            V[m] = (np_ - 1.0) / dn if dn != 0 else 1e9
            print("    %-10s n(%.2f um) = %.5f   V = %.1f"
                  % (mats[m], AYAR["dalga_boylari"][pw - 1], np_, V[m]))

        cam, hava = AYAR["cam"], AYAR["hava"]

        def grup(f_grup, liste, h):
            phi = 1.0 / f_grup
            if len(liste) == 1:
                guclar = [phi]
            else:
                V1, V2 = V[liste[0]], V[liste[1]]
                guclar = [phi * V1 / (V1 - V2), -phi * V2 / (V1 - V2)]
            el = []
            for m, g in zip(liste, guclar):
                c1 = g / (2.0 * (n_p[m] - 1.0))
                c2 = -c1
                hh = min(h, 0.95 / abs(c1)) if c1 else h
                s1_, s2_ = sag(c1, hh), sag(c2, hh)
                if g > 0:
                    ct = max(cam["min_merkez"], cam["min_kenar"] + s1_ - s2_)
                else:
                    ct = cam["min_merkez"] + 1.0
                el.append({"c1": c1, "c2": c2, "ct": min(ct, cam["max_merkez"])})
            havalar = []
            for a, b in zip(el[:-1], el[1:]):
                kenar = sag(b["c1"], h) - sag(a["c2"], h)
                havalar.append(max(AYAR["grup_ici_hava"], hava["min_kenar"] - kenar))
            kal = sum(e["ct"] for e in el) + sum(havalar)
            return el, havalar, kal

        hR = aday["sd_arka"] * 1.05
        hF = aday["sd_on"] * 1.02
        elR, havR, tR = grup(aday["f_arka"], aday["arka"], hR)
        elF, havF, tF = grup(aday["f_on"], aday["on"], hF)

        h_min = min(hR, hF)
        ara = aday["d"] - tR / 2.0 - tF / 2.0
        ara = max(ara, hava["min_merkez"],
                  hava["min_kenar"] - (sag(elF[0]["c1"], h_min) - sag(elR[-1]["c2"], h_min)))
        bosluk = max(AYAR["min_bosluk"], AYAR["min_bosluk"] - sag(elR[0]["c1"], hR))

        # LDE'ye yaz
        tum = elR + elF
        havalar = havR + [ara] + havF + [20.0]
        lde.GetSurfaceAt(2).Thickness = bosluk
        for i, e in enumerate(tum):
            a = lde.GetSurfaceAt(ILK + 2 * i)
            b = lde.GetSurfaceAt(ILK + 2 * i + 1)
            a.Radius = 1.0 / e["c1"] if e["c1"] else 0.0
            b.Radius = 1.0 / e["c2"] if e["c2"] else 0.0
            a.Thickness = e["ct"]
            b.Thickness = havalar[i]
        print("    Baslangic: bosluk %.2f, arka grup %.1f mm, grup arasi %.1f, on grup %.1f mm"
              % (bosluk, tR, ara, tF))

    def degiskenler(self):
        Z, lde = self.Z, self.s.LDE
        lde.GetSurfaceAt(2).ThicknessCell.MakeSolveVariable()
        for yz in range(self.ILK, self.SON + 1):
            srf = lde.GetSurfaceAt(yz)
            if yz < self.SON:
                srf.RadiusCell.MakeSolveVariable()
                srf.ThicknessCell.MakeSolveVariable()

        # Son yuzey: Marginal Ray Angle = 0 solve (afokallik)
        son = lde.GetSurfaceAt(self.SON)
        self.solve_var = False
        try:
            solve = son.RadiusCell.CreateSolveType(Z.Editors.SolveType.MarginalRayAngle)
            ok = False
            for ad in ("_S_MarginalRayAngle", "S_MarginalRayAngle_", "S_MarginalRayAngle"):
                alt = getattr(solve, ad, None)
                if alt is not None:
                    alt.Angle = 0.0
                    ok = True
                    break
            if not ok:
                raise AttributeError("MarginalRayAngle solve verisine erisilemedi")
            son.RadiusCell.SetSolveData(solve)
            self.solve_var = True
        except Exception as e:  # noqa: BLE001
            print("    ! Solve kurulamadi (%s); son yaricap degisken yapildi." % e)
            son.RadiusCell.MakeSolveVariable()

    def mce_kur(self):
        cfgs = AYAR["konfigurasyonlar"]
        if len(cfgs) < 2:
            return
        Z, mce = self.Z, self.s.MCE
        for _ in cfgs[1:]:
            mce.AddConfiguration(False)
        satirlar = [("APER", 0, [c["giris_pupil_cap"] for c in cfgs]),
                    ("THIC", 1, [c["ep_derinlik"] for c in cfgs])]
        for k in range(len(AYAR["alan_oranlari"])):
            satirlar.append(("YFIE", k + 1, [alan_acilari(c)[k] for c in cfgs]))
        for j, (tip, p1, degerler) in enumerate(satirlar):
            if j == 0 and mce.NumberOfOperands >= 1:
                op = mce.GetOperandAt(1)
            else:
                op = mce.AddOperand()
            op.ChangeType(getattr(Z.Editors.MCE.MultiConfigOperandType, tip))
            if p1:
                op.Param1 = p1
            for ci, v in enumerate(degerler):
                op.GetOperandCell(ci + 1).DoubleValue = float(v)
        mce.SetCurrentConfiguration(1)

    # ------------------------------------------------------- merit function
    def mf_kur(self, aday):
        Z, mfe = self.Z, self.s.MFE
        T = Z.Editors.MFE.MeritOperandType
        C = Z.Editors.MFE.MeritColumn
        self.satir_say = 0

        def ekle(tip, params=(), hedef=0.0, agirlik=0.0):
            self.satir_say += 1
            if self.satir_say == 1 and mfe.NumberOfOperands >= 1:
                op = mfe.GetOperandAt(1)
            else:
                op = mfe.AddOperand()
            op.ChangeType(getattr(T, tip))
            for i, p in enumerate(params):
                hucre = op.GetOperandCell(getattr(C, "Param%d" % (i + 1)))
                if isinstance(p, int):
                    hucre.IntegerValue = p
                else:
                    hucre.DoubleValue = p
            op.Target = hedef
            op.Weight = agirlik
            return self.satir_say

        cfgs = AYAR["konfigurasyonlar"]
        for ci in range(len(cfgs)):
            if len(cfgs) > 1:
                ekle("CONF", (ci + 1,))
            ekle("AMAG", (AYAR["birincil_dalga"],), aday["amag"], 10.0)
            r = ekle("MXSD", (self.ILK, self.SON))
            ekle("OPLT", (r,), acik_sd_siniri(), 10.0)
        r = ekle("TTHI", (self.ILK, self.SON - 1))
        self.uzunluk_lim = AYAR["max_uzunluk"] - 2.0     # sag payi; zarf kontrolu ile ayarlanir
        self.satir_uzunluk = ekle("OPLT", (r,), self.uzunluk_lim, 10.0)
        self.bosluk_lim = AYAR["min_bosluk"]
        self.satir_bosluk = ekle("CTGT", (2,), self.bosluk_lim, 10.0)
        baslangic = self.satir_say + 1

        wiz = mfe.SEQOptimizationWizard
        ayarlar = {
            "Type": 0,          # RMS
            "Data": 0,          # Wavefront
            "Reference": 0,     # Centroid
            "Ring": 2,          # 3 halka (Gaussian quadrature)
            "Arm": 0,           # 6 kol
            "OverallWeight": 1.0,
            "StartAt": baslangic,
            "IsGlassUsed": True,
            "GlassMin": AYAR["cam"]["min_merkez"],
            "GlassMax": AYAR["cam"]["max_merkez"],
            "GlassEdge": AYAR["cam"]["min_kenar"],
            "IsAirUsed": True,
            "AirMin": AYAR["hava"]["min_merkez"],
            "AirMax": AYAR["hava"]["max_merkez"],
            "AirEdge": AYAR["hava"]["min_kenar"],
        }
        for k, v in ayarlar.items():
            try:
                setattr(wiz, k, v)
            except Exception as e:  # noqa: BLE001
                print("    ! Wizard ayari '%s' yapilamadi: %s" % (k, e))
        wiz.Apply()

        # Wizard sinirlarini sadece extender yuzeylerine uygula (stop derinligi sabit)
        hava_tip = {T.MNCA, T.MXCA, T.MNEA}
        cam_tip = {T.MNCG, T.MXCG, T.MNEG}
        for r in range(baslangic, mfe.NumberOfOperands + 1):
            op = mfe.GetOperandAt(r)
            if op.Type in hava_tip:
                op.GetOperandCell(C.Param1).IntegerValue = 2
            elif op.Type in cam_tip:
                op.GetOperandCell(C.Param1).IntegerValue = self.ILK
        mfe.CalculateMeritFunction()

    def hedef_ayarla(self, satir, deger):
        self.s.MFE.GetOperandAt(satir).Target = deger

    # ---------------------------------------------------------- optimizasyon
    def local(self):
        Z = self.Z
        opt = self.s.Tools.OpenLocalOptimization()
        try:
            opt.Algorithm = Z.Tools.Optimization.OptimizationAlgorithm.DampedLeastSquares
            opt.Cycles = Z.Tools.Optimization.OptimizationCycles.Automatic
            opt.NumberOfCores = AYAR["cekirdek"]
            ilk = opt.InitialMeritFunction
            opt.RunAndWaitForCompletion()
            son = opt.CurrentMeritFunction
        finally:
            opt.Close()
        return ilk, son

    def hammer(self, sure):
        Z = self.Z
        h = self.s.Tools.OpenHammerOptimization()
        try:
            h.Algorithm = Z.Tools.Optimization.OptimizationAlgorithm.DampedLeastSquares
            h.NumberOfCores = AYAR["cekirdek"]
            h.RunAndWaitWithTimeout(float(sure))
            h.Cancel()
            h.WaitForCompletion()
            son = h.CurrentMeritFunction
        finally:
            h.Close()
        return son

    # --------------------------------------------------------- mekanik zarf
    def yari_caplar(self):
        """Her yuzey icin tum konfigurasyonlardaki en buyuk yari cap."""
        mce, lde = self.s.MCE, self.s.LDE
        ncfg = len(AYAR["konfigurasyonlar"])
        sd = {y: 0.0 for y in range(self.ILK, self.SON + 1)}
        for c in range(1, ncfg + 1):
            if ncfg > 1:
                mce.SetCurrentConfiguration(c)
            for y in sd:
                sd[y] = max(sd[y], lde.GetSurfaceAt(y).SemiDiameter)
        if ncfg > 1:
            mce.SetCurrentConfiguration(1)
        return sd

    def zarf(self):
        lde = self.s.LDE
        sd = self.yari_caplar()
        z, zs = 0.0, {}
        for y in range(self.ILK, self.SON + 1):
            zs[y] = z
            z += lde.GetSurfaceAt(y).Thickness
        noktalar = []
        for i in range((self.SON - self.ILK + 1) // 2):
            a, b = self.ILK + 2 * i, self.ILK + 2 * i + 1
            h = max(sd[a], sd[b])
            for y in (a, b):
                srf = lde.GetSurfaceAt(y)
                noktalar.append(zs[y] + sag(egrilik(srf.Radius), h, srf.Conic))
                noktalar.append(zs[y])
        zmin, zmax = min(noktalar), max(noktalar)
        bosluk = lde.GetSurfaceAt(2).Thickness
        return {
            "uzunluk": zmax - zmin,
            "vertex_uzunluk": zs[self.SON],
            "kenar_bosluk": bosluk + min(0.0, zmin),
            "merkez_bosluk": bosluk,
            "on_acik_cap": 2.0 * max(sd[self.SON], sd[self.SON - 1]),
            "max_acik_cap": 2.0 * max(sd.values()),
        }

    # -------------------------------------------------------------- sonuc
    def performans(self, aday):
        Z = self.Z
        T = Z.Editors.MFE.MeritOperandType
        mfe, mce = self.s.MFE, self.s.MCE
        cfgs = AYAR["konfigurasyonlar"]
        sonuc = []
        for ci, cfg in enumerate(cfgs):
            if len(cfgs) > 1:
                mce.SetCurrentConfiguration(ci + 1)
            amag = mfe.GetOperandValue(T.AMAG, AYAR["birincil_dalga"], 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
            acilar = alan_acilari(cfg)
            wfe = []
            for a in acilar:
                hy = a / acilar[-1] if acilar[-1] else 0.0
                try:
                    w = mfe.GetOperandValue(T.RWRC, 3, 0, 0.0, hy, 0.0, 0.0, 0.0, 0.0)
                except Exception:  # noqa: BLE001
                    w = float("nan")
                wfe.append(w)
            sonuc.append({"ad": cfg["ad"], "amag": amag, "wfe": wfe, "acilar": acilar})
        if len(cfgs) > 1:
            mce.SetCurrentConfiguration(1)
        return sonuc


# =============================================================================
# 3) TEK ADAY TASARIMI
# =============================================================================
def aday_tasarla(z, aday, klasor):
    print("\n" + "=" * 78)
    print("TASARIM: %s  (f_arka %.1f, f_on %.1f, aralik %.1f, AMAG hedef %+.2f)"
          % (aday["ad"], aday["f_arka"], aday["f_on"], aday["d"], aday["amag"]))
    print("=" * 78)
    t = Tasarimci(z)
    t.s.New(False)
    t.sistem_verisi(aday)
    t.lens_kur(aday)
    t.degiskenler()
    t.mce_kur()
    t.mf_kur(aday)
    bekle("Baslangic sistemi kuruldu (LDE / MFE / MCE'ye bakabilirsin).")

    print("  Local optimizasyon (DLS)...")
    for tur in range(AYAR["duzeltme_tur"] + 1):
        ilk, son = t.local()
        zr = t.zarf()
        print("   tur %d: MF %.5f -> %.5f | uzunluk %.2f mm, kenar bosluk %.2f mm, on cap %.1f mm"
              % (tur + 1, ilk, son, zr["uzunluk"], zr["kenar_bosluk"], zr["on_acik_cap"]))
        tamam = True
        if zr["uzunluk"] > AYAR["max_uzunluk"] + 1e-3:
            t.uzunluk_lim -= zr["uzunluk"] - AYAR["max_uzunluk"] + 0.3
            t.hedef_ayarla(t.satir_uzunluk, t.uzunluk_lim)
            print("     uzunluk asimi -> vertex siniri %.2f mm" % t.uzunluk_lim)
            tamam = False
        if zr["kenar_bosluk"] < AYAR["min_bosluk"] - 1e-3:
            t.bosluk_lim += AYAR["min_bosluk"] - zr["kenar_bosluk"] + 0.1
            t.hedef_ayarla(t.satir_bosluk, t.bosluk_lim)
            print("     kenar boslugu yetersiz -> merkez bosluk siniri %.2f mm" % t.bosluk_lim)
            tamam = False
        if tamam or tur == AYAR["duzeltme_tur"]:
            break

    if AYAR["hammer_sure"] > 0:
        print("  Hammer %d s..." % AYAR["hammer_sure"])
        son = t.hammer(AYAR["hammer_sure"])
        print("   Hammer MF: %.5f" % son)

    zr = t.zarf()
    perf = t.performans(aday)
    t.s.MFE.CalculateMeritFunction()
    mf = t.s.MFE.CalculateMeritFunction()

    dosya = os.path.join(klasor, aday["ad"] + ".zmx")
    t.s.SaveAs(dosya)

    mek_cap = zr["on_acik_cap"] + AYAR["mekanik_pay_cap"]
    uygun = (zr["uzunluk"] <= AYAR["max_uzunluk"] + 1e-3
             and zr["kenar_bosluk"] >= AYAR["min_bosluk"] - 1e-3
             and zr["max_acik_cap"] + AYAR["mekanik_pay_cap"] <= AYAR["on_lens_max_cap"] + 1e-3)
    max_wfe = max(max(p["wfe"]) for p in perf)

    print("\n  SONUC %s  (%s)" % (aday["ad"], "UYGUN" if uygun else "SINIR DISI"))
    print("   uc-uca uzunluk %.2f mm (vertex %.2f) | bosluk merkez %.2f / kenar %.2f mm"
          % (zr["uzunluk"], zr["vertex_uzunluk"], zr["merkez_bosluk"], zr["kenar_bosluk"]))
    print("   on lens acik cap %.1f mm, mekanik ~%.1f mm (max %.0f)"
          % (zr["on_acik_cap"], mek_cap, AYAR["on_lens_max_cap"]))
    for p in perf:
        print("   %-10s AMAG %+.4f | RMS WFE [dalga, %.2f um]: %s"
              % (p["ad"], p["amag"], AYAR["dalga_boylari"][AYAR["birincil_dalga"] - 1],
                 "  ".join("%.3f" % w for w in p["wfe"])))
    print("   (difraksiyon siniri ~%.3f dalga RMS)  dosya: %s" % (DIFRAKSIYON_SINIRI, dosya))
    bekle("%s tamamlandi." % aday["ad"])

    return {
        "ad": aday["ad"], "tip": aday["tip"], "f_arka": aday["f_arka"], "f_on": aday["f_on"],
        "mf": mf, "uzunluk": zr["uzunluk"], "vertex_uzunluk": zr["vertex_uzunluk"],
        "kenar_bosluk": zr["kenar_bosluk"], "on_acik_cap": zr["on_acik_cap"],
        "max_acik_cap": zr["max_acik_cap"], "max_wfe": max_wfe, "uygun": uygun,
        "perf": perf, "dosya": dosya, "solve": t.solve_var, "hata": "",
    }


# =============================================================================
# ANA AKIS
# =============================================================================
def csv_yaz(sonuclar, klasor):
    yol = os.path.join(klasor, "extender_ozet.csv")
    cfg_adlari = [c["ad"] for c in AYAR["konfigurasyonlar"]]
    with open(yol, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        bas = ["ad", "tip", "f_arka", "f_on", "uygun", "MF", "uzunluk_uc_uca", "vertex_uzunluk",
               "kenar_bosluk", "on_acik_cap", "max_acik_cap", "max_RMS_WFE"]
        for c in cfg_adlari:
            bas += ["AMAG_" + c, "maxWFE_" + c]
        bas += ["dosya", "hata"]
        w.writerow(bas)
        for s in sonuclar:
            if s.get("hata"):
                w.writerow([s["ad"], s.get("tip", "")] + [""] * (len(bas) - 4) + ["", s["hata"]])
                continue
            satir = [s["ad"], s["tip"], "%.2f" % s["f_arka"], "%.2f" % s["f_on"],
                     "EVET" if s["uygun"] else "HAYIR", "%.6f" % s["mf"],
                     "%.2f" % s["uzunluk"], "%.2f" % s["vertex_uzunluk"],
                     "%.2f" % s["kenar_bosluk"], "%.1f" % s["on_acik_cap"],
                     "%.1f" % s["max_acik_cap"], "%.4f" % s["max_wfe"]]
            for p in s["perf"]:
                satir += ["%.4f" % p["amag"], "%.4f" % max(p["wfe"])]
            satir += [s["dosya"], ""]
            w.writerow(satir)
    return yol


def main():
    adaylar = on_kontrol()
    if not adaylar:
        print("\nDenenecek aday yok.")
        return

    klasor = AYAR["cikti_klasoru"] or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "Extender_Tasarim_Cikti")
    klasor = os.path.join(klasor, datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.makedirs(klasor, exist_ok=True)

    print("\n%d aday denenecek: %s" % (len(adaylar), ", ".join(a["ad"] for a in adaylar)))
    if AYAR["baglanti_modu"] == "extension":
        print("\n>> OpticStudio'daki ACIK SISTEM SILINECEK, once kaydet.")
        print(">> Sonra OpticStudio'da Programming > Interactive Extension'a bas ve pencerede")
        print(">> 'Waiting for connection' yazisini gordukten SONRA Enter'a bas.")
        input(">> [Enter]")

    from zos_baglanti import ZOSBaglanti
    z = ZOSBaglanti(mod=AYAR["baglanti_modu"])
    print("Baglandi: OpticStudio %s" % z.uygulama.ZOSMajorVersion)

    sonuclar = []
    try:
        for aday in adaylar:
            try:
                sonuclar.append(aday_tasarla(z, aday, klasor))
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                sonuclar.append({"ad": aday["ad"], "tip": aday["tip"], "hata": str(e)})

        yol = csv_yaz(sonuclar, klasor)
        print("\n" + "=" * 78)
        print("OZET  (%s)" % yol)
        print("=" * 78)
        basarili = [s for s in sonuclar if not s.get("hata")]
        for s in sonuclar:
            if s.get("hata"):
                print("  %-14s HATA: %s" % (s["ad"], s["hata"]))
            else:
                print("  %-14s %-10s uzunluk %6.2f  on cap %6.1f  max WFE %.3f  MF %.5f"
                      % (s["ad"], "UYGUN" if s["uygun"] else "sinir disi", s["uzunluk"],
                         s["on_acik_cap"], s["max_wfe"], s["mf"]))
        if basarili:
            uygunlar = [s for s in basarili if s["uygun"]] or basarili
            en_iyi = min(uygunlar, key=lambda s: s["max_wfe"])
            z.sistem.LoadFile(en_iyi["dosya"], False)
            print("\nEn iyi tasarim OpticStudio'ya yuklendi: %s" % en_iyi["ad"])
    finally:
        z.kapat()


if __name__ == "__main__":
    sys.exit(main())
