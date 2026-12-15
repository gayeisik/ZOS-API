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

INPUT "Surface number:", sg_surf
INPUT "Y step size (lens units):", sg_step
INPUT "Max Y (0 = semi-diameter):", sg_ymax

sg_nsurf = NSUR()
IF (sg_surf < 1) | (sg_surf > sg_nsurf)
    PRINT "HATA: Yuzey numarasi 1 ile ", sg_nsurf, " arasinda olmali."
    END
ENDIF
IF (sg_step <= 0)
    PRINT "HATA: Adim sifirdan buyuk olmali."
    END
ENDIF
IF (sg_ymax <= 0) THEN sg_ymax = SDIA(sg_surf)
IF (sg_ymax <= 0)
    PRINT "HATA: Yuzeyin yari capi sifir; en buyuk Y'yi elle girin."
    END
ENDIF

! Cikti dosyasi: lens yolu, uzanti (.zmx / .zos) atilarak
sg_fp$ = $FILEPATH()
sg_nv = sg_surf
sg_tz = 1
GOSUB NUM2STR
sg_out$ = $LEFTSTRING(sg_fp$, SLEN(sg_fp$) - 4) + "_S" + sg_t$ + "_sag.csv"
! Lens yolunda Turkce/ASCII disi harf varsa (or. "CAPLAR", "YUVARLANMIS"
! icindeki c, s harfleri) ZPL dosyayi olusturamayabilir. O durumda dosya
! Zemax veri klasorune (Belgeler\Zemax) yazilir.
sg_bad = 0
for sg_k, 1, SLEN(sg_fp$), 1
    sg_code = ASCI($RIGHTSTRING($LEFTSTRING(sg_fp$, sg_k), 1))
    if (sg_code < 32) | (sg_code > 126) then sg_bad = 1
next
if (sg_bad == 1) then sg_out$ = $DATAPATH() + "\S" + sg_t$ + "_sag.csv"

! Nokta sayisi: 0, adim, ..., < ymax ; ardindan ymax
sg_nstep = INTE(sg_ymax / sg_step + 1.0E-9)
IF (ABSO(sg_nstep * sg_step - sg_ymax) < 1.0E-9) THEN sg_nstep = sg_nstep - 1

OUTPUT sg_out$
FOR sg_i, 0, sg_nstep + 1, 1
    sg_y = sg_i * sg_step
    IF (sg_i == sg_nstep + 1) THEN sg_y = sg_ymax
    sg_sag = SAGG(0, sg_y, sg_surf)

    sg_nv = sg_y
    sg_tz = 1
    GOSUB NUM2STR
    sg_ys$ = sg_t$

    sg_nv = sg_sag
    sg_tz = 0
    IF (ABSO(sg_sag) < 1.0E-12) THEN sg_tz = 1
    GOSUB NUM2STR
    sg_ss$ = sg_t$

    sg_l$ = sg_ys$ + "," + sg_ss$
    PRINT sg_l$
NEXT
OUTPUT SCREEN

PRINT "Yuzey        : ", sg_surf
PRINT "Y araligi    : 0 .. ", sg_ymax, "  adim ", sg_step
PRINT "Nokta sayisi : ", sg_nstep + 2
PRINT "Yazildi      : ", sg_out$
END

! ----------------------------------------------------------------------------
! NV sayisini T$ metnine cevirir (8 ondalik, bastaki bosluklar atilir,
! ondalik ayirici her zaman nokta olur).
! TZ = 1 ise sondaki sifirlar ve ondalik ayirici da atilir (8.00000000 -> 8).
! ----------------------------------------------------------------------------
SUB NUM2STR
    FORMAT 20.8
    sg_t$ = $STR(sg_nv)
    LABEL 10
    IF (SLEN(sg_t$) > 1) & (ASCI($LEFTSTRING(sg_t$, 1)) == 32) THEN sg_t$ = $RIGHTSTRING(sg_t$, SLEN(sg_t$) - 1)
    IF (SLEN(sg_t$) > 1) & (ASCI($LEFTSTRING(sg_t$, 1)) == 32) THEN GOTO 10
    ! Ondalik virgulu noktaya cevrilir (Zemax "0,065" -> Creo "0.065")
    sg_u$ = ""
    FOR sg_k, 1, SLEN(sg_t$), 1
        sg_c$ = $RIGHTSTRING($LEFTSTRING(sg_t$, sg_k), 1)
        IF (ASCI(sg_c$) == 44) THEN sg_c$ = "."
        sg_u$ = sg_u$ + sg_c$
    NEXT
    sg_t$ = sg_u$
    IF (sg_tz == 0) THEN GOTO 30
    LABEL 20
    IF (SLEN(sg_t$) > 1) & (ASCI($RIGHTSTRING(sg_t$, 1)) == 48) THEN sg_t$ = $LEFTSTRING(sg_t$, SLEN(sg_t$) - 1)
    IF (SLEN(sg_t$) > 1) & (ASCI($RIGHTSTRING(sg_t$, 1)) == 48) THEN GOTO 20
    ! sondaki "." (46) atilir
    IF (SLEN(sg_t$) > 1) & (ASCI($RIGHTSTRING(sg_t$, 1)) == 46) THEN sg_t$ = $LEFTSTRING(sg_t$, SLEN(sg_t$) - 1)
    LABEL 30
RETURN
