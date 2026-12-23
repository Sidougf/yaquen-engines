# خطوات المالك: إطلاق Office Mirror وحده، مجانا

لا دفع ولا بطاقة ولا نطاق جديد. لا تبدأ بـPaddle الآن. إن اختلفت صفحة عما هو مكتوب، أرسل لي لقطة شاشة.

1. **إثبات Word أولا**: نزّل https://github.com/Sidougf/yaquen-engines/raw/claude/eager-cerf-rgway6/ops/samples/after.docx وhttps://github.com/Sidougf/yaquen-engines/raw/claude/eager-cerf-rgway6/ops/samples/after.pptx وافتحهما في Word وPowerPoint 2016، وأرسل لي لقطة شاشة لكل ملف. لا تكمل قبل أن أؤكد لك أنهما سليمان.
2. **الدمج**: لا يوجد فرع `main` بعد. افتح https://github.com/Sidougf/yaquen-engines/branches ثم **New branch**، الاسم `main`، والمصدر `claude/eager-cerf-rgway6`، ثم **Create new branch**.
3. **مفتاح البريد**: افتح https://resend.com/api-keys ثم **Create API Key**، الاسم `yaquen-engines`، الصلاحية **Sending access**، ثم **Add**. احتفظ بالمفتاح للخطوة 5.
4. **عدّاد التجربة**:
   أ. افتح https://sheets.new ثم **Extensions** ثم **Apps Script**.
   ب. احذف ما في المحرر، والصق كل محتوى https://github.com/Sidougf/yaquen-engines/blob/main/gas/Code.gs ثم اضغط أيقونة الحفظ.
   ج. من قائمة الدوال في الأعلى اختر **setup** ثم **Run** ووافق على الإذن. يظهر في الأسفل سطر `GAS_SECRET = ...`: احتفظ به للخطوة 5 ولا ترسله لأحد.
   د. اضغط **Deploy** ثم **New deployment** ثم الترس ثم **Web app**. اختر **Execute as: Me** و**Who has access: Anyone** ثم **Deploy**. انسخ رابط **Web app** الذي ينتهي بـ`/exec`.
5. **الخادم**: افتح https://dashboard.render.com/select-repo?type=blueprint واختر `Sidougf/yaquen-engines` والفرع `main`. الصق:
   - `RESEND_API_KEY`: من الخطوة 3.
   - `GAS_SECRET` و`GAS_URL`: من الخطوة 4.
   - اترك خانات `PADDLE` فارغة.
   اضغط **Apply**. لا تختر أي خطة مدفوعة. نجحت إذا فتح https://yaquen-engines.onrender.com/health وظهر `"ok":true`. إن أعطاك Render رابطا آخر فأرسله لي.
6. **الموقع**: افتح https://dash.cloudflare.com ثم **Workers & Pages** ثم **Create** ثم **Pages** ثم **Connect to Git**، واختر المستودع والفرع نفسيهما.
   - اسم المشروع: `office-rtl`
   - **Build command**: `python3 tools/build_sites.py`
   - **Build output directory**: `sites/_build/office`
   ثم **Save and Deploy**. بعدها **Custom domains** ثم **Set up a custom domain** واكتب `office.getyaquen.com`.
7. **جرّب بنفسك**: افتح https://office.getyaquen.com وارفع ملفا مترجما بلا بيانات شخصية، وأخبرني إن وصل الرمز ونزل الملف.
