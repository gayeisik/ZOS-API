! ============================================================================
! SAG TABLE -> CREO (Zemax ZPL makrosu)
!
! NE YAPAR
!   Kullaniciya yuzey numarasini, Y adimini ve en buyuk Y'yi sorar; secilen
!   yuzeyin sag degerlerini hesaplayip Creo'da "Table From File" ile CSV
!   olarak alinabilecek iki sutunlu bir dosya yazar:
!       0,0
!       8,0.06500817
!       ...
!       81,6.09488400
!   Baslik satiri yazilmaz (Creo tablosundaki baslik ayri kalir).
!
! HESAP
!   Sag = SAGG(0, Y, yuzey)  -> Sag Table'daki "Sag" sutunuyla ayni deger
!   Y   = 0, adim, 2*adim, ... ; son nokta her zaman en buyuk Y'dir
!         (orn. adim 8, yari cap 81 -> 0, 8, ..., 80, 81)
!   En buyuk Y icin 0 girilirse yuzeyin yari capi (Semi-Diameter) kullanilir.
!   Birim lens birimidir (genelde mm). Sag 8 ondalikla yazilir.
!   Ondalik ayirici, Windows/Zemax ayari virgul olsa da noktaya cevrilir;
!   sutun ayirici virguldur.
!
! CIKTI
!   Lens dosyasiyla ayni klasore:  <lens adi>_S<yuzey>_sag.csv
!
! KURULUM
!   Bu dosyayi OpticStudio'nun Macros klasorune kopyalayin
!   (Belgeler\Zemax\Macros), sonra Programming -> Macro List'ten calistirin.
! ============================================================================

INPUT "Surface number:", surf
INPUT "Y step size (lens units):", ystep
INPUT "Max Y (0 = semi-diameter):", ymax

nsurf = NSUR()
IF (surf < 1) | (surf > nsurf)
    PRINT "HATA: Yuzey numarasi 1 ile ", nsurf, " arasinda olmali."
    END
ENDIF
IF (ystep <= 0)
    PRINT "HATA: Adim sifirdan buyuk olmali."
    END
ENDIF
IF (ymax <= 0) THEN ymax = SDIA(surf)
IF (ymax <= 0)
    PRINT "HATA: Yuzeyin yari capi sifir; en buyuk Y'yi elle girin."
    END
ENDIF

! Cikti dosyasi: lens yolu, uzanti (.zmx / .zos) atilarak
FP$ = $FILEPATH()
NV = surf
TZ = 1
GOSUB NUM2STR
OUT$ = $LEFTSTRING(FP$, SLEN(FP$) - 4) + "_S" + T$ + "_sag.csv"

! Nokta sayisi: 0, adim, ..., < ymax ; ardindan ymax
nstep = INTE(ymax / ystep + 1.0E-9)
IF (ABSO(nstep * ystep - ymax) < 1.0E-9) THEN nstep = nstep - 1

OUTPUT OUT$
FOR i, 0, nstep + 1, 1
    y = i * ystep
    IF (i == nstep + 1) THEN y = ymax
    s = SAGG(0, y, surf)

    NV = y
    TZ = 1
    GOSUB NUM2STR
    YS$ = T$

    NV = s
    TZ = 0
    IF (ABSO(s) < 1.0E-12) THEN TZ = 1
    GOSUB NUM2STR
    SS$ = T$

    L$ = YS$ + "," + SS$
    PRINT L$
NEXT
OUTPUT SCREEN

PRINT "Yuzey        : ", surf
PRINT "Y araligi    : 0 .. ", ymax, "  adim ", ystep
PRINT "Nokta sayisi : ", nstep + 2
PRINT "Yazildi      : ", OUT$
END

! ----------------------------------------------------------------------------
! NV sayisini T$ metnine cevirir (8 ondalik, bastaki bosluklar atilir,
! ondalik ayirici her zaman nokta olur).
! TZ = 1 ise sondaki sifirlar ve ondalik ayirici da atilir (8.00000000 -> 8).
! ----------------------------------------------------------------------------
SUB NUM2STR
    FORMAT 20.8
    T$ = $STR(NV)
    LABEL 10
    IF (SLEN(T$) > 1) & (ASCI($LEFTSTRING(T$, 1)) == 32) THEN T$ = $RIGHTSTRING(T$, SLEN(T$) - 1)
    IF (SLEN(T$) > 1) & (ASCI($LEFTSTRING(T$, 1)) == 32) THEN GOTO 10
    ! Ondalik virgulu noktaya cevrilir (Zemax "0,065" -> Creo "0.065")
    U$ = ""
    FOR k, 1, SLEN(T$), 1
        C$ = $RIGHTSTRING($LEFTSTRING(T$, k), 1)
        IF (ASCI(C$) == 44) THEN C$ = "."
        U$ = U$ + C$
    NEXT
    T$ = U$
    IF (TZ == 0) THEN GOTO 30
    LABEL 20
    IF (SLEN(T$) > 1) & (ASCI($RIGHTSTRING(T$, 1)) == 48) THEN T$ = $LEFTSTRING(T$, SLEN(T$) - 1)
    IF (SLEN(T$) > 1) & (ASCI($RIGHTSTRING(T$, 1)) == 48) THEN GOTO 20
    ! sondaki "." (46) atilir
    IF (SLEN(T$) > 1) & (ASCI($RIGHTSTRING(T$, 1)) == 46) THEN T$ = $LEFTSTRING(T$, SLEN(T$) - 1)
    LABEL 30
RETURN
