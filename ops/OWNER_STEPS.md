# خطوات المالك (لا يستطيع أحد غيرك القيام بها)

كل شيء آخر جاهز ومختبر في الفرع `claude/eager-cerf-rgway6`.

1. **مفتاح Brevo**: افتح https://app.brevo.com/settings/keys/api ثم اضغط **Generate a new API key**، واكتب الاسم `yaquen-engines`، ثم **Generate**. انسخ المفتاح واحتفظ به للخطوة 2.
2. **تشغيل الخادم على Render (مجاني)**: افتح https://dashboard.render.com/select-repo?type=blueprint واختر المستودع `Sidougf/yaquen-engines` ثم الفرع `claude/eager-cerf-rgway6`. سيطلب Render قيمة `BREVO_API_KEY`: الصق مفتاح الخطوة 1. اترك `PADDLE_WEBHOOK_SECRET` و`PADDLE_API_KEY` و`GAS_URL` فارغة الآن. اضغط **Apply**. تنجح الخطوة حين يفتح الرابط `https://yaquen-engines.onrender.com/health` ويظهر `"ok":true`. إن أعطاك Render اسما آخر للخدمة فأرسله لي.
3. **عدّاد التجربة (Google Apps Script)**:
   أ. افتح https://sheets.new ثم **Extensions** ثم **Apps Script**.
   ب. احذف ما في المحرر والصق كل محتوى https://github.com/Sidougf/yaquen-engines/blob/claude/eager-cerf-rgway6/gas/Code.gs ثم اضغط **Save**.
   ج. في Render افتح الخدمة ثم **Environment** وانسخ قيمة `GAS_SECRET`.
   د. في Apps Script اضغط **Project Settings** ثم **Add script property**، واكتب الاسم `GAS_SECRET` والصق القيمة، ثم **Save script properties**.
   هـ. اضغط **Deploy** ثم **New deployment** ثم أيقونة الترس ثم **Web app**. اختر **Execute as: Me** و**Who has access: Anyone** ثم **Deploy** ثم **Authorize access**. انسخ رابط **Web app URL**.
   و. في Render افتح **Environment** وضع الرابط في `GAS_URL` ثم **Save Changes**.
4. **Paddle (حساب sandbox التجريبي، وهو منفصل عن الحساب الحقيقي)**: افتح https://sandbox-login.paddle.com ثم **Developer tools** ثم **Notifications** ثم **New destination**:
   - الرابط: `https://yaquen-engines.onrender.com/v1/billing/paddle-webhook`
   - الحدث: `transaction.completed`
   - ثم **Save destination**.
   انسخ **Secret key** وضعه في Render في `PADDLE_WEBHOOK_SECRET`. بعدها افتح **Developer tools** ثم **Authentication** ثم **New API key** واختر صلاحية **Customers: Read**، وضع المفتاح في `PADDLE_API_KEY`. أخيرا أرسل لي **Client-side token** (وهو عام وليس سرا) لأربط أزرار الشراء.
5. **المواقع (Cloudflare Pages، مجانا)**: افتح https://dash.cloudflare.com ثم **Workers & Pages** ثم **Create** ثم **Pages** ثم **Connect to Git**، واختر `Sidougf/yaquen-engines` والفرع `claude/eager-cerf-rgway6`. في **Build command** اكتب `python3 tools/build_sites.py`، وفي **Build output directory** اكتب `sites/_build/pdf`، واسم المشروع `pdf-rtl`، ثم **Save and Deploy**. كرر ذلك ثلاث مرات أخرى:

   | المجلد | اسم المشروع |
   |---|---|
   | `sites/_build/office` | `office-rtl` |
   | `sites/_build/pii` | `pii-shield` |
   | `sites/_build/receipt` | `rtl-receipt` |

   إن رفض Cloudflare أحد الأسماء فأرسل لي الاسم الذي أعطاك إياه.
6. **دمج العمل**: لا يوجد فرع `main` بعد. حين تريد، افتح https://github.com/Sidougf/yaquen-engines/branches وراجع الفرع. الدمج قرارك وحدك.
7. **ثلاثة اختبارات واقعية لا أستطيع إجراءها بنفسي**:
   - لقطة شاشة من Word 2016 لملف DOCX وملف PPTX بعد القلب (أرسلها هنا).
   - طباعة إيصال واحد على طابعة إيصالات حقيقية بعرض 80 ملم.
   - اسم المستودع الذي فيه أداة RTL QA.

لا تضغط في Render على أي خطة مدفوعة (Starter أو Standard): الملف `render.yaml` يختار **Free**.
