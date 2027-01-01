# Frame Studio Native — استوديو الترجمة

**برنامج ترجمة عربي بسيط يشتغل على جهازك نفسه، من غير نت ومن غير متصفح.**
افتح فيديو، دوس «اسمع واكتب» فيكتب لك الترجمة، عدّلها، وصدّرها — في ٣ خطوات:

**١ 🎬 افتح فيديو ← ٢ 🎙️ اسمع واكتب ← ٣ 💾 صدّر**

مصمم مخصوص للأجهزة القديمة: **Windows 7 (64-bit) و2GB رام** يكفّوه.
الواجهة عربي (RTL) بخط كبير وكلمات واضحة، والأدوات المتقدمة مطوية ورا
«أدوات أكثر» عشان الشاشة تفضل هادية. مفيش حساب، مفيش تتبّع، ومفيش
مفتاح API جوه البرنامج.

> English summary is [below](#english). ترخيص البرنامج GPL-3.0-or-later —
> شوف [الترخيص](#الترخيص--license) و[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

![واجهة PyQt5 العربية](docs/native-qt-screenshot.png)

| الـexe شغال تحت Wine (اختبار) | الواجهة الاحتياطية الخفيفة (Tk) |
|---|---|
| ![الـexe تحت Wine](docs/exe-wine-screenshot.png) | ![واجهة Tk](docs/native-screenshot.png) |

صور تصميم الواجهة البسيطة (mockups) في [`ui-mockups/`](ui-mockups/)،
وصور الجولة التعريفية (tour) هتتضاف هنا لما تجهز.

## المميزات

- **٣ خطوات بس** على الشاشة، والزرار الكبير دايمًا هو «الخطوة الجاية».
- **اسحب وافلت** الفيديو أو ملف الترجمة على النافذة، أو افتحه بالزرار.
- **🎙️ اسمع واكتب**: ترجمة تلقائية من صوت الفيديو
  - **أوفلاين بالكامل** بـ whisper.cpp أو Vosk (اختياري، بيتركّب مرة واحدة)، أو
  - **أونلاين اختياري وواضح** بـ Gemini وبمفتاحك إنت بس، وبموافقتك قبل الإرسال.
- **تحرير ترجمة** SRT / VTT / ASS / TXT: تعديل، إضافة، حذف، قسم، دمج،
  إزاحة توقيت، بحث واستبدال، تراجع (Ctrl+Z)، وحفظ تلقائي للمشروع.
- **توقيت أذكى**: موجة صوتية، اقتراح صمت، و🎯 تحسين التوقيت
  (بيظبط التوقيتات بس، النص ما بيتغيرش).
- **قص وتصدير**: قطوع I/O، الاحتفاظ بالمحدد فقط، تصدير فيديو مقصوص
  خفيف 480p، حرق الترجمة على الفيديو، وترجمة بتوقيتات مضبوطة على القطع
  (القص/التصدير محتاجين ffmpeg الاختياري — تحت).
- **خفيف وصادق**: شارة «يشتغل من غير نت»، وكل حاجة أونلاين مكتوب عليها
  «أونلاين» على الزرار نفسه، مش في الحروف الصغيرة.

## التشغيل السريع

### ١) نسخة الـexe الجاهزة (الأسهل، من غير تثبيت)

1. نزّل `FrameStudio-Setup-x64.exe` من صفحة الإصدارات (Releases) — أو `FrameStudio-Portable-x64.zip` من غير تثبيت
   لما تتاح، أو خده من اللي بناه لك.
2. فك الضغط في أي مكان (سطح المكتب مثلًا).
3. دوس مرتين على **`FrameStudioNative.exe`**.

مفيش تثبيت، مفيش بايثون، مفيش متصفح. **خلي كل الملفات في نفس المجلد
مع بعض — ما تنقلش الـexe لوحده**، لأنه بيحتاج ملفاته اللي جنبه.
الحجم حوالي ٥٥MB بعد فك الضغط (~٢٤MB مضغوط)، و64-bit بس حاليًا.
النسخة دي اتجربت تحت Wine، ولسه مستنية تأكيد على Windows 7 حقيقي —
لو جربتها على Win7، بلاغك (نجحت/وقفت فين + سكرين شوت) بيفرق جدًا.

### ٢) من المصدر على ويندوز

1. ثبّت **Python 3.8.10** من python.org (علّم على `py launcher` و`tcl/tk`).
   دي آخر نسخة بايثون بتدعم Windows 7.
2. للواجهة العربية الكاملة (PyQt5) شغّل مرة واحدة:
   `py -3.8 -m pip install -r requirements-windows.txt`
   (من غيرها البرنامج بيفتح بواجهة Tkinter الخفيفة الاحتياطية.)
3. دوس مرتين على **FrameStudioNative.bat**، أو شغّل `py -3.8 main.py [فيديو]`.

### ٣) بناء exe بنفسك

- **على ويندوز**: دوس مرتين على **build-exe.bat** (محتاج نت مرة واحدة
  لتحميل PyQt5/PyInstaller) وهيطلع
  `dist\FrameStudioNative\FrameStudioNative.exe` — مجلد واحد تنسخه وتشغله.
- **من لينكس (تجميع يدوي)**: `exe-crossbuild/assemble_exe.py` بيجمّع
  نسخة Win7 x64 من بايثون المدمج (embeddable) + PyQt5 مقصوص +
  لانشر C صغير. دي طريقة المطوّر؛ محتاجة ملفات التحميل اللي مش في الريبو.
  التفاصيل وحالة كل الطرق في [EXE-ROUTES.md](EXE-ROUTES.md).

## 🎙️ اسمع واكتب — المحركات والخصوصية

| المحرك | نت؟ | محتاج إيه؟ | ملحوظة |
|---|---|---|---|
| **whisper.cpp** | ❌ أوفلاين | `tools\whisper-cli.exe` + نموذج `models\ggml-*.bin` + ffmpeg | الأفضل للعربي غالبًا |
| **Vosk** | ❌ أوفلاين | مكتبة مضمّنة في النسخة المحمولة + نموذج عربي `Data\models\vosk*` (318MB، مرة واحدة) | مسودة سريعة أوفلاين |
| **Gemini** | ✅ أونلاين | مفتاحك الخاص + ffmpeg | اختياري وواضح، بموافقتك بس |

**الخصوصية بصراحة:**

- التحرير والتصدير والمحركات الأوفلاين **ما بيبعتوش أي حاجة لأي حتة**.
  الصوت بيتحوّل ويتعالج على جهازك وبس.
- وضع Gemini هو الاستثناء الوحيد: لو اخترته ووافقت، مقاطع الصوت
  بتتبعت لجوجل عشان تتكتب، وبمفتاحك إنت (مفيش مفتاح مضمّن في البرنامج).
  المفتاح بيتحفظ محليًا عندك في `Data\config.json` مشفّرًا بـDPAPI
  على ويندوز (مرتبط بحسابك على الجهاز ده) — ومع كده ما تشاركش
  مجلد `Data` مع أي حد.
- البرنامج ما فيهوش حسابات ولا تحليلات ولا تتبّع.

## أدوات اختيارية (مش لازم للتحرير)

حطها في مجلد `tools\` و`models\` جنب البرنامج/الـexe. من غيرها تحرير
وحفظ الترجمة شغال أوفلاين عادي، والبرنامج بيقولك بوضوح إيه اللي محتاجها.

- **ffmpeg.exe + ffplay.exe** (وffprobe اختياري) في `tools\` — معاينة
  وتشغيل الفيديو، الموجة الصوتية، استخراج الصوت للسماع، القص والتصدير
  وحرق الترجمة. نزّل نسخة ويندوز ثابتة من gyan.dev أو BtbN؛
  **لـWin7 اختار نسخة قديمة متوافقة** (زي 4.4 / 5.1) لأن النسخ الجديدة
  ممكن تطلب ويندوز أحدث. الحجم بيختلف حسب النسخة (الـessential أصغر).
- **whisper-cli.exe** (من مشروع whisper.cpp) في `tools\` + نموذج
  `ggml-*.bin` في `models\`: ‏tiny حوالي 75MB، وbase حوالي 140MB
  (أحسن للعربي)، وsmall حوالي 460MB (أدق وأبطأ على الأجهزة القديمة).
  على 2GB رام ابدأ بـ tiny أو base.
- **Vosk**: المكتبة مضمّنة في النسخة المحمولة (`App\tools\vosk`)؛
  النموذج العربي المصري ar-mgb2 حجمه 318MB بيتنزّل مرة واحدة من
  «اسمع واكتب» في `Data\models` أو يُستورد. من المصدر: `pip install
  vosk` كمان شغال (البرنامج بيدوّر في حزمة pip).

## اختصارات لوحة المفاتيح

| الزرار | بيعمل إيه | الزرار | بيعمل إيه |
|---|---|---|---|
| Space | شغّل / وقّف | Ctrl+Z | تراجع |
| ← / → | ٥ ثواني ورا / قدام | Ctrl+O | افتح فيديو |
| ↑ / ↓ | السطر اللي قبله / بعده | Ctrl+S | احفظ الترجمة |
| Enter (في التحرير) | طبّق التعديل | Esc | اقفل / إلغاء |
| I / O | بداية / نهاية قطع | Ctrl+E | صدّر |

## أسئلة ومشاكل شائعة

- **«Windows protected your PC» / SmartScreen؟** الـexe مش موقّع رقميًا
  (التوقيع بفلوس)، فويندوز بيحذّر من أي برنامج جديد. دوس
  **More info ← Run anyway** لو واثق في مصدر النسخة، وقارن بصمة
  SHA-256 المنشورة مع الإصدار لو متاحة.
- **الإيموجي ظاهر مربعات ☐ على Win7؟** طبيعي: خطوط Win7 (Tahoma) مفيهاش
  إيموجي ملوّن. الكلمات مكتوبة جنب كل رمز، فالبرنامج مفهوم من غيره.
- **بيقول ffmpeg مش موجود؟** التحرير شغال؛ المعاينة/القص/التصدير/السماع
  محتاجين `ffmpeg.exe` و`ffplay.exe` في `tools\` (شوف فوق).
- **العربي متقطع الحروف؟** إنت غالبًا على واجهة Tk الاحتياطية. ثبّت
  PyQt5 (`requirements-windows.txt`) أو استخدم نسخة الـexe.
- **الـexe مش بيفتح / DLL ناقصة؟** اتأكد إنك فكيت الضغط كله وإن كل
  الملفات لسه جنب بعض، وإن الويندوز 64-bit. نسخة 32-bit مش مدعومة حاليًا.
- **السماع الأوفلاين بطيء؟** استخدم نموذج أصغر (tiny/base) أو Vosk،
  واقفل البرامج التقيلة. الفيديو الطويل بياخد وقت على جهاز قديم — ده متوقع.
- **Gemini رفض المفتاح؟** اتأكد إن المفتاح بتاعك وشغال وإن فيه نت،
  أو كمّل أوفلاين بـ whisper/Vosk.

## خطة الطريق (Roadmap)

- [ ] تأكيد التشغيل على Windows 7 حقيقي (2GB) وإصلاح أي ملحوظات
- [ ] جولة تعريفية مصوّرة جوه البرنامج + صورها هنا
- [ ] إصدار عام على GitHub (zip + بصمة SHA-256 + ملحوظات إصدار)
- [ ] تسهيل تثبيت الأدوات الاختيارية (ffmpeg/whisper) بخطوات مصوّرة
- [ ] تحسينات سماع عربي وتوقيت حسب تجارب المستخدمين الحقيقيين

## المساهمة

أهلًا بأي مساهمة تحافظ على روح البرنامج: **بسيط، عربي أولًا، خفيف،
ويشتغل على Win7**. اقرأ [CONTRIBUTING.md](CONTRIBUTING.md) قبل ما تبدأ،
وشوف [CHANGELOG.md](CHANGELOG.md) لآخر التغييرات.

## الترخيص / License

كود البرنامج نفسه مرخّص **GPL-3.0-or-later** (ملف [LICENSE](LICENSE)).
المكتبات والأدوات الخارجية ليها تراخيصها الخاصة، موضّحة في
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) — أهمها إن PyQt5 نفسه
GPL-3.0، وعشان كده البرنامج GPL هو كمان.

---

<a id="english"></a>

## English

**Frame Studio Native** is a simple, offline-first Arabic subtitle app
that runs entirely on your own PC — no browser, no account, no tracking,
and no API key embedded. Three steps: **1 Open video → 2 Listen & write
(🎙️ auto-subtitles) → 3 Export**.

Built for old hardware: **Windows 7 (64-bit) with 2GB RAM** is enough.
The UI is Arabic-first (RTL, large type, plain words) with advanced tools
tucked behind “More tools”. Drag & drop a video or subtitle file onto the
window to start.

**Features:** edit SRT/VTT/ASS/TXT (split, merge, shift, find/replace,
undo, autosave); waveform, silence suggestions and timing improvement
(timings only, never your text); I/O cuts with cut-aware subtitle export,
light 480p cut-video export and subtitle burn-in (via optional ffmpeg);
auto-subtitles offline with whisper.cpp or Vosk, or optionally online
with Gemini using **your own key** and only after you consent — audio
goes to Google only in that mode; everything else never leaves the PC.

**Quick start:** unzip `FrameStudioNative-exe-Win7-x64.zip` and
double-click `FrameStudioNative.exe` (keep the folder together; ~55MB
unzipped; Wine-tested, real-Win7 confirmation still pending). Or run from
source with Python 3.8.10: `py -3.8 -m pip install -r
requirements-windows.txt`, then `FrameStudioNative.bat` (Tk fallback UI
if PyQt5 is missing). Build your own exe on Windows with `build-exe.bat`;
the Linux cross-assembly route is documented in
[EXE-ROUTES.md](EXE-ROUTES.md).

**Optional tools** go in `tools\` / `models\` next to the app:
`ffmpeg.exe`+`ffplay.exe` for preview/cuts/export (pick an older
Win7-compatible build such as 4.4/5.1), `whisper-cli.exe` + a
`ggml-*.bin` model (tiny ≈75MB, base ≈140MB, small ≈460MB), or a small
Vosk Arabic model (318MB, downloaded once into Data/models; library
bundled in the portable build, pip package also found from source).
Editing works without any of
them.

**FAQ:** SmartScreen warns because the exe is unsigned — “More info →
Run anyway” if you trust the source, and check the published SHA-256.
Emoji may show as boxes on Win7 (Tahoma has no colour emoji); every
button also has words. Broken Arabic shaping means you're on the Tk
fallback — install PyQt5 or use the exe.

**License:** GPL-3.0-or-later (see [LICENSE](LICENSE)), because
the bundled PyQt5 is GPL-3.0. Third-party licenses are explained in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Contributions welcome —
see [CONTRIBUTING.md](CONTRIBUTING.md): keep it simple, Arabic-first,
lightweight, and Win7-safe.
