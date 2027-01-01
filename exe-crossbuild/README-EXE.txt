Frame Studio Native — direct exe / برنامج مباشر
================================================

AR: فك الضغط في أي مكان، ودوبل كليك على FrameStudioNative.exe
    مفيش تثبيت، مفيش بايثون، مفيش متصفح. يشتغل على Windows 7
    (64-bit) وطالع، وأوفلاين بالكامل.
    خلي كل الملفات في نفس المجلد مع بعض — ما تنقلش الـexe لوحده.
    أدوات اختيارية: حط ffmpeg.exe و ffplay.exe في مجلد tools
    للقص والتصدير والتشغيل، ونموذج whisper في models للسماع الأوفلاين.

EN: Unzip anywhere and double-click FrameStudioNative.exe.
    No install, no Python, no browser. Windows 7 64-bit or newer,
    fully offline. Keep all files together in this folder — do not
    move the exe alone. Optional: put ffmpeg.exe/ffplay.exe in
    tools\ for cutting/export/playback, whisper model in models\
    for offline listening.

Built from Linux by manual cross-assembly: embeddable Python 3.8.10
+ PyQt5 5.15.9/Qt 5.15.2 (trimmed) + UCRT runtime + a tiny native
launcher exe (subsystem 6.0). No API key is embedded; the optional
online Gemini mode uses only a key you enter yourself.
