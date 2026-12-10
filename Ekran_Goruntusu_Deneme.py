"""EKRAN GÖRÜNTÜSÜ DENEMESİ - ZEMAX ANALİZ PENCERELERİ (ZOS-API, Python)

NE YAPAR
  Uretilebilirlik_Raporu.py'ye "ekran görüntüsü modu" eklemeden önce bu
  yöntemin bu bilgisayarda çalışıp çalışmadığını dener:
    1. Açık OpticStudio'ya Interactive Extension ile bağlanır (açık dosya
       kullanılır, değiştirilmez, kaydedilmez).
    2. Seçilen yüzeyde üç analizi gerçek pencere olarak açar:
       Curvature Cross Section, Sag Table, ISO Element Drawing.
    3. Her analizden sonra OpticStudio'da yeni açılan pencereyi bulur, öne
       getirir ve iki yolla görüntüsünü alır:
         _ekran.png  : ekrandaki görüntü (pencere öndeyken ekrandan kesilir)
         _print.png  : Windows PrintWindow (pencere örtülü olsa da çalışabilir)
       Ayrıca OpticStudio ana penceresinin tamamını kaydeder (_anapencere.png).
    4. Bu yöntem için gereken bilgileri deneme_log.txt'ye yazar: açılan
       pencerelerin başlıkları, sınıfları, boyutları; analiz, sonuç ve ayar
       nesnelerinde resim / dışa aktarma ile ilgili fonksiyon adları; ayarların
       (yüzey numarası) uygulanıp uygulanmadığı.

NASIL ÇALIŞTIRILIR
  1. OpticStudio'da lens dosyasını aç.
  2. Programming > Interactive Extension'a bas ("Waiting for connection").
  3. python Ekran_Goruntusu_Deneme.py
  4. Yüzey numarasını gir. Script bitene kadar fareye / klavyeye dokunma:
     pencereler öne getirilip ekrandan görüntü alınıyor.
  5. Çıkan klasördeki PNG'leri ve deneme_log.txt'yi gönder.

ÇIKTILAR (lens dosyasının klasöründe "EKRAN DENEMESI" klasörüne)
  <analiz>_ekran.png, <analiz>_print.png, <analiz>_anapencere.png, deneme_log.txt

Yalnızca Windows'ta çalışır (ctypes ile Windows API, Pillow ile ekran görüntüsü).
"""

import ctypes
import ctypes.wintypes as wt
import os
import time
import traceback

import zos_common as zc

# %% User settings
bekleme_s = 2.0       # pencere açıldıktan / öne geldikten sonra çizilmesi için bekleme (s)
analizler = [         # (dosya adı, AnalysisIDM adayları)
    ('Curvature', ['SurfaceCurvatureCross']),
    ('SagTable', ['SagTable', 'SurfaceSagTable']),
    ('ISO', ['ISOElementDrawing', 'IsoElementDrawing', 'ISODrawing']),
]
anahtarlar = ('export', 'image', 'save', 'window', 'meta', 'bitmap', 'jpg', 'png', 'graphic', 'copy',
              'print', 'file', 'surface', 'singlet', 'element', 'step', 'title')

LOG = []


def log(*satirlar):
    for s in satirlar:
        print(s)
        LOG.append(str(s))


# =============================================================================
# WINDOWS API (ctypes)
# =============================================================================
user32 = ctypes.windll.user32 if os.name == 'nt' else None
gdi32 = ctypes.windll.gdi32 if os.name == 'nt' else None
ENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM) if os.name == 'nt' else None


def dpi_ayarla():
    """Pencere koordinatları ekran pikseliyle aynı olsun (ölçekli ekranlarda)."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def pencere_bilgisi(h):
    n = user32.GetWindowTextLengthW(h)
    baslik = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(h, baslik, n + 1)
    sinif = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(h, sinif, 256)
    r = wt.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return {'hwnd': h, 'baslik': baslik.value, 'sinif': sinif.value,
            'rect': (r.left, r.top, r.right, r.bottom), 'ust': bool(user32.GetParent(h) == 0),
            'gorunur': bool(user32.IsWindowVisible(h))}


def surec_kimligi(h):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    return pid.value


def opticstudio_ana_pencere():
    bulunan = []

    def cb(h, _):
        if user32.IsWindowVisible(h):
            b = pencere_bilgisi(h)
            if 'opticstudio' in b['baslik'].lower():
                bulunan.append(b)
        return True
    user32.EnumWindows(ENUMPROC(cb), 0)
    if not bulunan:
        return None
    return max(bulunan, key=lambda b: alan(b['rect']))


def surec_pencereleri(pid):
    """OpticStudio sürecinin bütün görünür pencereleri (üst ve alt pencereler)."""
    sonuc = {}

    def cocuk(h, _):
        if user32.IsWindowVisible(h):
            sonuc[h] = pencere_bilgisi(h)
        return True
    cocuk_cb = ENUMPROC(cocuk)

    def ust(h, _):
        if user32.IsWindowVisible(h) and surec_kimligi(h) == pid:
            sonuc[h] = pencere_bilgisi(h)
            user32.EnumChildWindows(h, cocuk_cb, 0)
        return True
    user32.EnumWindows(ENUMPROC(ust), 0)
    return sonuc


def alan(r):
    return max(0, r[2] - r[0]) * max(0, r[3] - r[1])


def one_getir(h):
    kok = user32.GetAncestor(h, 2) or h      # GA_ROOT
    user32.ShowWindow(kok, 9)                # SW_RESTORE
    user32.SetForegroundWindow(kok)
    try:
        user32.BringWindowToTop(h)
    except Exception:
        pass


def ekrandan_al(rect, dosya):
    from PIL import ImageGrab
    img = ImageGrab.grab(bbox=rect, all_screens=True)
    img.save(dosya)
    return img.size


def printwindow_al(h, dosya):
    """PrintWindow(PW_RENDERFULLCONTENT): pencere örtülü olsa da içeriğini çizer."""
    from PIL import Image
    r = wt.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    w, hh = r.right - r.left, r.bottom - r.top
    if w <= 0 or hh <= 0:
        raise RuntimeError('pencere boyutu sıfır')
    hdc = user32.GetWindowDC(h)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, hh)
    gdi32.SelectObject(mdc, bmp)
    ok = user32.PrintWindow(h, mdc, 2)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [('biSize', wt.DWORD), ('biWidth', wt.LONG), ('biHeight', wt.LONG), ('biPlanes', wt.WORD),
                    ('biBitCount', wt.WORD), ('biCompression', wt.DWORD), ('biSizeImage', wt.DWORD),
                    ('biXPelsPerMeter', wt.LONG), ('biYPelsPerMeter', wt.LONG), ('biClrUsed', wt.DWORD),
                    ('biClrImportant', wt.DWORD)]
    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth, bi.biHeight, bi.biPlanes, bi.biBitCount = w, -hh, 1, 32
    buf = ctypes.create_string_buffer(w * hh * 4)
    gdi32.GetDIBits(mdc, bmp, 0, hh, buf, ctypes.byref(bi), 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(h, hdc)
    Image.frombuffer('RGB', (w, hh), buf, 'raw', 'BGRX', 0, 1).save(dosya)
    return bool(ok)


# =============================================================================
# ZOS-API
# =============================================================================
def uyesi(nesne, ad_):
    """Nesnenin anahtar kelime içeren üye adları (API'de resim dışa aktarma var mı?)."""
    try:
        adlar = dir(nesne)
    except Exception as e:
        return ['dir() hata: %s' % e]
    return sorted(a for a in adlar if not a.startswith('_') and any(k in a.lower() for k in anahtarlar))


def ilk_asferik(TheSystem):
    lde = TheSystem.LDE
    for i in range(1, lde.NumberOfSurfaces - 1):
        s = lde.GetSurfaceAt(i)
        t = (zc.ad(s.Type) + ' ' + str(s.TypeName)).lower()
        if any(k in t for k in ('asphere', 'aspheric', 'binary')):
            return i
    return 1


def ayar_nesnesi(analiz):
    s = analiz.GetSettings()
    return getattr(s, '__implementation__', s)


def dene(TheSystem, pid, ana, ad_, idm_adlari, yuzey, klasor):
    log('', '=' * 70, 'ANALİZ: %s' % ad_)
    idm = None
    for a in idm_adlari:
        if hasattr(zc.ZOSAPI.Analysis.AnalysisIDM, a):
            idm = getattr(zc.ZOSAPI.Analysis.AnalysisIDM, a)
            log('AnalysisIDM: %s' % a)
            break
    if idm is None:
        benzer = [a for a in dir(zc.ZOSAPI.Analysis.AnalysisIDM)
                  if any(k in a.lower() for k in ('iso', 'sag', 'curv', 'drawing', 'element'))]
        log('AnalysisIDM bulunamadı (%s). Benzer adlar: %s' % (idm_adlari, benzer))
        return

    once = set(surec_pencereleri(pid))
    an = TheSystem.Analyses.New_Analysis(idm)
    try:
        s = ayar_nesnesi(an)
        log('Ayar nesnesi tipi: %s' % type(s).__name__, 'Ayar üyeleri: %s' % uyesi(s, 'ayar'))
        try:
            s.Surface.SetSurfaceNumber(int(yuzey))
            log('Surface.SetSurfaceNumber(%d): OK' % yuzey)
        except Exception as e:
            log('Surface.SetSurfaceNumber hata: %s' % e)
        try:
            ayar_dosyasi = os.path.join(klasor, '%s_ayar.cfg' % ad_)
            s.SaveTo(ayar_dosyasi)
            log('Ayarlar kaydedildi: %s' % ayar_dosyasi)
        except Exception as e:
            log('SaveTo hata: %s' % e)

        an.ApplyAndWaitForCompletion()
        log('Analiz nesnesi üyeleri: %s' % uyesi(an, 'analiz'))
        try:
            res = an.GetResults()
            log('Sonuç nesnesi üyeleri: %s' % uyesi(res, 'sonuc'))
            try:
                txt = os.path.join(klasor, '%s.txt' % ad_)
                res.GetTextFile(txt)
                log('GetTextFile: %s (%d bayt)' % (txt, os.path.getsize(txt) if os.path.isfile(txt) else -1))
            except Exception as e:
                log('GetTextFile hata: %s' % e)
        except Exception as e:
            log('GetResults hata: %s' % e)

        time.sleep(bekleme_s)
        sonra = surec_pencereleri(pid)
        yeni = [sonra[h] for h in sonra if h not in once and alan(sonra[h]['rect']) > 0]
        log('Yeni açılan görünür pencere sayısı: %d' % len(yeni))
        for b in sorted(yeni, key=lambda b: -alan(b['rect'])):
            log('   hwnd=%s  üst=%s  sınıf=%s  rect=%s  başlık="%s"'
                % (b['hwnd'], b['ust'], b['sinif'], b['rect'], b['baslik']))

        if yeni:
            hedef = max(yeni, key=lambda b: alan(b['rect']))
            one_getir(hedef['hwnd'])
            time.sleep(bekleme_s)
            rect = pencere_bilgisi(hedef['hwnd'])['rect']
            try:
                boyut = ekrandan_al(rect, os.path.join(klasor, '%s_ekran.png' % ad_))
                log('Ekrandan görüntü: %s_ekran.png  %s' % (ad_, boyut))
            except Exception as e:
                log('Ekrandan görüntü hata: %s' % e)
            try:
                ok = printwindow_al(hedef['hwnd'], os.path.join(klasor, '%s_print.png' % ad_))
                log('PrintWindow: %s_print.png  (PrintWindow dönüşü %s)' % (ad_, ok))
            except Exception as e:
                log('PrintWindow hata: %s' % e)
        else:
            log('Yeni pencere bulunamadı: analiz ana pencereye gömülü (docked) açılmış olabilir.')

        if ana is not None:
            one_getir(ana['hwnd'])
            time.sleep(bekleme_s)
            try:
                ekrandan_al(pencere_bilgisi(ana['hwnd'])['rect'], os.path.join(klasor, '%s_anapencere.png' % ad_))
                log('Ana pencere görüntüsü: %s_anapencere.png' % ad_)
            except Exception as e:
                log('Ana pencere görüntüsü hata: %s' % e)
    finally:
        try:
            an.Close()
        except Exception:
            pass


def main():
    if os.name != 'nt':
        zc.hata_cik('Bu deneme yalnızca Windows\'ta çalışır.')
    dpi_ayarla()

    TheApplication = zc.baglan('extension', deneme_sayisi=3)
    TheSystem = TheApplication.PrimarySystem
    dosya = str(TheSystem.SystemFile)
    klasor = zc.klasor_olustur(os.path.join(os.path.dirname(dosya) or os.getcwd(), 'EKRAN DENEMESI'))

    varsayilan = ilk_asferik(TheSystem)
    cevap = zc.inputdlg(['Yüzey numarası (sag, curvature ve ISO çizimi için):'], 'Ekran görüntüsü denemesi',
                        [str(varsayilan)])
    if cevap is None:
        return
    yuzey = int(cevap[0])

    log('Dosya: %s' % dosya, 'Yüzey: %d' % yuzey, 'OpticStudio: %s' % zc.ad(TheApplication.ProgramDir)
        if hasattr(TheApplication, 'ProgramDir') else '')
    for ozellik in ('ShowChangesInUI', 'Mode'):
        try:
            log('TheApplication.%s = %s' % (ozellik, zc.ad(getattr(TheApplication, ozellik))))
        except Exception:
            pass
    log('Uygulama üyeleri: %s' % uyesi(TheApplication, 'app'))
    try:
        log('Tools üyeleri: %s' % uyesi(TheSystem.Tools, 'tools'))
    except Exception:
        pass

    ana = opticstudio_ana_pencere()
    if ana is None:
        log('OpticStudio ana penceresi bulunamadı (başlığında "OpticStudio" geçen pencere yok).')
        pid = None
    else:
        pid = surec_kimligi(ana['hwnd'])
        log('Ana pencere: "%s"  rect=%s  pid=%d' % (ana['baslik'], ana['rect'], pid))

    print('\nPencereler açılıp görüntü alınacak; bitene kadar fareye / klavyeye dokunma...\n')
    for ad_, idm_adlari in analizler:
        try:
            dene(TheSystem, pid, ana, ad_, idm_adlari, yuzey, klasor)
        except Exception:
            log('HATA (%s):' % ad_, traceback.format_exc())

    logdosya = os.path.join(klasor, 'deneme_log.txt')
    with open(logdosya, 'w', encoding='utf-8') as f:
        f.write('\n'.join(LOG))
    print('\nBitti. Çıktılar: %s' % klasor)
    zc.kapat(TheApplication)


if __name__ == '__main__':
    main()
