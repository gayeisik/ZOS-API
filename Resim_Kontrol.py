"""RESİM DOSYASI KONTROLÜ (Python, OpticStudio gerekmez)

NE YAPAR
  Zemax_Disa_Aktarma_Deneme.py'nin ExportISODrawingImage ile kaydettiği
  ISO_* dosyalarının gerçekte hangi biçimde olduğunu bulur (dosya uzantısı
  biçimi göstermeyebilir) ve Python'un (Pillow) onları açıp açamadığını dener.
  Açabildiklerini <ad>_<uzantı>_kontrol.png olarak yeniden kaydeder; bu
  dosyalar Windows'ta normal açılmalıdır.

NASIL ÇALIŞTIRILIR
  python Resim_Kontrol.py  ->  "ZEMAX DISA AKTARMA DENEMESI" klasörünü seç.
  Konsoldaki çıktının fotoğrafını gönder.
"""

import glob
import os

import zos_common as zc

IMZALAR = [(b'\x89PNG', 'PNG'), (b'\xff\xd8\xff', 'JPEG'), (b'BM', 'BMP'), (b'GIF8', 'GIF'),
           (b'II*\x00', 'TIFF'), (b'MM\x00*', 'TIFF'), (b'\x01\x00\x00\x00', 'EMF (Windows metafile)'),
           (b'\xd7\xcd\xc6\x9a', 'WMF (Windows metafile)'), (b'%PDF', 'PDF'), (b'<?xml', 'XML'),
           (b'\xff\xfe', 'UTF-16 metin'), (b'PK', 'ZIP')]


def main():
    klasor = zc.uigetdir('ZEMAX DISA AKTARMA DENEMESI klasörünü seçin')
    if not klasor:
        return
    dosyalar = [f for f in sorted(glob.glob(os.path.join(klasor, 'ISO_*')))
                if not f.endswith('_kontrol.png') and os.path.splitext(f)[1].lower() in ('.png', '.jpg', '.bmp')]
    if not dosyalar:
        print('ISO_* resim dosyası bulunamadı: %s' % klasor)
        return
    for f in dosyalar:
        with open(f, 'rb') as fp:
            bas = fp.read(32)
        bicim = next((ad for imza, ad in IMZALAR if bas.startswith(imza)), 'bilinmiyor')
        print('\n%s  (%d bayt)' % (os.path.basename(f), os.path.getsize(f)))
        print('  ilk baytlar: %s' % bas[:16].hex(' '))
        print('  metin olarak: %r' % bas[:32])
        print('  gerçek biçim (imzadan): %s' % bicim)
        try:
            from PIL import Image
            with Image.open(f) as img:
                print('  Pillow açtı: biçim %s, boyut %s, mod %s' % (img.format, img.size, img.mode))
                cikis = os.path.splitext(f)[0] + '_' + os.path.splitext(f)[1][1:] + '_kontrol.png'
                img.convert('RGB').save(cikis)
                print('  yeniden kaydedildi: %s' % os.path.basename(cikis))
        except Exception as e:
            print('  Pillow açamadı: %s' % e)


if __name__ == '__main__':
    main()
