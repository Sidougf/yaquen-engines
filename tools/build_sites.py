"""Build the four static sites (Arabic, French, English) into sites/_build/<engine>/ for Cloudflare Pages.

python3 tools/build_sites.py           (reads sites/config.json: API address, Paddle token and price ids)
Each engine folder is one Cloudflare Pages project: / is Arabic, /fr/ French, /en/ English, plus terms and privacy.
"""

from __future__ import annotations

import html
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "sites" / "src"
OUT = ROOT / "sites" / "_build"
LANGS = {"ar": ("rtl", "العربية", ""), "fr": ("ltr", "Français", "fr/"), "en": ("ltr", "English", "en/")}

COMMON = {
    "ar": {
        "try": "جرّب مجانا", "email": "بريدك الإلكتروني", "send": "أرسل الرمز", "code": "الرمز المكون من 6 أرقام",
        "verify": "تأكيد", "file": "اختر الملف (10 ميغابايت كحد أقصى)", "go": "ابدأ", "prices": "الأسعار",
        "plan": "الخطة", "price": "السعر", "buy": "اشترِ", "terms": "الشروط", "privacy": "الخصوصية",
        "wake": "الخادم المجاني يستيقظ، قد يستغرق ذلك دقيقة واحدة تقريبا…", "not_tested": "ما لم يُختبر بعد",
        "contact": "للشراء راسلنا", "prices_note": "الأسعار بالدولار الأمريكي. الدفع عبر Paddle (البائع المسجل).",
        "home": "الرئيسية",
    },
    "fr": {
        "try": "Essai gratuit", "email": "Votre adresse e-mail", "send": "Recevoir le code", "code": "Code à 6 chiffres",
        "verify": "Valider", "file": "Choisir le fichier (10 Mo maximum)", "go": "Lancer", "prices": "Tarifs",
        "plan": "Formule", "price": "Prix", "buy": "Acheter", "terms": "Conditions", "privacy": "Confidentialité",
        "wake": "Le serveur gratuit se réveille, cela peut prendre environ une minute…", "not_tested": "Pas encore testé",
        "contact": "Pour acheter, écrivez-nous", "prices_note": "Prix en dollars US. Paiement via Paddle (vendeur officiel).",
        "home": "Accueil",
    },
    "en": {
        "try": "Free trial", "email": "Your email", "send": "Send code", "code": "6-digit code", "verify": "Confirm",
        "file": "Choose the file (10 MB at most)", "go": "Start", "prices": "Prices", "plan": "Plan", "price": "Price",
        "buy": "Buy", "terms": "Terms", "privacy": "Privacy", "wake": "The free server is waking up; this can take about a minute…",
        "not_tested": "Not tested yet", "contact": "To buy, email us", "prices_note": "Prices in US dollars. Payment through Paddle (merchant of record).",
        "home": "Home",
    },
}

JS_TEXT = {
    "ar": {"sending": "جارٍ الإرسال…", "code_sent": "أرسلنا رمزا إلى بريدك.", "ready": "جاهز.", "working": "جارٍ العمل…",
           "done": "تم.", "pick": "اختر ملفا أولا.", "left": "بقي لك {left} في التجربة.", "down": "الخادم لا يجيب الآن، حاول بعد قليل.",
           "errors": {"trial_over": "انتهت التجربة المجانية. يمكنك الشراء من قسم الأسعار.", "too_large": "الملف أكبر من 10 ميغابايت.",
                      "bad_code": "الرمز غير صحيح.", "expired": "انتهت صلاحية الرمز، اطلب رمزا جديدا.", "bad_email": "البريد غير صحيح.",
                      "no_text_layer": "هذا الملف صور ممسوحة بلا نص؛ لا نعالجه حاليا.", "trial_too_many_pages": "التجربة حتى 30 صفحة.",
                      "session_expired": "انتهت الجلسة، أدخل بريدك من جديد.", "other": "حدث خطأ"}},
    "fr": {"sending": "Envoi…", "code_sent": "Code envoyé à votre adresse.", "ready": "Prêt.", "working": "Traitement…",
           "done": "Terminé.", "pick": "Choisissez d'abord un fichier.", "left": "Il vous reste {left} essai(s).",
           "down": "Le serveur ne répond pas pour l'instant, réessayez plus tard.",
           "errors": {"trial_over": "Essai terminé. Vous pouvez acheter dans la section Tarifs.", "too_large": "Fichier de plus de 10 Mo.",
                      "bad_code": "Code incorrect.", "expired": "Code expiré, demandez-en un nouveau.", "bad_email": "Adresse incorrecte.",
                      "no_text_layer": "PDF scanné sans texte : non traité pour l'instant.", "trial_too_many_pages": "Essai limité à 30 pages.",
                      "session_expired": "Session expirée, saisissez à nouveau votre adresse.", "other": "Erreur"}},
    "en": {"sending": "Sending…", "code_sent": "We sent a code to your email.", "ready": "Ready.", "working": "Working…",
           "done": "Done.", "pick": "Choose a file first.", "left": "{left} trial use(s) left.", "down": "The server is not answering; try again later.",
           "errors": {"trial_over": "Your free trial is used up. You can buy under Prices.", "too_large": "The file is over 10 MB.",
                      "bad_code": "Wrong code.", "expired": "The code expired; ask for a new one.", "bad_email": "Invalid email.",
                      "no_text_layer": "Scanned PDF without text: not handled yet.", "trial_too_many_pages": "The trial takes up to 30 pages.",
                      "session_expired": "Session expired; enter your email again.", "other": "Something went wrong"}},
}

ENGINES = {
    "office": {
        "accept": ".docx,.pptx,.xlsx",
        "ar": {"name": "RTL Office Mirror", "title": "اقلب مستندات Word وPowerPoint وExcel إلى اليمين بعد الترجمة",
               "lead": "بعد ترجمة ملف إلى العربية أو الفارسية أو الأردية أو العبرية، يضبط المحرك اتجاه الفقرات والجداول والأقسام، ويعكس مواضع الأشكال في الشرائح، ويجعل أوراق Excel من اليمين إلى اليسار، دون تغيير أي كلمة.",
               "points": [("نصك كما هو", "لا نغيّر أي حرف ولا رقم. الفقرات الإنجليزية الخالصة تبقى كما هي."),
                          ("ثلاث صيغ", "DOCX وPPTX وXLSX، بما في ذلك الرؤوس والتذييلات والحواشي والرسوم البيانية."),
                          ("المعادلات محفوظة", "معادلات Word والأرقام والكلمات اللاتينية لا تُقلب.")],
               "trial": "التجربة: 3 ملفات، كل ملف حتى 10 ميغابايت.",
               "nt": "لم نتحقق من الشكل النهائي داخل Microsoft Word نفسه بعد؛ تحققنا آليا ومن خلال LibreOffice."},
        "fr": {"name": "RTL Office Mirror", "title": "Remettez vos fichiers Word, PowerPoint et Excel de droite à gauche après traduction",
               "lead": "Après une traduction vers l'arabe, le persan, l'ourdou ou l'hébreu, le moteur règle le sens des paragraphes, tableaux et sections, inverse la position des formes des diapositives et passe les feuilles Excel en droite à gauche, sans changer un seul mot.",
               "points": [("Votre texte intact", "Aucune lettre ni aucun chiffre modifié. Les paragraphes uniquement en anglais restent tels quels."),
                          ("Trois formats", "DOCX, PPTX et XLSX, y compris en-têtes, pieds de page, notes et graphiques."),
                          ("Formules préservées", "Les équations Word, les nombres et les mots latins ne sont pas inversés.")],
               "trial": "Essai : 3 fichiers de 10 Mo maximum.",
               "nt": "Le rendu final dans Microsoft Word lui-même n'a pas encore été vérifié ; contrôles automatiques et LibreOffice seulement."},
        "en": {"name": "RTL Office Mirror", "title": "Turn Word, PowerPoint and Excel files right to left after translation",
               "lead": "After a translation into Arabic, Persian, Urdu or Hebrew, the engine sets paragraph, table and section direction, mirrors shape positions on slides and makes Excel sheets right to left, without changing a single word.",
               "points": [("Your text untouched", "No letter or digit is changed. English-only paragraphs stay as they are."),
                          ("Three formats", "DOCX, PPTX and XLSX, including headers, footers, notes and charts."),
                          ("Math kept", "Word equations, numbers and Latin words are not reversed.")],
               "trial": "Trial: 3 files, 10 MB each at most.",
               "nt": "The final look inside Microsoft Word itself has not been checked yet; checked by tests and in LibreOffice only."},
        "plans": [("pack", {"ar": "10 ملفات", "fr": "10 fichiers", "en": "10 files"}, "9 USD"),
                  ("monthly", {"ar": "100 ملف شهريا", "fr": "100 fichiers par mois", "en": "100 files a month"}, "29 USD")],
    },
    "pdf": {
        "accept": ".pdf",
        "ar": {"name": "PDF-RTL Access", "title": "اجعل ملفات PDF العربية والعبرية قابلة للوصول",
               "lead": "يعيد المحرك بناء وسوم الهيكل وترتيب القراءة من اليمين إلى اليسار، ويضبط اللغة، ويصلح النص الذي يُنسخ معكوسا، ويضع خانات للنص البديل للصور، ثم يتحقق من معيار PDF/UA. ويصدّر أيضا DOCX وEPUB قابلين للوصول.",
               "points": [("نص يُنسخ صحيحا", "قارئ الشاشة والنسخ يحصلان على الكلمات بترتيبها الصحيح."),
                          ("PDF/UA", "نتحقق من النتيجة بأداة veraPDF المفتوحة المصدر."),
                          ("ثلاث مخرجات", "PDF مُصلح، وDOCX، وEPUB 3.")],
               "trial": "التجربة: 3 ملفات، كل ملف حتى 10 ميغابايت و30 صفحة.",
               "nt": "ملفات PDF الممسوحة ضوئيا (صور بلا نص) لا نعالجها حاليا. لم نختبر النتيجة بعد مع قارئ شاشة حقيقي (NVDA أو JAWS)."},
        "fr": {"name": "PDF-RTL Access", "title": "Rendez accessibles vos PDF en arabe et en hébreu",
               "lead": "Le moteur reconstruit les balises de structure et l'ordre de lecture de droite à gauche, fixe la langue, corrige le texte qui se copie à l'envers, prévoit le texte alternatif des images et vérifie PDF/UA. Il exporte aussi un DOCX et un EPUB accessibles.",
               "points": [("Texte copié correctement", "Lecteurs d'écran et copier-coller reçoivent les mots dans le bon ordre."),
                          ("PDF/UA", "Résultat vérifié avec l'outil libre veraPDF."),
                          ("Trois sorties", "PDF réparé, DOCX et EPUB 3.")],
               "trial": "Essai : 3 fichiers, 10 Mo et 30 pages maximum chacun.",
               "nt": "Les PDF scannés (images sans texte) ne sont pas traités. Pas encore testé avec un vrai lecteur d'écran (NVDA, JAWS)."},
        "en": {"name": "PDF-RTL Access", "title": "Make Arabic and Hebrew PDFs accessible",
               "lead": "The engine rebuilds structure tags and right-to-left reading order, sets the language, fixes text that copies out reversed, adds alt-text slots for images and checks PDF/UA. It also exports accessible DOCX and EPUB.",
               "points": [("Text copies correctly", "Screen readers and copy-paste get the words in the right order."),
                          ("PDF/UA", "Results checked with the open-source veraPDF validator."),
                          ("Three outputs", "Repaired PDF, DOCX and EPUB 3.")],
               "trial": "Trial: 3 files, each at most 10 MB and 30 pages.",
               "nt": "Scanned PDFs (images without text) are not handled. Not yet tested with a real screen reader (NVDA, JAWS)."},
        "plans": [("pack", {"ar": "500 صفحة", "fr": "500 pages", "en": "500 pages"}, "49 USD"),
                  ("monthly", {"ar": "API بعلامتك: 5000 صفحة شهريا", "fr": "API en marque blanche : 5 000 pages/mois", "en": "White-label API: 5,000 pages a month"}, "199 USD")],
    },
    "pii": {
        "accept": ".docx,.pdf,.pptx,.xlsx,.txt",
        "ar": {"name": "Maghreb PII Shield", "title": "أخفِ البيانات الشخصية قبل أن تصل إلى نموذج الذكاء الاصطناعي",
               "lead": "يجد المحرك الأسماء والهواتف وأرقام IBAN (مع التحقق من رقم الضبط) وأرقام التعريف والجوازات والعناوين والبريد في النصوص العربية والفرنسية والمختلطة، ويستبدلها برموز قابلة للاسترجاع.",
               "points": [("رموز قابلة للعكس", "‏[PHONE_1] يعود إلى الرقم الأصلي بعد رد النموذج."),
                          ("الجزائر والمغرب وتونس والخليج", "صيغ موثّقة فقط، دون تخمين."),
                          ("على خوادمك", "نسخة Docker تعمل داخل مؤسستك دون إرسال أي بيانات.")],
               "trial": "التجربة: 50 طلبا في اليوم.",
               "nt": "لا يوجد كاشف كامل: راجع النتيجة قبل الإرسال في الحالات الحساسة."},
        "fr": {"name": "Maghreb PII Shield", "title": "Masquez les données personnelles avant qu'elles n'atteignent l'IA",
               "lead": "Le moteur repère noms, téléphones, IBAN (clé vérifiée), numéros d'identité et de passeport, adresses et e-mails dans les textes arabes, français et mixtes, et les remplace par des jetons réversibles.",
               "points": [("Jetons réversibles", "[PHONE_1] redevient le vrai numéro après la réponse du modèle."),
                          ("Algérie, Maroc, Tunisie, Golfe", "Formats documentés uniquement, rien d'inventé."),
                          ("Sur vos serveurs", "Une image Docker tourne chez vous sans rien envoyer.")],
               "trial": "Essai : 50 requêtes par jour.",
               "nt": "Aucun détecteur n'est parfait : relisez le résultat pour les cas sensibles."},
        "en": {"name": "Maghreb PII Shield", "title": "Mask personal data before it reaches an AI model",
               "lead": "The engine finds names, phones, IBANs (checksum verified), ID and passport numbers, addresses and emails in Arabic, French and mixed text, and replaces them with reversible tokens.",
               "points": [("Reversible tokens", "[PHONE_1] turns back into the real number after the model answers."),
                          ("Algeria, Morocco, Tunisia, Gulf", "Documented formats only, nothing guessed."),
                          ("On your servers", "A Docker image runs inside your organisation and sends nothing out.")],
               "trial": "Trial: 50 requests a day.",
               "nt": "No detector is perfect: review the result before sending in sensitive cases."},
        "plans": [("monthly", {"ar": "سحابي: 20000 طلب شهريا", "fr": "Cloud : 20 000 requêtes/mois", "en": "Cloud: 20,000 requests a month"}, "39 USD"),
                  ("yearly", {"ar": "Docker داخل مؤسستك، سنويا", "fr": "Docker sur site, par an", "en": "On-premise Docker, per year"}, "1,500 USD")],
    },
    "receipt": {
        "accept": "",
        "ar": {"name": "RTL Receipt SDK", "title": "العربية والفارسية والأردية والعبرية على طابعات الإيصالات",
               "lead": "تشكيل صحيح للحروف واتجاه سليم للأسطر المختلطة والأرقام، ثم صورة ESC/POS أو ملصق ZPL أو نص بصفحة CP864، مع قالب إيصال ثنائي اللغة ورمز QR بصيغة ZATCA. مكتبات JavaScript وPython وDart (Flutter).",
               "points": [("حروف متصلة", "تشكيل HarfBuzz وخوارزمية الاتجاه الثنائي حسب معيار Unicode."),
                          ("80 و58 ملم", "576 أو 384 نقطة، وطابعات الملصقات ZPL."),
                          ("يعمل دون اتصال", "بعد التفعيل يُتحقق من الترخيص على الجهاز.")],
               "trial": "التجربة: 30 إيصالا في اليوم، وكل إيصال ينتهي بسطر TRIAL.",
               "nt": "لم نطبع بعد على طابعة حقيقية؛ اختبرنا بمحاكي ESC/POS وZPL. رمز QR يتبع صيغة ZATCA للمرحلة الأولى (TLV)، لا التوقيع الكامل للمرحلة الثانية."},
        "fr": {"name": "RTL Receipt SDK", "title": "L'arabe, le persan, l'ourdou et l'hébreu sur les imprimantes de tickets",
               "lead": "Lettres liées, sens correct des lignes mixtes et des chiffres, puis image ESC/POS, étiquette ZPL ou texte en page de codes CP864, avec un modèle de ticket bilingue et un QR au format ZATCA. Bibliothèques JavaScript, Python et Dart (Flutter).",
               "points": [("Lettres liées", "Mise en forme HarfBuzz et algorithme bidirectionnel Unicode."),
                          ("80 et 58 mm", "576 ou 384 points, et imprimantes d'étiquettes ZPL."),
                          ("Hors ligne", "Après activation, la licence se vérifie sur l'appareil.")],
               "trial": "Essai : 30 tickets par jour, chaque ticket finit par une ligne TRIAL.",
               "nt": "Pas encore imprimé sur une vraie imprimante ; testé avec un émulateur ESC/POS et ZPL. Le QR suit le format ZATCA phase 1 (TLV), pas la signature complète de la phase 2."},
        "en": {"name": "RTL Receipt SDK", "title": "Arabic, Persian, Urdu and Hebrew on receipt printers",
               "lead": "Joined letters, correct direction for mixed lines and numbers, then an ESC/POS image, a ZPL label or CP864 code-page text, with a bilingual receipt template and a ZATCA-format QR. JavaScript, Python and Dart (Flutter) libraries.",
               "points": [("Joined letters", "HarfBuzz shaping and the Unicode bidirectional algorithm."),
                          ("80 and 58 mm", "576 or 384 dots, plus ZPL label printers."),
                          ("Works offline", "After activation the licence is checked on the device.")],
               "trial": "Trial: 30 receipts a day; each ends with one TRIAL line.",
               "nt": "Not yet printed on a real printer; tested with an ESC/POS and ZPL emulator. The QR follows ZATCA phase 1 (TLV), not the full phase 2 signature."},
        "plans": [("yearly", {"ar": "تطبيق واحد، سنويا", "fr": "Une application, par an", "en": "One app, per year"}, "149 USD"),
                  ("yearly_business", {"ar": "تطبيقات بلا حد، سنويا", "fr": "Applications illimitées, par an", "en": "Unlimited apps, per year"}, "599 USD")],
    },
}

USE_FORM = {
    "pdf": lambda c: f'<label for="file">{c["file"]}</label><input id="file" type="file" accept=".pdf" required>'
                     f'<label for="output">PDF / DOCX / EPUB</label><select id="output"><option>pdf</option><option>docx</option><option>epub</option></select>',
    "office": lambda c: f'<label for="file">{c["file"]}</label><input id="file" type="file" accept=".docx,.pptx,.xlsx" required>',
    "pii": lambda c: f'<label for="text">Texte / النص / Text</label><textarea id="text"></textarea>'
                     f'<label for="file">{c["file"]}</label><input id="file" type="file" accept=".docx,.pdf,.pptx,.xlsx,.txt">'
                     '<pre id="result" class="out hidden" aria-live="polite"></pre>',
    "receipt": lambda c: '<label for="text">Lines (label | value)</label><textarea id="text">متجر الأمل\nقهوة | 12.00\nכריך | 25 ₪</textarea>'
                         '<label for="width">mm</label><select id="width"><option value="576">80</option><option value="384">58</option></select>'
                         '<img id="preview" class="hidden" alt="receipt preview">',
}

TERMS = {
    "ar": ("الشروط", ["الخدمة تعالج ملفاتك في الذاكرة ثم تحذفها؛ لا نخزن المستندات ولا نسجل محتواها.",
                      "التجربة المجانية محدودة لكل بريد ولكل جهاز كما هو مذكور في صفحة كل محرك.",
                      "الدفع عبر Paddle، وهو البائع المسجل ويتولى الضرائب والفواتير والاسترداد.",
                      "تُقدَّم النتائج كما هي؛ راجعها قبل نشرها، خاصة المستندات الرسمية.",
                      "لا يجوز استعمال الخدمة لمحتوى مخالف للقانون أو لأي محتوى ديني."]),
    "fr": ("Conditions", ["Le service traite vos fichiers en mémoire puis les efface ; nous ne stockons ni ne journalisons leur contenu.",
                          "L'essai gratuit est limité par adresse e-mail et par appareil, comme indiqué sur chaque page.",
                          "Le paiement passe par Paddle, vendeur officiel, qui gère taxes, factures et remboursements.",
                          "Les résultats sont fournis en l'état ; relisez-les avant publication, surtout les documents officiels.",
                          "Le service ne doit pas être utilisé pour un contenu illégal ni pour un contenu religieux."]),
    "en": ("Terms", ["The service processes your files in memory and then discards them; we neither store nor log their content.",
                     "The free trial is limited per email and per device, as stated on each engine page.",
                     "Payment goes through Paddle, the merchant of record, which handles tax, invoices and refunds.",
                     "Results are provided as is; review them before publishing, especially official documents.",
                     "The service must not be used for unlawful content or for religious content."]),
}
PRIVACY = {
    "ar": ("الخصوصية", ["نحتفظ فقط ببصمة مشفرة لبريدك وجهازك لعدّ التجربة، لا ببريدك نفسه.",
                        "نرسل الرمز عبر Brevo. لا ملفات تعريف ارتباط للتتبع ولا إعلانات.",
                        "سجلات الخادم تحتوي الوقت والمسار والحالة والحجم فقط."]),
    "fr": ("Confidentialité", ["Nous ne gardons qu'une empreinte chiffrée de votre e-mail et de votre appareil pour compter l'essai.",
                               "Le code est envoyé par Brevo. Aucun cookie de suivi, aucune publicité.",
                               "Les journaux du serveur ne contiennent que l'heure, le chemin, le statut et la taille."]),
    "en": ("Privacy", ["We keep only a keyed hash of your email and device to count the trial, not the email itself.",
                       "The code is sent through Brevo. No tracking cookies, no ads.",
                       "Server logs hold only time, path, status and size."]),
}


def page(engine: str, lang: str, cfg: dict, body: str, title: str, current: str) -> str:
    d, _, prefix = LANGS[lang]
    up = "../" if prefix else ""
    nav = " ".join(f'<a href="{up}{LANGS[lg][2]}"{" aria-current=\"page\"" if lg == lang and current == "home" else ""} lang="{lg}">{LANGS[lg][1]}</a>'
                   for lg in LANGS)
    c = COMMON[lang]
    e = ENGINES[engine][lang]
    paddle = ""
    if cfg.get("paddle_client_token"):
        paddle = ('<script src="https://cdn.paddle.com/paddle/v2/paddle.js"></script><script>'
                  f'Paddle.Environment.set({json.dumps(cfg.get("paddle_environment", "sandbox"))});'
                  f'Paddle.Initialize({{token:{json.dumps(cfg["paddle_client_token"])}}});</script>')
    return f"""<!doctype html>
<html lang="{lang}" dir="{d}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(e['title'])}">
<link rel="stylesheet" href="{up}style.css">
{''.join(f'<link rel="alternate" hreflang="{lg}" href="{up}{LANGS[lg][2]}">' for lg in LANGS)}
<script>window.YQ_CONFIG={json.dumps({"api_url": cfg["api_url"]})};window.YQ_TEXT={json.dumps(JS_TEXT[lang], ensure_ascii=False)};</script>
<script src="{up}app.js" defer></script>
{paddle}
</head>
<body data-engine="{engine}">
<a class="skip" href="#main">{ {"ar": "تخطَّ إلى المحتوى", "fr": "Aller au contenu", "en": "Skip to content"}[lang] }</a>
<header><div class="wrap"><a class="brand" href="{up}{prefix}">{html.escape(e['name'])}</a><nav aria-label="language">{nav}</nav></div></header>
<main id="main" class="wrap">
{body}
</main>
<footer><div class="wrap"><a href="{up}{prefix}terms.html">{c['terms']}</a><a href="{up}{prefix}privacy.html">{c['privacy']}</a><span>Yaquen</span></div></footer>
</body>
</html>
"""


def home(engine: str, lang: str, cfg: dict) -> str:
    c, e, spec = COMMON[lang], ENGINES[engine][lang], ENGINES[engine]
    cards = "".join(f'<div class="card"><h3>{html.escape(h)}</h3><p>{html.escape(t)}</p></div>' for h, t in e["points"])
    rows = []
    for key, label, price in spec["plans"]:
        pid = cfg.get("prices", {}).get(engine, {}).get(key, "")
        plan = "yearly" if key.startswith("yearly") else key
        if pid and cfg.get("paddle_client_token"):
            btn = (f'<button type="button" onclick=\'Paddle.Checkout.open({{items:[{{priceId:{json.dumps(pid)},quantity:1}}],'
                   f'customData:{{engine:{json.dumps(engine)},plan:{json.dumps(plan)}}}}})\'>{c["buy"]}</button>')
        elif cfg.get("contact_email"):
            btn = f'<a class="btn" href="mailto:{html.escape(cfg["contact_email"])}">{c["contact"]}</a>'
        else:
            btn = ""
        rows.append(f"<tr><td>{html.escape(label[lang])}</td><td>{price}</td><td>{btn}</td></tr>")
    body = f"""
<section class="hero"><h1>{html.escape(e['title'])}</h1><p>{html.escape(e['lead'])}</p></section>
<section class="grid" aria-label="features">{cards}</section>
<section class="try" aria-labelledby="try-h">
<h2 id="try-h">{c['try']}</h2>
<p class="note">{html.escape(e['trial'])}</p>
<div id="wake" class="wake hidden" role="status">{c['wake']}</div>
<form id="step-email"><label for="email">{c['email']}</label><input id="email" type="email" autocomplete="email" required><button type="submit">{c['send']}</button></form>
<form id="step-code" class="hidden"><label for="code">{c['code']}</label><input id="code" type="text" inputmode="numeric" pattern="[0-9]{{6}}" autocomplete="one-time-code" required><button type="submit">{c['verify']}</button></form>
<form id="step-use" class="hidden">{USE_FORM[engine](c)}<button type="submit">{c['go']}</button></form>
<p id="status" class="status" role="status" aria-live="polite"></p>
</section>
<section class="prices" aria-labelledby="p-h"><h2 id="p-h">{c['prices']}</h2>
<table><thead><tr><th>{c['plan']}</th><th>{c['price']}</th><th></th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<p class="note">{c['prices_note']}</p></section>
<section><h2>{c['not_tested']}</h2><p>{html.escape(e['nt'])}</p></section>
"""
    return page(engine, lang, cfg, body, f"{e['name']}: {e['title']}", "home")


def simple(engine: str, lang: str, cfg: dict, data: dict) -> str:
    title, items = data[lang]
    body = f'<section class="hero"><h1>{html.escape(title)}</h1></section><ol>' + "".join(f"<li>{html.escape(i)}</li>" for i in items) + "</ol>"
    return page(engine, lang, cfg, body, title, "other")


HEADERS = """/*
  Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.paddle.com; connect-src 'self' {api} https://*.paddle.com; frame-src https://*.paddle.com; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; base-uri 'none'; form-action 'self'
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  Permissions-Policy: camera=(), microphone=(), geolocation=()
"""


def main() -> None:
    cfg = json.loads((ROOT / "sites" / "config.json").read_text())
    if OUT.exists():
        shutil.rmtree(OUT)
    for engine in ENGINES:
        base = OUT / engine
        for lang, (_d, _n, prefix) in LANGS.items():
            dst = base / prefix
            dst.mkdir(parents=True, exist_ok=True)
            (dst / "index.html").write_text(home(engine, lang, cfg), encoding="utf-8")
            (dst / "terms.html").write_text(simple(engine, lang, cfg, TERMS), encoding="utf-8")
            (dst / "privacy.html").write_text(simple(engine, lang, cfg, PRIVACY), encoding="utf-8")
        shutil.copy(SRC / "style.css", base / "style.css")
        shutil.copy(SRC / "app.js", base / "app.js")
        (base / "_headers").write_text(HEADERS.replace("{api}", cfg["api_url"]), encoding="utf-8")
    print(f"built {len(ENGINES)} sites x {len(LANGS)} languages into {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
