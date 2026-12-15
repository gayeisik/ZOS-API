!!!!!!!!!!!!CSV output for Creo (zone table)!!!!!!!!!!!!
!
! DoeSag_v2.zpl'nin EN SONUNA (!!!End!!! satirinin altina) yapistirin.
! Not: ZPL'de yorum (!) satirin basinda olmali; kod satirinin sonuna yazilamaz.
! Text Viewer'daki zone tablosunu Creo icin CSV olarak yazar:
!     ZONE, ZONE RADIUS, SAG INNER RADIUS, SAG OUTER RADIUS
! Degerler 6 ondalikla, ondalik ayirici NOKTA, sutun ayirici VIRGUL.
! Satirlar Text Viewer'daki ile ayni: 1..zone_num ve son satir
! (zone_num+1, yari cap, son zone dis sag'i, kenar total sag'i).
! Dosya lens dosyasinin yanina yazilir:  S<yuzey>_DOE_zones.csv

! Baslik satiri: 1 = yaz, 0 = yazma
csv_header = 1

! Klasor: bos ("") birakilirsa lens dosyasinin klasoru kullanilir.
! Lens klasorunde Turkce harf varsa veya dosya cikmazsa buraya
! sonu "\" ile biten bir klasor yazin, or. "C:\Temp\"
csv_dir$ = ""

csv_fp$ = $FILEPATH()
csv_v = surf_number
csv_int = 1
gosub CSVNUM
! Dosya adi Turkce harf icermesin diye lens adi kullanilmaz;
! dosya lens dosyasinin klasorune "S<yuzey>_DOE_zones.csv" adiyla yazilir.
csv_dirlen = 0
for csv_k, 1, SLEN(csv_fp$), 1
    if ($RIGHTSTRING($LEFTSTRING(csv_fp$, csv_k), 1) $== "\") then csv_dirlen = csv_k
next
csv_folder$ = $LEFTSTRING(csv_fp$, csv_dirlen)
if (SLEN(csv_dir$) > 0) then csv_folder$ = csv_dir$
csv_out$ = csv_folder$ + "S" + csv_t$ + "_DOE_zones.csv"
print "CSV yaziliyor: ", csv_out$

output csv_out$
if (csv_header == 1) then print "ZONE,ZONE RADIUS,SAG INNER RADIUS,SAG OUTER RADIUS"

for csv_i, 1, zone_num + 1, 1
    ! zone_num'a kadar olan satirlar
    csv_r = 0
    csv_in = 0
    csv_outs = 0
    if (csv_i <= zone_num) then csv_r = zone_rad(csv_i)
    if (csv_i <= zone_num) then csv_outs = total_sag_zone(csv_i, 1)
    if (csv_i > 1) & (csv_i <= zone_num) then csv_in = total_sag_zone(csv_i - 1, 2)
    ! son satir (yari cap)
    if (csv_i == zone_num + 1) then csv_r = sdi
    if (csv_i == zone_num + 1) then csv_in = total_sag_zone(zone_num, 2)
    if (csv_i == zone_num + 1) then csv_outs = total_sag(iter_num)

    csv_v = csv_i
    csv_int = 1
    gosub CSVNUM
    csv_l$ = csv_t$

    csv_int = 0
    csv_v = csv_r
    gosub CSVNUM
    csv_l$ = csv_l$ + "," + csv_t$
    csv_v = csv_in
    gosub CSVNUM
    csv_l$ = csv_l$ + "," + csv_t$
    csv_v = csv_outs
    gosub CSVNUM
    csv_l$ = csv_l$ + "," + csv_t$

    print csv_l$
next
output screen

print "CSV yazildi: ", csv_out$
end

!---------------------------------------------------------------
! csv_v sayisini csv_t$ metnine cevirir.
! csv_int = 1: tam sayi, 0: 6 ondalik. Bastaki bosluklar atilir,
! ondalik virgul noktaya cevrilir (Zemax "0,832063" -> "0.832063").
!---------------------------------------------------------------
sub CSVNUM
    if (csv_int == 1) then format 10 int
    if (csv_int == 0) then format 20.6
    csv_t$ = $STR(csv_v)
    label 901
    IF ($LEFTSTRING(csv_t$, 1) $== " ") THEN csv_t$ = $RIGHTSTRING(csv_t$, SLEN(csv_t$) - 1)
    IF ($LEFTSTRING(csv_t$, 1) $== " ") THEN goto 901
    csv_u$ = ""
    for csv_k, 1, SLEN(csv_t$), 1
        csv_c$ = $RIGHTSTRING($LEFTSTRING(csv_t$, csv_k), 1)
        IF (csv_c$ $== ",") THEN csv_c$ = "."
        csv_u$ = csv_u$ + csv_c$
    next
    csv_t$ = csv_u$
return
