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
    def __init__(self, mod="extension", ornek=0):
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
        self.baglanti = ZOSAPI.ZOSAPI_Connection()
        if mod == "extension":
            self.uygulama = self.baglanti.ConnectAsExtension(ornek)
        else:
            self.uygulama = self.baglanti.CreateNewApplication()

        if self.uygulama is None:
            raise RuntimeError(
                "OpticStudio'ya baglanilamadi. Interactive Extension modunda once "
                "OpticStudio'da Programming > Interactive Extension'a basin.")
        if not self.uygulama.IsValidLicenseForAPI:
            raise RuntimeError("Lisans ZOS-API kullanimina izin vermiyor.")

        self.sistem = self.uygulama.PrimarySystem

    def kapat(self):
        if self.mod != "extension" and self.uygulama is not None:
            self.uygulama.CloseApplication()
        self.uygulama = None
