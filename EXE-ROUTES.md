# طرق عمل exe مباشر / Routes to a direct .exe

## الحالة دلوقتي / Current status

| الطريقة | الحالة |
|---|---|
| **تجميع يدوي من لينكس** (`exe-crossbuild/`) | ✅ **اتعمل واتجرب تحت Wine 9.0** — دي النسخة الرسمية الحالية |
| `build-exe.bat` على ويندوز (PyInstaller) | ✅ جاهز، محتاج بايثون ونت مرة واحدة على جهاز الويندوز |
| GitHub Actions (`.github/workflows/build-windows-exe.yml`) | 🟡 ملف جاهز، مستني رفع الريبو على GitHub باختيار صاحب المشروع |
| تأكيد على **Windows 7 حقيقي** | ⏳ لسه — أهم خطوة جاية (شوف RELEASE-CHECKLIST.md) |

## ✅ اللي اتعمل فعلًا: تجميع يدوي من لينكس (Manual cross-assembly)

`FrameStudioNative-exe-Win7-x64.zip` — فك الضغط ودوبل كليك على
`FrameStudioNative.exe`. مفيش تثبيت ولا بايثون ولا متصفح.

- Embeddable Python 3.8.10 الرسمي + PyQt5 5.15.9/Qt 5.15.2
  (مقصوص على QtCore/Gui/Widgets) + مكتبات UCRT عشان Win7 من غير تحديثات
- الـexe نفسه لانشر أصلي صغير (7.7 KB) مكتوب بـC
  (`exe-crossbuild/launcher_embed.c`) ومتجمع بـclang/lld
  من لينكس، subsystem 6.0، بيحمّل python38.dll ويشغّل البرنامج
- سكربت التجميع: `exe-crossbuild/assemble_exe.py` (محتاج ملفات
  التحميل في `exe-crossbuild/downloads/` — مش موجودة في الريبو،
  ومتجاهلة في `.gitignore`)
- اتجرب فعليًا تحت Wine 9.0: البرنامج فتح وواجهته العربي ظهرت
  (`docs/exe-wine-screenshot.png`). لسه محتاج تأكيد على Win7 الحقيقي.
- الحجم: مجلد ~55 MB، مضغوط ~24 MB. 64-bit بس حاليًا.
- الترخيص: النسخة فيها PyQt5 (GPL-3.0) وQt (LGPL-3.0) وبايثون (PSF) —
  لازم `LICENSE` و`THIRD_PARTY_NOTICES.md` ونص LGPL يسافروا مع الـzip،
  والمصدر المقابل يكون متاح (شوف THIRD_PARTY_NOTICES.md).

## الطرق التانية مرتبة

1. **build-exe.bat على جهازك** — دوبل كليك على ويندوز، بيبني نسخة
   PyInstaller. شغالة النهاردة بس محتاجة بايثون ونت مرة واحدة.
2. **GitHub Actions** — ملف جاهز في `.github/workflows/build-windows-exe.yml`:
   رنر ويندوز مجاني، Python 3.8.10 + PyInstaller، وينزّل zip جاهز.
   محتاج توصيل GitHub ورفع الريبو بموافقة صاحب المشروع.
   الريبو المحلي جاهز ومتعمل له commit.
3. **Wine + PyInstaller هنا** — apt علّق، فنزّلنا Wine محمول (9.0) واستخدمناه
   للاختبار بدل البناء، لأن التجميع اليدوي نجح أسرع وأنضف.
4. **Manus** — التغليف بتاعه Tauri/WebView2 يعني Windows 10+، مش Win7،
   ومحتاج حساب وكريديت. مش مناسب للبرنامج ده.
5. **pyi-doctor** — بيبني من لينكس بس بنفس نسخة بايثون المضيف (3.9+)
   يعني مش Win7، و64-bit بس.
6. **إعادة كتابة Go 1.20 / C++** — exe مباشر حقيقي من لينكس، بس إعادة
   كتابة كاملة للبرنامج. مش مستاهلة دلوقتي.

## ملحوظات صريحة

- مفيش مفتاح API جوه النسخة. وضع Gemini الأونلاين الاختياري بيستخدم
  مفتاح تدخله إنت بنفسك بس.
- أدوات ffmpeg/whisper اختيارية وتتحط في `tools\` و`models\` —
  مش مضمّنة في الـzip، وتراخيصها موضحة في THIRD_PARTY_NOTICES.md.
- أيقونات الإيموجي ممكن تظهر مربعات على Win7 (خط Tahoma) — الكلمات
  واضحة من غيرها، وده معروف ومتوثق في UI-UX-SIMPLE.md.
- الـexe مش موقّع رقميًا، فـSmartScreen هيحذّر أول مرة
  (More info ← Run anyway) — انشر بصمة SHA-256 مع كل إصدار.
