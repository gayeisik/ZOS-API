# -*- coding: utf-8 -*-
"""ZOS-API baglantisi (pythonnet).

mod="extension" : Acik OpticStudio'ya Interactive Extension ile baglanir.
                  Once OpticStudio'da Programming > Interactive Extension'a basin.
mod="standalone": OpticStudio'yu arka planda kendisi acar.
"""
import os
import winreg

import clr


class ZOSBaglanti:
    def __init__(self, mod="extension", ornek=0, zaman_asimi=60, deneme_sayisi=3):
        self.mod = mod

        anahtar = winreg.OpenKey(
            winreg.ConnectRegistry(None, winreg.HKEY_CURRENT_USER),
            r"Software\Zemax", 0, winreg.KEY_READ)
        zemax_kok = winreg.QueryValueEx(anahtar, "ZemaxRoot")[0]
        winreg.CloseKey(anahtar)

        clr.AddReference(os.path.join(zemax_kok, r"ZOS-API\Libraries\ZOSAPI_NetHelper.dll"))
        import ZOSAPI_NetHelper  # noqa: E402

        if not ZOSAPI_NetHelper.ZOSAPI_Initializer.Initialize():
            raise RuntimeError("ZOS-API baslatilamadi (OpticStudio kurulumu bulunamadi).")
        zdir = ZOSAPI_NetHelper.ZOSAPI_Initializer.GetZemaxDirectory()
        clr.AddReference(os.path.join(zdir, "ZOSAPI.dll"))
        clr.AddReference(os.path.join(zdir, "ZOSAPI_Interfaces.dll"))
        import ZOSAPI  # noqa: E402

        self.ZOSAPI = ZOSAPI
        self.uygulama = None
        if mod == "extension":
            # Extension modunda IsValidLicenseForAPI = False, OpticStudio'nun o an
            # baglanti beklemedigi anlamina gelir (lisans sorunu degil). Kullaniciya
            # Interactive Extension'i yeniden actirip tekrar denenir.
            for deneme in range(1, deneme_sayisi + 1):
                self.baglanti = ZOSAPI.ZOSAPI_Connection()
                self.baglanti.ConnectionTimeoutSeconds = zaman_asimi
                app = self.baglanti.ConnectAsExtension(ornek)
                if app is not None and app.IsValidLicenseForAPI:
                    self.uygulama = app
                    break
                print("\n!! Extension baglantisi kurulamadi (deneme %d/%d)." % (deneme, deneme_sayisi))
                print("   OpticStudio'da Programming > Interactive Extension'a bas ve pencerede")
                print("   'Waiting for connection' (Baglanti bekleniyor) yazisini gor.")
                if deneme < deneme_sayisi:
                    input("   Sonra Enter'a bas...")
            if self.uygulama is None:
                raise RuntimeError(
                    "Interactive Extension baglantisi kurulamadi. OpticStudio'nun acik oldugunu ve "
                    "Interactive Extension penceresinin 'Waiting for connection' durumunda oldugunu "
                    "kontrol et; olmazsa mod='standalone' kullan.")
        else:
            self.baglanti = ZOSAPI.ZOSAPI_Connection()
            self.uygulama = self.baglanti.CreateNewApplication()
            if self.uygulama is None:
                raise RuntimeError("OpticStudio standalone baslatilamadi.")
            if not self.uygulama.IsValidLicenseForAPI:
                raise RuntimeError("Lisans ZOS-API (standalone) kullanimina izin vermiyor.")

        self.sistem = self.uygulama.PrimarySystem

    def kapat(self):
        if self.mod != "extension" and self.uygulama is not None:
            self.uygulama.CloseApplication()
        self.uygulama = None
