# Frame Studio Native v1.3.0 — النسخة المحمولة الكاملة / Fully portable

## التحميل / Download
نزّل **`FrameStudio-v1.3.0-win7-x64-portable.zip`** (مش Source code) وملف `SHA256SUMS.txt`.
Download **FrameStudio-v1.3.0-win7-x64-portable.zip** (not Source code) + `SHA256SUMS.txt`.

التحقق / Verify: `certutil -hashfile FrameStudio-v1.3.0-win7-x64-portable.zip SHA256`

## المتطلبات / Requirements
Windows 7 64-bit أو أحدث · رام 2GB · حوالي 200MB بعد فك الضغط. من غير تثبيت ولا تنزيل أدوات.
Windows 7 64-bit+, 2GB RAM, ~200MB extracted. No install, no tool downloads.

## التشغيل / Run
فك الضغط في أي مكان ودوبل كليك `FrameStudio.exe`. إزالة البرنامج = مسح المجلد. إعداداتك في `Data\` (انسخه للنسخة الجديدة؛ ما تبعتهوش لحد).
Extract anywhere, double-click `FrameStudio.exe`. Delete folder = uninstall. Settings in `Data\`.

لو ظهر تحذير SmartScreen: اتأكد من البصمة الأول، ثم More info ← Run anyway. البرنامج مش موقّع رقميًا لسه.
SmartScreen: verify the hash first, then More info → Run anyway. Not code-signed yet.

## الجديد / What's new
- محمول بجد: `FrameStudio.exe` + `App\` + `Data\`، كل الكتابة في Data، ولو المجلد للقراءة بس بيرجع لمكان بديل ويقولك بالعربي.
- FFmpeg/ffplay/ffprobe جوه الحزمة — التشغيل والقص والتصدير من غير تنزيل أي حاجة (انتهت رسالة «نزّل ffplay»).
- فحص ذاتي أول تشغيل «كله جاهز ✔»، شاشة ترحيب عربية، تشخيص في «عن البرنامج»، فحص تحديثات بالرابط بس.
- حفظ ذري للإعدادات مع نسخة احتياطية، مسارات نسبية تعيش بعد نقل المجلد، نسخة واحدة لكل مجلد بيانات.
- Truly portable App/Data layout, bundled FFmpeg tools, first-run self-check, atomic settings, relative paths, single instance.

## مشاكل معروفة / Known issues
- مش موقّع رقميًا: تحذير SmartScreen أول مرة (الشرح فوق).
- السماع الأوفلاين محتاج نموذج Whisper منفصل (مش جوه الحزمة)؛ السماع بـGemini اختياري بمفتاحك.
- تجربة Windows 7 الحقيقية لسه بوابة الإصدار النهائية عند صاحب المشروع.

## ملحوظة أمان / Security disclosure
لدعم Windows 7 المكتبات مجمّدة: Python 3.8.10 (انتهى دعمه 2024)، Qt 5.15.2، وFFmpeg بالإصدار المكتوب في `App\tools\BUILD-INFO.txt`. افتح ملفات من مصادر موثوقة. مفيش تتبع ولا حسابات.
Frozen stack for Win7: Python 3.8.10 (EOL 2024), Qt 5.15.2, FFmpeg per BUILD-INFO.txt. Open trusted files only. No telemetry/accounts.

## مكوّنات خارجية / Third-party
FFmpeg (GPLv3)، Qt/PyQt5 (GPLv3)، Python (PSF) — النصوص والمصادر في `THIRD_PARTY_NOTICES.md` و`App\licenses\`.
