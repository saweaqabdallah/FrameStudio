# ASR fixtures (B0) — human truth, never Gemini truth

Record each as a ~30s phone video, keep the truth text below as the
reference. Gates: clear speech WER ≤ 20%, noisy ≤ 35%, names ≥ 80%
correct, cue drift ≤ 1s, organized cues (≤2 lines × 42 chars),
preview before replace, one undo restores.

| Fixture | Truth text (read aloud) |
|---|---|
| Egyptian clear | أهلا بيك في استوديو الترجمة. النهاردة هنشرح إزاي نقطع الفيديو ونظبط توقيت الترجمة خطوة بخطوة. |
| Fusha clear | مرحبا بكم في درس اليوم. سوف نتعلم كيفية تحرير الترجمة وتنظيمها قبل التصدير النهائي. |
| English clear | Welcome to Frame Studio. Today we will cut the video and fix the subtitle timing together. |
| Code-switch | هنعمل export للفيديو بعد ما نظبط الـ timing بتاع كل سطر. |
| Names/numbers | الدرس رقم اتناشر مع الأستاذ محمود الساعة تسعة ونص. |
| Noisy/music | (same Egyptian text with music or street noise behind) |
| Quiet/fast | (same Egyptian text, quiet then fast) |
| Silence/music only | (no speech — engine must return no-speech, not invent text) |

Per engine record: date, device, model, WER/CER by eye, drift,
time taken, RAM. Gemini = online primary (consent first),
Whisper = offline primary, Vosk = offline draft fallback.
