"""'Yapay Zekâya Sade Bir Giriş' eğitim PDF'ini üretir.

Çalıştırma:  python egitim/egitim_pdf_olustur.py
Çıktı:       egitim/Yapay_Zeka_Egitimi.pdf
"""

import os

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle, XPreformatted)

# ------------------------------------------------------------------ fontlar
FONT_DIRS = ["/usr/share/fonts/truetype/liberation", "/usr/share/fonts/truetype/dejavu",
             r"C:\Windows\Fonts"]


def _font(name, files):
    for d in FONT_DIRS:
        for f in files:
            p = os.path.join(d, f)
            if os.path.exists(p):
                pdfmetrics.registerFont(TTFont(name, p))
                return
    raise SystemExit(f"Font bulunamadı: {files}")


_font("Sans", ["LiberationSans-Regular.ttf", "arial.ttf"])
_font("Sans-B", ["LiberationSans-Bold.ttf", "arialbd.ttf"])
_font("Sans-I", ["LiberationSans-Italic.ttf", "ariali.ttf"])
_font("Mono", ["DejaVuSansMono.ttf", "consola.ttf"])
pdfmetrics.registerFontFamily("Sans", normal="Sans", bold="Sans-B", italic="Sans-I",
                              boldItalic="Sans-B")

# ------------------------------------------------------------------ renkler
INK = colors.HexColor("#1F2933")
MUTED = colors.HexColor("#52606D")
ACCENT = colors.HexColor("#1F5FA8")
ACCENT_LIGHT = colors.HexColor("#E8F0FA")
GREEN, GREEN_BG = colors.HexColor("#2F7D4F"), colors.HexColor("#E9F5EE")
AMBER, AMBER_BG = colors.HexColor("#A86A00"), colors.HexColor("#FFF5E0")
RED, RED_BG = colors.HexColor("#B03A2E"), colors.HexColor("#FBECEA")
GRID = colors.HexColor("#CBD2D9")

# ------------------------------------------------------------------ stiller
ss = {
    "title": ParagraphStyle("title", fontName="Sans-B", fontSize=28, leading=34,
                            textColor=INK, alignment=TA_CENTER),
    "subtitle": ParagraphStyle("subtitle", fontName="Sans", fontSize=14, leading=20,
                               textColor=MUTED, alignment=TA_CENTER),
    "h1": ParagraphStyle("h1", fontName="Sans-B", fontSize=19, leading=24, textColor=ACCENT,
                         spaceBefore=4, spaceAfter=10),
    "h2": ParagraphStyle("h2", fontName="Sans-B", fontSize=13.5, leading=18, textColor=INK,
                         spaceBefore=10, spaceAfter=5),
    "p": ParagraphStyle("p", fontName="Sans", fontSize=10.2, leading=14.6, textColor=INK,
                        spaceAfter=6),
    "small": ParagraphStyle("small", fontName="Sans", fontSize=9, leading=12.5,
                            textColor=MUTED),
    "cell": ParagraphStyle("cell", fontName="Sans", fontSize=9.5, leading=13, textColor=INK),
    "cellb": ParagraphStyle("cellb", fontName="Sans-B", fontSize=9.5, leading=13,
                            textColor=colors.white),
    "bullet": ParagraphStyle("bullet", fontName="Sans", fontSize=10.2, leading=14.6,
                             textColor=INK, leftIndent=14, bulletIndent=3, spaceAfter=3),
    "code": ParagraphStyle("code", fontName="Mono", fontSize=8.6, leading=11.5,
                           textColor=INK),
    "boxtitle": ParagraphStyle("boxtitle", fontName="Sans-B", fontSize=10.5, leading=14),
    "boxtext": ParagraphStyle("boxtext", fontName="Sans", fontSize=10, leading=14.5,
                              textColor=INK),
}

story = []


def H1(t):
    story.append(Paragraph(t, ss["h1"]))


def H2(t):
    story.append(Paragraph(t, ss["h2"]))


def P(t):
    story.append(Paragraph(t, ss["p"]))


def BL(items):
    for it in items:
        story.append(Paragraph(it, ss["bullet"], bulletText="•"))
    story.append(Spacer(1, 4))


def NL(items):
    for i, it in enumerate(items, 1):
        story.append(Paragraph(it, ss["bullet"], bulletText=f"{i}."))
    story.append(Spacer(1, 4))


BOX_KINDS = {
    "optik": ("Optik benzetmesi", ACCENT, ACCENT_LIGHT),
    "deneyin": ("Deneyin", GREEN, GREEN_BG),
    "dikkat": ("Dikkat", AMBER, AMBER_BG),
    "yasak": ("Asla yapmayın", RED, RED_BG),
    "ozet": ("Kısaca", INK, colors.HexColor("#F0F2F4")),
}


def BOX(kind, text, title=None):
    label, fg, bg = BOX_KINDS[kind]
    ts = ParagraphStyle("bt", parent=ss["boxtitle"], textColor=fg)
    body = [Paragraph(title or label, ts), Spacer(1, 3)]
    for part in (text if isinstance(text, list) else [text]):
        body.append(Paragraph(part, ss["boxtext"]))
    t = Table([[body]], colWidths=[170 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LINEBEFORE", (0, 0), (0, -1), 3, fg),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(KeepTogether([t, Spacer(1, 8)]))


def TABLE(rows, widths):
    data = [[Paragraph(c, ss["cellb"]) for c in rows[0]]]
    data += [[Paragraph(c, ss["cell"]) for c in r] for r in rows[1:]]
    t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), ACCENT),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F7FA")]),
        ("GRID", (0, 0), (-1, -1), 0.5, GRID),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(t)
    story.append(Spacer(1, 10))


def CODE(text):
    t = Table([[XPreformatted(text, ss["code"])]], colWidths=[170 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F4F5F7")),
        ("BOX", (0, 0), (-1, -1), 0.5, GRID),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(KeepTogether([t, Spacer(1, 8)]))


def FLOW(boxes, subtitle=None, back_label=None):
    """Soldan sağa kutular ve oklar; isteğe bağlı geri dönüş oku."""
    W, H = 170 * mm, 34 * mm if back_label else 24 * mm
    d = Drawing(W, H)
    n = len(boxes)
    gap = 9 * mm
    bw = (W - gap * (n - 1)) / n
    bh = 15 * mm
    y = H - bh - 2
    for i, (t1, t2, col) in enumerate(boxes):
        x = i * (bw + gap)
        d.add(Rect(x, y, bw, bh, rx=6, ry=6, fillColor=col, strokeColor=None))
        d.add(String(x + bw / 2, y + bh - 6 * mm, t1, fontName="Sans-B", fontSize=9.5,
                     fillColor=colors.white, textAnchor="middle"))
        d.add(String(x + bw / 2, y + 3.2 * mm, t2, fontName="Sans", fontSize=7.6,
                     fillColor=colors.white, textAnchor="middle"))
        if i < n - 1:
            x0, x1, ym = x + bw + 1, x + bw + gap - 2, y + bh / 2
            d.add(Line(x0, ym, x1, ym, strokeColor=MUTED, strokeWidth=1.4))
            d.add(Polygon([x1, ym, x1 - 5, ym + 3, x1 - 5, ym - 3], fillColor=MUTED,
                          strokeColor=None))
    if back_label:
        xa, xb = bw / 2, (n - 1) * (bw + gap) + bw / 2
        yb = y - 7 * mm
        for (xs, ys, xe, ye) in ((xb, y, xb, yb), (xb, yb, xa, yb), (xa, yb, xa, y - 2)):
            d.add(Line(xs, ys, xe, ye, strokeColor=MUTED, strokeWidth=1.2,
                       strokeDashArray=[3, 2]))
        d.add(Polygon([xa, y - 1, xa - 3, y - 6, xa + 3, y - 6], fillColor=MUTED,
                      strokeColor=None))
        d.add(String((xa + xb) / 2, yb - 10, back_label, fontName="Sans-I", fontSize=8,
                     fillColor=MUTED, textAnchor="middle"))
    items = [d]
    if subtitle:
        items.append(Paragraph(subtitle, ss["small"]))
    items.append(Spacer(1, 10))
    story.append(KeepTogether(items))


def NP():
    story.append(PageBreak())


C1, C2, C3, C4 = (colors.HexColor("#1F5FA8"), colors.HexColor("#2F7D4F"),
                  colors.HexColor("#7A4FA0"), colors.HexColor("#A86A00"))

# =================================================================== İÇERİK
# ---------------------------------------------------------------- kapak
story.append(Spacer(1, 55 * mm))
story.append(Paragraph("Yapay Zekâya Sade Bir Giriş", ss["title"]))
story.append(Spacer(1, 8))
story.append(Paragraph("Optik mühendisleri için, terimleri bilmeyenlere göre anlatım",
                       ss["subtitle"]))
story.append(Spacer(1, 18))
story.append(Paragraph("Model · Prompt · Ajan · Araç · Skill · Plugin · MCP · RAG · "
                       "Fine-tuning · VS Code · OpenCode", ss["subtitle"]))
story.append(Spacer(1, 60 * mm))
story.append(Paragraph("Aralık 2026", ss["subtitle"]))
NP()

# ---------------------------------------------------------------- içindekiler
H1("İçindekiler")
toc = [
    "1. Önce büyük resim: Yapay zekâ ne yapar, ne yapmaz?",
    "2. Model: yapay zekânın beyni",
    "3. Modelle konuşmak: prompt, bağlam, token",
    "4. İyi soru sormanın kuralları (optik örnekleriyle)",
    "5. Model bilgisini nereden alır? Eğitim, fine-tuning, RAG",
    "6. Araç (tool) ve ajan (agent): yapay zekâ iş yapınca",
    "7. MCP: araçlar için ortak priz",
    "8. Skill: yapay zekâya verilen iş talimatı",
    "9. Plugin (eklenti): hazır paket",
    "10. Programlar: sohbet, VS Code, terminal",
    "11. OpenCode nedir?",
    "12. Bizim Zemax projemizde hepsi nereye oturuyor?",
    "13. Güvenlik ve şirket kuralları",
    "14. Nereden başlamalı? Adım adım plan",
    "15. Sözlük",
]
BL(toc)
BOX("ozet", "Bu kitapçığı baştan sona sırayla okuyun; her bölüm bir öncekinin üstüne kurulu. "
    "Takıldığınız bir kelime olursa en sondaki <b>Sözlük</b>'e bakın.",
    title="Nasıl okunmalı?")
NP()

# ---------------------------------------------------------------- 1
H1("1. Önce büyük resim")
P("Bugün “yapay zekâ” denince çoğunlukla <b>dil modelleri</b> kastediliyor: yazdığınız "
  "metni okuyup metinle cevap veren programlar. ChatGPT, Claude, Gemini, Copilot, şirketinizin "
  "kataloğundaki modeller... hepsi bu türden.")
P("Bu programlar internetteki ve kitaplardaki çok büyük miktarda yazıyı okuyarak "
  "<b>“bir cümleden sonra en olası devam ne?”</b> sorusunu cevaplamayı öğrenmiştir. "
  "Bu basit görünen beceri, yeterince büyüdüğünde soru cevaplama, kod yazma, rapor "
  "özetleme, tercüme gibi işlere dönüşür.")
BOX("optik", "Dil modelini, <b>çok kitap okumuş ama hiç laboratuvara girmemiş bir stajyer</b> "
    "gibi düşünün. Aberasyon teorisini, Seidel katsayılarını, cam kataloglarını “okumuştur”; "
    "anlatabilir, yorum yapabilir. Ama elinde Zemax yoksa ışın izleyemez, ölçüm yapamaz. "
    "Sayıları da bazen “kulaktan dolma” uydurabilir.")
H2("Yapay zekâ ne yapar?")
BL(["Metin okur, anlar, yazar: rapor, e-posta, özet, tercüme.",
    "Kod yazar ve açıklar: MATLAB, Python scriptleri.",
    "Belge arasında arama yapıp soru cevaplar.",
    "Araç verilirse o aracı kullanır: Zemax'ı çalıştırmak, dosya açmak gibi."])
H2("Ne yapmaz (ya da güvenilmez)?")
BL(["<b>Hassas hesap yapmaz.</b> Işın izleme, MTF, tolerans gibi sayıları kafadan "
    "söylerse güvenmeyin; hesabı Zemax/MATLAB/Python yapmalı.",
    "<b>Bilmediğini bazen uydurur.</b> Buna <i>halüsinasyon</i> denir. Olmayan bir cam adı, "
    "olmayan bir Zemax komutu söyleyebilir.",
    "<b>Şirketinizi tanımaz.</b> Size özel tasarımlarınızı, standartlarınızı siz "
    "vermedikçe bilemez."])
BOX("ozet", "Yapay zekâ = çok okumuş, hızlı yazan, ama kontrol edilmesi gereken bir yardımcı. "
    "Karar ve sorumluluk mühendiste kalır.")
NP()

# ---------------------------------------------------------------- 2
H1("2. Model: yapay zekânın beyni")
P("<b>Model</b>, yapay zekânın kendisidir; yani “düşünen” kısım. Teknik olarak devasa bir "
  "sayı dosyasıdır (milyarlarca sayı). Bu sayılara <b>ağırlık</b> veya <b>parametre</b> denir. "
  "Model eğitilirken bu sayılar ayarlanır; tıpkı optimizasyonda değişkenlerin ayarlanması gibi.")
BOX("optik", "Zemax'ta bir lensi optimize ederken yarıçap ve kalınlıkları (değişkenler) merit "
    "fonksiyonu küçülene kadar ayarlarsınız. Model eğitimi de aynıdır: milyarlarca "
    "“değişken” vardır ve “bir sonraki kelimeyi doğru tahmin etme” hatası küçülene kadar "
    "ayarlanır. Eğitim bitince değişkenler <b>dondurulur</b>; elinize geçen şey bu dondurulmuş "
    "sayılar = model.")
H2("Model isimleri ve boyutları")
P("Modellerin isimlerinde sık gördüğünüz “7B”, “70B” gibi ifadeler parametre sayısıdır "
  "(B = milyar). Kabaca: <b>büyük model = daha akıllı ama daha yavaş ve daha pahalı</b>, "
  "daha güçlü bilgisayar (GPU) ister.")
TABLE([["Model ailesi", "Kimin", "Nerede çalışır"],
       ["Claude (Opus, Sonnet, Haiku)", "Anthropic", "Bulut (internet üzerinden)"],
       ["GPT", "OpenAI", "Bulut"],
       ["Gemini", "Google", "Bulut"],
       ["Llama, Qwen, Mistral, DeepSeek, Gemma", "Çeşitli şirketler, ağırlıkları açık",
        "Kendi bilgisayarınızda / şirket sunucusunda da çalışabilir"]],
      [62, 50, 58])
H2("Bulut model mi, şirket içi model mi?")
TABLE([["", "Bulut model (ör. Claude)", "Şirket içi model (sizin katalog)"],
       ["Nerede çalışır", "Firmanın sunucularında", "Şirketinizin kendi sunucularında"],
       ["Veriniz", "İnternet üzerinden dışarı gider", "Şirket ağından çıkmaz"],
       ["Zekâ seviyesi", "Genelde daha yüksek", "Modele göre değişir, genelde biraz daha düşük"],
       ["Kendi verinizle eğitilebilir mi", "Hayır", "Evet (fine-tuning)"],
       ["Kurulum/bakım", "Yok", "BT ekibi yapar"]],
      [40, 62, 68])
P("Şirketinizdeki <b>model kataloğu</b>, BT/yapay zekâ ekibinin şirket sunucularına kurduğu "
  "modellerin listesidir. Bir model “kataloğa eklendi” demek, o sunucuda çalışmaya hazır "
  "demektir.")
BOX("ozet", "Model = beyin. Tek başına bir şey yapmaz; onu bir programın içinden "
    "(sohbet ekranı, VS Code, OpenCode, bizim Zemax ajanı) kullanırsınız.")
NP()

# ---------------------------------------------------------------- 3
H1("3. Modelle konuşmak: prompt, bağlam, token")
H2("Prompt (istem)")
P("Modele yazdığınız mesajın adı <b>prompt</b>'tur. “Bu tolerans raporunu özetle” bir "
  "prompttur. Modelin cevabının kalitesi büyük ölçüde promptun kalitesine bağlıdır.")
H2("Sistem talimatı (system prompt)")
P("Kullanıcı görmeden, programın modele en başta verdiği talimattır. Örneğin bizim Zemax "
  "ajanında modele “Sen optik tasarım asistanısın, sayıları kafadan hesaplama, Zemax'a sor” "
  "diye bir sistem talimatı veriliyor. Modelin <b>iş tanımı</b> gibi düşünün.")
H2("Bağlam (context) ve bağlam penceresi")
P("Model, o anki konuşmada ona verilen her şeyi (sizin mesajlarınız, eklediğiniz dosyalar, "
  "kendi cevapları) <b>bağlam</b> olarak görür. Modelin aynı anda görebileceği metin miktarı "
  "sınırlıdır; buna <b>bağlam penceresi</b> denir.")
BOX("optik", "Bağlam penceresini, sistemin <b>alan açısı (FOV)</b> gibi düşünün. Görüş alanının "
    "içindekileri net görür, dışındakileri hiç görmez. Konuşma çok uzarsa en eski kısımlar "
    "alanın dışına düşer ve model onları “unutur”. Bu yüzden önemli bilgiyi tekrar hatırlatmak "
    "veya yeni bir konuşma başlatmak gerekebilir.")
H2("Token")
P("Model metni harf harf veya kelime kelime değil, <b>token</b> denen parçalar halinde okur. "
  "Kabaca 1 token ≈ 3-4 karakter, Türkçede bir kelime genelde 2-3 token eder. Bağlam penceresi "
  "ve bulut modellerin fiyatı token ile ölçülür.")
H2("Temperature (sıcaklık)")
P("Modelin cevaplarının ne kadar “yaratıcı” veya “tutarlı” olacağını ayarlayan bir sayıdır. "
  "Düşük (0-0.3): her seferinde benzer, temkinli cevap; teknik işler için uygun. Yüksek "
  "(0.8+): daha çeşitli, yaratıcı ama hata riski artar. Zemax ajanında 0.2 kullandık.")
H2("Halüsinasyon")
P("Modelin bilmediği bir şeyi kendinden emin bir şekilde uydurmasıdır. Örnek: “N-BK9 camı "
  "kullanın” (böyle bir cam yok). Bu yüzden önemli bilgileri <b>her zaman kontrol edin</b>.")
BOX("ozet", "Prompt = sorunuz. Sistem talimatı = modelin iş tanımı. Bağlam = modelin o an "
    "gördüğü her şey. Token = metin parçası. Halüsinasyon = uydurma.")
NP()

# ---------------------------------------------------------------- 4
H1("4. İyi soru sormanın kuralları")
P("Modele bir mühendise iş verir gibi yazın: <b>kim, ne, hangi koşulla, hangi formatta</b>.")
TABLE([["Zayıf prompt", "İyi prompt"],
       ["Lensimi iyileştir.",
        "Bu Cooke triplet tasarımında (EFL 50 mm, F/4, ±20° FOV, görünür bant) kenar alanda "
        "MTF düşük. Alan eğriliğini azaltmak için hangi parametreleri değişken yapmamı "
        "önerirsin? Gerekçesiyle 3 madde yaz."],
       ["Bu kodu düzelt.",
        "Ekteki MATLAB scripti MTF_Yield_Analysis.m, afokal dosyalarda frekansı yanlış "
        "ölçekliyor gibi. Frekans dönüşümünün olduğu yeri bul, hatayı açıkla, düzeltilmiş "
        "satırı ver. Başka hiçbir şeyi değiştirme."],
       ["Rapor yaz.",
        "Aşağıdaki tolerans sonuçlarından yöneticiye 1 sayfalık Türkçe özet yaz: "
        "verim, en hassas 3 parametre, öneri. Teknik terimleri kısa açıkla."]],
      [55, 115])
H2("Altın kurallar")
NL(["<b>Bağlam verin:</b> Sistemin türü, birimler, hedef değerler, kısıtlar.",
    "<b>Görevi net yazın:</b> “Açıkla”, “karşılaştır”, “kodu yaz”, “hata bul” gibi.",
    "<b>Formatı söyleyin:</b> Tablo, madde madde, 1 sayfa, Türkçe...",
    "<b>Sınır koyun:</b> “Sadece şunu değiştir”, “emin değilsen söyle”.",
    "<b>Örnek verin:</b> İstediğiniz çıktının bir örneği varsa ekleyin.",
    "<b>Parçalayın:</b> Büyük işi adım adım isteyin; her adımı kontrol edin.",
    "<b>Kontrol edin:</b> Sayıları ve iddiaları Zemax'ta / kaynağında doğrulayın."])
BOX("deneyin", "Şirket modelinize şunu yazın: <i>“Bir Cooke triplette Petzval toplamını "
    "azaltmanın 3 yolunu, her biri için tasarıma etkisiyle birlikte madde madde açıkla. "
    "Emin olmadığın yerde bunu belirt.”</i> Sonra aynı soruyu tek kelimeyle (“Petzval?”) "
    "sorup cevapları karşılaştırın.")
NP()

# ---------------------------------------------------------------- 5
H1("5. Model bilgisini nereden alır?")
P("Bir modelin bir konuyu “bilmesi” için üç yol vardır. Bunları karıştırmamak önemli:")
TABLE([["Yöntem", "Ne demek", "Benzetme", "Ne zaman"],
       ["<b>Ön eğitim</b> (pre-training)",
        "Modeli üreten firma, model yapılırken internetteki dev metinle eğitir.",
        "Okul / üniversite",
        "Siz yapmazsınız; çok pahalı."],
       ["<b>Fine-tuning</b> (ince ayar eğitimi)",
        "Hazır modeli kendi örneklerinizle biraz daha eğitirsiniz. Model kalıcı olarak "
        "değişir.",
        "İşe girince yapılan staj / oryantasyon",
        "Belli bir yazım tarzı, format, şirket jargonu öğretmek için."],
       ["<b>RAG</b> (belgeden bakarak cevap)",
        "Model değişmez. Soru gelince program ilgili belgeleri bulur ve modele “şunlara "
        "bakarak cevapla” diye verir.",
        "Kütüphaneye gidip kaynağa bakmak",
        "Şirket dokümanları, tasarım arşivi, standartlar. <b>Çoğu durumda ilk tercih.</b>"]],
      [32, 55, 35, 48])
H2("Fine-tuning hakkında gerçekçi beklenti")
BL(["Fine-tuning modele <b>yeni bilgi ezberletmek</b> için iyi değildir; <b>davranış</b> "
    "(tarz, format, terminoloji) öğretmek için iyidir.",
    "Kaliteli örnek ister: “soru → uzman cevabı” çiftlerinden birkaç yüz-birkaç bin tane.",
    "GPU'lu bir sunucu gerekir. Genelde <b>LoRA</b> denen ucuz bir yöntem kullanılır "
    "(modelin tamamı yerine küçük bir eki eğitmek).",
    "Eğitim modeli <b>hesap makinesine çevirmez</b>; ışın izleme yine Zemax'ın işidir."])
BOX("optik", "RAG, tasarımcının masasında açık duran katalog ve eski projeler gibidir: her soru "
    "için ilgili sayfayı açıp bakar. Fine-tuning ise tasarımcının yıllar içinde edindiği "
    "“el alışkanlığı”dır. Önce katalogu masaya koyun (RAG); yetmezse alışkanlık kazandırın "
    "(fine-tuning).")
NP()

# ---------------------------------------------------------------- 6
H1("6. Araç (tool) ve ajan (agent)")
P("Tek başına bir model sadece <b>metin yazar</b>. Bir şeyi <b>yapabilmesi</b> için ona "
  "<b>araç</b> verilir. Araç, programın modele sunduğu bir yetenektir: “dosya oku”, "
  "“Zemax'ta optimize et”, “MTF hesapla”, “internette ara” gibi.")
P("Model “şu aracı şu ayarlarla çalıştır” diye bir istek yazar; programı bu isteği "
  "gerçekten çalıştırır ve sonucu modele geri verir. Model sonuca bakıp bir sonraki adıma "
  "karar verir.")
P("Bu şekilde <b>kendi başına birden çok adım atarak bir işi bitiren</b> yapay zekâya "
  "<b>ajan (agent)</b> denir.")
FLOW([("Siz", "hedefi yazarsınız", C4),
      ("Model (beyin)", "ne yapılacağına karar verir", C1),
      ("Program (eller)", "aracı çalıştırır", C2),
      ("Zemax / dosyalar", "işi gerçekten yapar", C3)],
     subtitle="Ajan döngüsü: hedefe ulaşılana kadar model → araç → sonuç → model... "
              "diye tekrar eder.",
     back_label="sonuç modele geri döner, model yeni adıma karar verir")
TABLE([["", "Sohbet (chatbot)", "Ajan (agent)"],
       ["Ne yapar", "Soruya cevap yazar", "Araç kullanarak işi yapar"],
       ["Örnek", "“MTF nedir, anlat.”", "“Bu lensi optimize et, MTF'e bak, raporla.”"],
       ["Kim uygular", "Siz (cevabı okuyup kendiniz yaparsınız)", "Ajan, siz kontrol edersiniz"]],
      [30, 65, 75])
BOX("dikkat", "Ajanlar iş yapabildiği için yanlış iş de yapabilir. Bu yüzden iyi ajanlar "
    "(bizimki dahil) <b>orijinal dosyanın üstüne yazmaz</b>, önemli adımlarda <b>onay ister</b> "
    "ve yaptığı her şeyi <b>kayda geçirir</b>.")
NP()

# ---------------------------------------------------------------- 7
H1("7. MCP: araçlar için ortak priz")
P("<b>MCP</b> (Model Context Protocol), yapay zekâ programlarının araçlara bağlanması için "
  "kullanılan <b>ortak bir standarttır</b>.")
BOX("optik", "Eskiden her cihazın şarj kablosu farklıydı; sonra USB geldi ve tek kablo her "
    "cihaza uydu. MCP de yapay zekânın USB'si gibidir: Bir araç (ör. “Zemax bağlantısı”) bir "
    "kere MCP sunucusu olarak yazılırsa; VS Code eklentisi, OpenCode, Claude Code gibi MCP "
    "destekleyen <b>her programda</b> kullanılabilir.")
H2("Nasıl çalışır?")
BL(["<b>MCP sunucusu:</b> Araçları sunan küçük bir programdır (ör. Jira, veritabanı, dosya "
    "sistemi, ya da ileride Zemax için yazılacak bir MCP sunucusu).",
    "<b>MCP istemcisi:</b> Yapay zekâ programıdır (VS Code eklentisi, OpenCode vb.). Ayar "
    "dosyasına sunucunun adı/adresi yazılır, araçlar otomatik görünür.",
    "Böylece aynı aracı her program için ayrı ayrı yazmak gerekmez."])
BOX("ozet", "Bizim Zemax ajanı şu an kendi içinde araç tanımlıyor. İstenirse aynı araçlar bir "
    "MCP sunucusuna çevrilip OpenCode veya VS Code'dan da kullanılabilir hale getirilebilir.")
NP()

# ---------------------------------------------------------------- 8
H1("8. Skill: yapay zekâya verilen iş talimatı")
P("<b>Skill</b> (beceri), yapay zekâya belli bir işi <b>nasıl yapacağını</b> anlatan, "
  "hazırlanmış bir talimat dosyasıdır. Genelde bir klasördür; içinde bir açıklama dosyası "
  "(çoğunlukla <font face='Mono'>SKILL.md</font>) ve gerekirse yardımcı scriptler, şablonlar "
  "bulunur.")
BOX("optik", "Skill, şirketinizdeki bir <b>prosedür dokümanı / SOP</b> gibidir. Yeni gelen "
    "mühendise “tolerans analizi bizde şöyle yapılır: önce şu, sonra şu, rapor şu formatta” "
    "diye verilen yazılı talimat. Yapay zekâ o işle karşılaşınca ilgili skill'i açıp okur "
    "ve ona göre çalışır.")
H2("Örnek: “Tolerans raporu” skill'i")
CODE("""tolerans-raporu/
  SKILL.md          <- talimat: ne zaman kullanılır, adımlar, rapor formatı
  sablon.docx       <- rapor şablonu
  analiz.py         <- yardımcı script

SKILL.md içeriği (özet):
---
name: tolerans-raporu
description: Zemax Monte Carlo sonuçlarından şirket formatında tolerans raporu hazırlar.
---
1. Klasördeki MC_T*.zmx dosyalarını bul.
2. MTF_Yield_Analysis ile yield hesapla (Nyquist/2 kriteri).
3. En hassas 5 toleransı tabloya koy.
4. sablon.docx formatında, Türkçe rapor yaz.""")
H2("Skill, fine-tuning ve prompt farkı")
TABLE([["", "Prompt", "Skill", "Fine-tuning"],
       ["Ne", "Tek seferlik mesaj", "Tekrar kullanılan yazılı talimat",
        "Modelin kendisini değiştirmek"],
       ["Zorluk", "Çok kolay", "Kolay (bir metin dosyası)", "Zor (veri + GPU)"],
       ["Değiştirmek", "Her seferinde yazılır", "Dosyayı düzenlemek yeter", "Yeniden eğitim"]],
      [28, 42, 50, 50])
BOX("ozet", "Tekrar tekrar aynı şeyi anlatıyorsanız onu bir skill'e yazın. Bu, eğitime "
    "geçmeden önce denenecek en ucuz ve en etkili yoldur.")
NP()

# ---------------------------------------------------------------- 9
H1("9. Plugin (eklenti): hazır paket")
P("<b>Plugin</b> veya Türkçesiyle <b>eklenti</b>, bir programa sonradan takılan ek "
  "parçadır. Bu kelime iki farklı yerde karşınıza çıkar, karıştırmayın:")
H2("a) VS Code eklentisi")
P("VS Code tek başına bir kod editörüdür. Yapay zekâ özelliği, ona <b>eklenti</b> "
  "kurularak gelir: GitHub Copilot, Continue, Cline, Roo Code, Claude Code eklentisi gibi. "
  "Şirket modelini VS Code'da görmeniz de böyle bir eklentinin ayarları sayesindedir "
  "(bir önceki konuşmamızda <font face='Mono'>settings.json</font>'a model eklemeniz).")
H2("b) Yapay zekâ programının plugin'i")
P("Claude Code, OpenCode gibi programlarda plugin; birkaç şeyi <b>tek pakette</b> toplayan "
  "bir paket demektir: birkaç skill + birkaç MCP aracı + özel komutlar + otomatik "
  "kurallar. Bir kişi hazırlar, ekip tek seferde kurar.")
BOX("optik", "Skill tek bir prosedür dokümanıysa, plugin bir <b>“yeni çalışan karşılama "
    "dosyası”</b> gibidir: içinde birkaç prosedür, gerekli programların kısayolları ve "
    "kurallar hepsi bir arada.")
TABLE([["Terim", "Tek cümlede"],
       ["Model", "Düşünen kısım (beyin)."],
       ["Araç (tool)", "Modelin bir işi yapmasını sağlayan tek bir yetenek."],
       ["MCP", "Araçları farklı programlara takmak için ortak standart (priz)."],
       ["Skill", "Bir işin nasıl yapılacağını anlatan yazılı talimat (SOP)."],
       ["Plugin", "Skill + araç + komut + kurallardan oluşan hazır paket."],
       ["Ajan", "Bunların hepsini kullanarak kendi başına adım adım iş yapan yapay zekâ."]],
      [35, 135])
NP()

# ---------------------------------------------------------------- 10
H1("10. Programlar: sohbet, VS Code, terminal")
P("Model bir beyin; onu kullanmak için bir <b>program</b> gerekir. Aynı modeli farklı "
  "programlardan kullanabilirsiniz.")
BOX("optik", "Model = <b>motor</b>, program = <b>araba</b>. Aynı motor farklı arabalara "
    "takılabilir; aynı araba farklı motorlarla çalışabilir. OpenCode bir arabadır; şirketinizin "
    "modeli veya Claude bir motordur.")
TABLE([["Program türü", "Örnekler", "Ne için"],
       ["Sohbet ekranı (web)", "Şirket içi sohbet sitesi, claude.ai, ChatGPT",
        "Soru-cevap, metin yazma, özet. En kolay başlangıç."],
       ["VS Code eklentisi", "GitHub Copilot, Continue, Cline, Roo Code, Claude Code",
        "Kod yazarken yanınızda yardımcı; dosyalarınızı görür."],
       ["Terminal ajanı", "OpenCode, Claude Code, Codex CLI, Aider",
        "Komut satırından çalışan ajan; dosyaları okur, değiştirir, komut çalıştırır."],
       ["Özel program", "Bizim zemax_agent",
        "Tek bir işe (Zemax tasarımı) özel yazılmış ajan."]],
      [38, 62, 70])
H2("Terminal nedir?")
P("Terminal (komut satırı), bilgisayara fareyle tıklamak yerine <b>yazarak komut verdiğiniz</b> "
  "siyah/beyaz penceredir. Windows'ta <i>Komut İstemi</i> (cmd), <i>PowerShell</i> veya "
  "<i>Windows Terminal</i>; VS Code içinde de alttaki <b>Terminal</b> sekmesi. "
  "<font face='Mono'>python -m zemax_agent ...</font> gibi komutları buraya yazarsınız.")
H2("VS Code nedir?")
P("Microsoft'un ücretsiz kod editörüdür. Kendi başına yapay zekâ değildir; yapay zekâ "
  "özelliği eklentilerle gelir. Python ve MATLAB dosyalarını açıp düzenlemek, terminali "
  "kullanmak ve yapay zekâ eklentileriyle çalışmak için tek pencere sağlar.")
NP()

# ---------------------------------------------------------------- 11
H1("11. OpenCode nedir?")
P("<b>OpenCode</b>, <b>açık kaynak</b> (ücretsiz, kodu herkese açık) bir <b>yapay zekâ kodlama "
  "ajanıdır</b>. Yani bir <b>program</b>dır, model değildir. Terminalde çalışır; ayrıca "
  "masaüstü uygulaması ve VS Code ile birlikte kullanım seçenekleri de vardır.")
H2("Neden önemli?")
BL(["<b>Modelden bağımsızdır:</b> Claude, GPT, Gemini gibi bulut modellerle de, "
    "<b>şirketinizin kendi sunucusundaki modellerle</b> de (OpenAI uyumlu adres üzerinden) "
    "çalışabilir. Bu, sizin için en önemli özelliği.",
    "Dosyalarınızı okur, kod yazar/düzeltir, komut çalıştırır (ör. Python scripti).",
    "<b>Skill</b>, <b>plugin</b> ve <b>MCP</b> destekler: Bölüm 7-9'da anlattığımız her şey "
    "OpenCode'da da kullanılabilir.",
    "Ücretsizdir; ödediğiniz şey (varsa) kullandığınız modelin maliyetidir."])
H2("OpenCode, Claude ve Claude Code farkı")
TABLE([["İsim", "Ne", "Benzetme"],
       ["Claude", "Model (Anthropic'in)", "Motor"],
       ["Şirket kataloğundaki modeller", "Model (şirket sunucusunda)", "Motor"],
       ["Claude Code", "Ajan programı (Anthropic'in); Claude modelleriyle çalışır", "Araba"],
       ["OpenCode", "Ajan programı (açık kaynak); birçok modelle çalışır", "Araba"],
       ["Bizim zemax_agent", "Ajan programı; Zemax'a özel", "Özel iş makinesi"]],
      [48, 85, 37])
NP()
H2("OpenCode'u şirket modeline bağlamak (örnek)")
P("OpenCode'un ayar dosyası <font face='Mono'>opencode.json</font>'dır. Şirket modelini "
  "“OpenAI uyumlu sağlayıcı” olarak tanıtırsınız. Aşağıdaki örnek fikir vermek içindir; "
  "kurulu sürümünüzün belgelerine ve BT ekibinizin verdiği adrese göre düzenleyin:")
CODE("""{
  "$schema": "https://opencode.ai/config.json",
  "provider": {
    "sirket": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "Şirket Model Sunucusu",
      "options": {
        "baseURL": "http://model-sunucusu.sirket.local:8000/v1",
        "apiKey": "{env:LLM_API_KEY}"
      },
      "models": {
        "yeni-model-adi": { "name": "Yeni Model" }
      }
    }
  }
}""")
BL(["<font face='Mono'>baseURL</font> ve model adı, VS Code'a eklediğiniz modelle "
    "<b>aynı</b> olmalı.",
    "API anahtarını dosyaya değil ortam değişkenine (LLM_API_KEY) yazın.",
    "Terminalde <font face='Mono'>opencode</font> yazıp başlatın; model listesinden "
    "şirket modelini seçin."])
BOX("dikkat", ["Küçük şirket içi modeller, ajan işlerinde (araç çağırma, çok dosyalı "
    "işler) bazen hatalı adım atabilir. Önce basit işlerle deneyin.",
    "OpenCode'u şirket bilgisayarına kurmadan önce <b>BT / bilgi güvenliği</b> onayı alın. "
    "Bulut modellere bağlanırsa kodunuz dışarı gider; yalnızca şirket modeline bağlayın."])
NP()

# ---------------------------------------------------------------- 12
H1("12. Bizim Zemax projemizde hepsi nereye oturuyor?")
P("Bu terimleri şimdi kendi projemize oturtalım. Daha önce hazırladığımız "
  "<font face='Mono'>zemax_agent</font> programı tam olarak bir <b>ajandır</b>:")
TABLE([["Terim", "Bizim projede karşılığı"],
       ["Model", "Şirket kataloğundaki, VS Code'a eklediğiniz yeni model"],
       ["Program (ajan)", "zemax_agent (Python ile yazıldı)"],
       ["Sistem talimatı", "agent.py içindeki “Sen optik tasarım asistanısın...” metni"],
       ["Araçlar", "get_prescription, set_surface, build_merit_function, optimize, "
                   "analyze_mtf, save_design ..."],
       ["Prompt", "Sizin yazdığınız hedef: “EFL 50 mm olsun, MTF 0.30 üstünde olsun”"],
       ["Mock (deneme modu)", "Zemax'ı açmadan sadece model bağlantısını test eden prova"],
       ["Ajan döngüsü", "Model karar verir → Zemax hesaplar → sonuç modele döner → tekrar"],
       ["Çıktı", "RAPOR.md, MTF grafikleri, ara .zmx dosyaları, konuşma kaydı"]],
      [42, 128])
FLOW([("Siz", "hedef yazarsınız", C4),
      ("Şirket modeli", "karar verir", C1),
      ("zemax_agent", "Python programı", C2),
      ("Zemax", "hesaplar", C3)],
     back_label="MTF, merit, EFL sonuçları modele geri gider")
H2("İleride eklenebilecekler")
BL(["<b>RAG:</b> Eski tasarımlarınızı ve raporlarınızı arşivden bulup modele örnek olarak "
    "vermek.",
    "<b>Skill:</b> “Bizim firmada afokal sistem tasarımı şöyle yapılır” talimatı.",
    "<b>MCP:</b> Zemax araçlarını MCP sunucusu yapıp OpenCode / VS Code'dan da kullanmak.",
    "<b>Fine-tuning:</b> Ajan konuşma kayıtları ve uzman düzeltmeleri birikince, modeli "
    "bunlarla eğitmek."])
NP()

# ---------------------------------------------------------------- 13
H1("13. Güvenlik ve şirket kuralları")
BOX("yasak", ["Gizli tasarım dosyalarını, müşteri bilgisini, şifreleri <b>bulut</b> yapay "
    "zekâ servislerine (internet üzerindeki sohbet siteleri dahil) yapıştırmak.",
    "API anahtarı veya şifreyi ayar dosyalarına yazıp paylaşmak, e-postayla göndermek.",
    "Yapay zekânın verdiği sayıyı kontrol etmeden tasarıma, rapora veya üretime koymak.",
    "BT onayı olmadan şirket bilgisayarına yapay zekâ programı/eklentisi kurmak."])
H2("İyi alışkanlıklar")
BL(["Hassas işlerde <b>şirket içi modeli</b> kullanın; veri ağdan çıkmaz.",
    "Ajanlara her zaman <b>kopya dosya</b> üzerinde çalıştırın (bizim ajan bunu otomatik yapar).",
    "Ajanın yaptığı değişiklikleri <b>Zemax'ta kendiniz açıp</b> kontrol edin.",
    "Yapay zekânın cevabında kaynak veya hesap yoksa “bu nereden geldi?” diye sorun.",
    "Önemli kararları ve tasarım onayını mühendis verir; yapay zekâ öneri sunar."])
NP()

# ---------------------------------------------------------------- 14
H1("14. Nereden başlamalı? Adım adım plan")
TABLE([["Adım", "Ne yapacaksınız", "Neyi öğrenmiş olacaksınız"],
       ["1", "Şirket modeline sohbet ekranından veya VS Code eklentisinden 5-10 optik soru "
             "sorun. Bölüm 4'teki kurallarla aynı soruyu iyi ve kötü yazıp karşılaştırın.",
        "Prompt, modelin güçlü ve zayıf yanları"],
       ["2", "Bir MATLAB scriptinizi modele verip “bu ne yapıyor, satır satır açıkla” deyin; "
             "sonra küçük bir değişiklik isteyin.",
        "Bağlam, kod yardımı, kontrol etme"],
       ["3", "zemax_agent'ı --mock ile bir kere çalıştırın.",
        "Ajan, araç, model bağlantısı"],
       ["4", "Basit bir tasarım dosyasının kopyasıyla gerçek modda çalıştırın; raporu ve "
             "Zemax dosyasını inceleyin.",
        "Ajan döngüsü, sonuçları doğrulama"],
       ["5", "Sık tekrar ettiğiniz bir işi (ör. tolerans raporu) yazılı talimat haline "
             "getirin (skill).",
        "Skill mantığı"],
       ["6", "BT ekibiyle OpenCode ve RAG (tasarım arşivi) seçeneklerini konuşun.",
        "Programlar, RAG, şirket altyapısı"],
       ["7", "Ancak ihtiyaç kalırsa: fine-tuning için örnek veri biriktirmeye başlayın.",
        "Fine-tuning"]],
      [14, 96, 60])
BOX("ozet", "Sıralama önemli: <b>önce iyi soru sormayı</b>, sonra <b>araç/ajan</b> kullanmayı, "
    "sonra <b>skill</b> yazmayı öğrenin. Eğitim (fine-tuning) en son ve en pahalı adımdır.")
NP()

# ---------------------------------------------------------------- 15
H1("15. Sözlük")
gloss = [
    ("Açık kaynak (open source)", "Kodu herkese açık ve genelde ücretsiz yazılım. OpenCode böyle."),
    ("Açık ağırlıklı model", "Model dosyası indirilebilen, kendi sunucunuzda çalıştırılabilen "
     "model (Llama, Qwen, Mistral...)."),
    ("Ajan (agent)", "Araç kullanarak kendi başına adım adım iş yapan yapay zekâ."),
    ("API", "Programların birbiriyle konuşma kapısı. ZOS-API, Zemax'ın API'sidir."),
    ("API anahtarı", "Bir servise bağlanmak için kullanılan şifre. Paylaşılmaz."),
    ("Araç (tool)", "Modelin çağırabildiği tek bir yetenek (ör. “MTF hesapla”)."),
    ("Bağlam (context)", "Modelin o konuşmada gördüğü tüm metin."),
    ("Bağlam penceresi", "Modelin aynı anda görebileceği en fazla metin miktarı."),
    ("Base URL", "Model sunucusunun adresi (ör. http://sunucu:8000/v1)."),
    ("Bulut", "İnternet üzerinden başka bir firmanın sunucusunda çalışan hizmet."),
    ("Embedding", "Metni, anlam benzerliğine göre aranabilir sayılara çevirme. RAG'de kullanılır."),
    ("Fine-tuning", "Hazır modeli kendi örneklerinizle ek eğitime sokmak."),
    ("GPU", "Ekran kartı tipi işlemci; modelleri çalıştırmak ve eğitmek için gerekir."),
    ("Halüsinasyon", "Modelin bilmediği bir şeyi uydurması."),
    ("Inference", "Modeli çalıştırıp cevap almak (eğitimin tersi, kullanım aşaması)."),
    ("LLM", "Large Language Model, büyük dil modeli. Bu kitapçıktaki “model”."),
    ("LoRA", "Modelin tamamı yerine küçük bir eki eğiten ucuz fine-tuning yöntemi."),
    ("MCP", "Araçları yapay zekâ programlarına takmak için ortak standart."),
    ("Mock", "Gerçek sistem yerine kullanılan sahte/deneme parçası (test için)."),
    ("Model", "Yapay zekânın düşünen kısmı; eğitilmiş sayı dosyası."),
    ("OpenAI uyumlu", "Bir model sunucusunun yaygın bir bağlantı biçimini desteklemesi. "
     "Bu sayede aynı program farklı sunuculara bağlanabilir."),
    ("OpenCode", "Açık kaynak, birçok modelle çalışabilen terminal kodlama ajanı."),
    ("Parametre / ağırlık", "Modelin içindeki ayarlanmış sayılar; “7B” = 7 milyar parametre."),
    ("Plugin / eklenti", "Bir programa sonradan eklenen paket (VS Code eklentisi veya "
     "skill+araç paketi)."),
    ("Prompt", "Modele yazdığınız mesaj / istek."),
    ("RAG", "Modelin, cevap vermeden önce ilgili belgeleri bulup onlara bakması."),
    ("Sistem talimatı", "Programın modele en başta verdiği gizli iş tanımı."),
    ("Skill", "Bir işin nasıl yapılacağını anlatan, tekrar kullanılan talimat dosyası."),
    ("Temperature", "Cevapların ne kadar yaratıcı/rastgele olacağını belirleyen ayar."),
    ("Terminal", "Yazarak komut verilen pencere (cmd, PowerShell)."),
    ("Token", "Modelin metni böldüğü küçük parçalar (≈ 3-4 karakter)."),
    ("Vektör veritabanı", "Belgeleri anlamına göre aramaya yarayan veritabanı (RAG için)."),
    ("VS Code", "Microsoft'un ücretsiz kod editörü; yapay zekâ eklentilerle gelir."),
]
TABLE([["Terim", "Anlamı"]] + [[f"<b>{a}</b>", b] for a, b in gloss], [48, 122])


# ------------------------------------------------------------------ sayfa
def on_page(c, doc):
    if doc.page == 1:
        c.setFillColor(ACCENT)
        c.rect(0, A4[1] - 18 * mm, A4[0], 18 * mm, stroke=0, fill=1)
        return
    c.setFont("Sans", 8)
    c.setFillColor(MUTED)
    c.drawString(20 * mm, 12 * mm, "Yapay Zekâya Sade Bir Giriş")
    c.drawRightString(A4[0] - 20 * mm, 12 * mm, str(doc.page))
    c.setStrokeColor(GRID)
    c.line(20 * mm, 16 * mm, A4[0] - 20 * mm, 16 * mm)


out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Yapay_Zeka_Egitimi.pdf")
doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                        topMargin=18 * mm, bottomMargin=22 * mm,
                        title="Yapay Zekâya Sade Bir Giriş", author="")
doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
print(out)
