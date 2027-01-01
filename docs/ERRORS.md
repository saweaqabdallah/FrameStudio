# Errors & protection layers

Two modules, Python 3.8+ stdlib only, no UI dependency. Codes reuse the
ones the app already speaks (`quota`, `key-rejected`, `ffmpeg-needed`,
`vosk-model-missing`, ... from `transcribe.gemini_error_ar`) and add the
file/system codes that used to collapse into "unknown".

## `native_studio/errors.py` — exact error recognizer

```python
from native_studio import errors

entry = errors.recognize(exc_or_text)   # exception, stable code, or raw
                                        # message (ffmpeg stderr, API body)
# entry.code / .severity (info|warning|error|fatal) / .retryable
# entry.action   machine id for the fix button (retry, free-disk, ...)
# entry.title_ar / .cause_ar / .fix_ar   Arabic title, cause, button label
# entry.detail   scrubbed original detail (<=500 chars)

dialog_text = errors.format_ar(entry)
report = errors.build_copy_report(exc, context={"step": "export"},
                                  app_version=VERSION)  # paste-able, scrubbed
```

Recognition order (most exact first, never raises — worst case `unknown`):

1. Exact stable code / alias (`"429"` -> `quota`, `"oom"` -> `memory`).
2. Exception `.code` attribute (e.g. `TranscribeError`).
3. Exception type: `MemoryError`, `PermissionError`, `BadZipFile`,
   `JSONDecodeError`, `SSLError`, `TimeoutExpired`, `CalledProcessError`
   (ffmpeg -> `ffmpeg-failed`, other tools -> `tool-failed`), HTTP status,
   `URLError` reason unwrapping, `FileNotFoundError` filename
   (`ffmpeg.exe` -> `ffmpeg-needed`).
4. `errno` / Windows `winerror` (`ENOSPC`/`112` -> `disk-full`,
   `32` -> `file-locked`, ...).
5. Ordered message patterns — specific beats generic, so
   `"ffmpeg error: No space left on device"` is `disk-full`, not
   `ffmpeg-failed`; API `PERMISSION_DENIED` beats file `Permission denied`.

Scrubbing (`errors.scrub`, applied to every detail/report): Google/Groq/
OpenAI/GitHub/Slack key shapes, `Bearer ...`, `key=`/`token=`/`password=`
pairs, URL query secrets, emails, and the username inside
`C:\\Users\\<name>\\`, `/home/<name>/`, `/Users/<name>/` paths
(filenames survive). Context keys naming a secret are hidden whole.

### Catalog (44 codes)

| code | severity | retryable | action | العنوان | زر الحل |
|---|---|---|---|---|---|
| `bad-path` | error | no | `choose-file` | المسار مش سليم | اختار الملف من جديد |
| `bad-request` | error | no | `retry` | الطلب اترفض | جرّب تاني |
| `bad-zip` | error | no | `choose-file` | الملف المضغوط تالف | نزّله من جديد |
| `blocked` | error | no | `use-offline` | الخدمة رفضت المحتوى | جرّب محرك أوفلاين |
| `corrupt-media` | error | no | `choose-file` | الملف تالف أو ناقص | جرّب نسخة تانية من الملف |
| `crash` | fatal | yes | `copy-report` | حصل عطل مفاجئ | انسخ تقرير العطل |
| `disk-full` | fatal | no | `free-disk` | القرص مليان | فضّي مساحة |
| `duration-unknown` | error | no | `choose-file` | طول الفيديو مش معروف | افتح الفيديو من جديد |
| `empty-file` | error | no | `choose-file` | الملف فاضي | اختار ملف تاني |
| `encoding` | error | no | `choose-file` | ترميز النص مش مفهوم | احفظه UTF-8 وجرّب |
| `ffmpeg-failed` | error | yes | `retry` | ffmpeg ما قدرش يكمل | جرّب تاني |
| `ffmpeg-needed` | error | no | `download-tools` | أدوات الفيديو ناقصة | نزّل النسخة من جديد |
| `file-exists` | warning | no | `choose-file` | الملف موجود أصلًا | غيّر الاسم |
| `file-locked` | warning | yes | `retry` | الملف مستخدم دلوقتي | اقفل البرنامج التاني وجرّب |
| `file-not-found` | error | no | `choose-file` | الملف مش موجود | اختار الملف من جديد |
| `file-permission` | error | no | `choose-file` | مفيش صلاحية للملف | جرّب مكان تاني |
| `json-corrupt` | error | yes | `restart` | ملف الإعدادات/المشروع تالف | ارجع من النسخة الاحتياطية |
| `key-rejected` | error | no | `open-key-settings` | المفتاح اترفض | راجع المفتاح |
| `memory` | fatal | yes | `restart` | الذاكرة خلصت | اقفل برامج وجرّب تاني |
| `model` | error | yes | `retry` | النموذج مش متاح | جرّب تاني |
| `model-missing` | warning | no | `download-model` | النموذج مش منزّل | نزّل النموذج |
| `network` | error | yes | `check-network` | مفيش اتصال | اتأكد من النت |
| `no-key` | warning | no | `open-key-settings` | مفيش مفتاح محفوظ | حط المفتاح |
| `no-speech` | warning | no | `retry` | ما سمعتش كلام واضح | جرّب محرك تاني |
| `parse_error` | error | yes | `retry` | الرد ما اتقراش | جرّب تاني |
| `path-is-folder` | warning | no | `choose-file` | ده مجلد مش ملف | اختار ملف |
| `path-too-long` | error | no | `choose-file` | اسم/مسار الملف طويل أوي | انقل الملف لمجلد أقصر |
| `permission` | error | no | `open-key-settings` | المفتاح مش مسموح له | فعّل الخدمة للمفتاح |
| `proxy` | error | no | `check-network` | مشكلة بروكسي | راجع البروكسي |
| `quota` | warning | yes | `wait` | الحصة خلصت دلوقتي | استنى وجرّب تاني |
| `read-only` | error | no | `choose-file` | المكان للقراءة بس | اختار مكان تاني للحفظ |
| `server` | error | yes | `wait` | عطل مؤقت في الخدمة | استنى وجرّب تاني |
| `sha-mismatch` | error | yes | `download-model` | الملف المنزّل مش مطابق | نزّله من جديد |
| `timeout` | warning | yes | `retry` | العملية طولت وخلص وقتها | جرّب تاني |
| `tls` | error | no | `check-network` | مشكلة شهادات اتصال | جرّب أوفلاين |
| `too-big` | error | no | `choose-file` | الملف أكبر من الحد | جرّب فيديو أقصر |
| `tool-failed` | error | yes | `retry` | أداة مساعدة وقفت | جرّب تاني |
| `tool-missing` | error | no | `download-tools` | أداة ناقصة | نزّل الأدوات |
| `unknown` | error | yes | `copy-report` | حصلت مشكلة مش معروفة | انسخ التقرير وابعه |
| `unsupported-format` | error | no | `choose-file` | الصيغة مش مدعومة | حوّل الملف لصيغة تانية |
| `vosk-lib-missing` | error | no | `use-offline` | مكتبة Vosk ناقصة | جرّب محرك تاني |
| `vosk-model-missing` | warning | no | `download-model` | نموذج Vosk مش موجود | نزّل نموذج Vosk |
| `whisper-not-installed` | warning | no | `download-model` | نموذج Whisper مش موجود | نزّل نموذج Whisper |
| `zip-too-big` | error | no | `choose-file` | الملف المضغوط أكبر من الحد الآمن | اتأكد إنه الملف الصح |

## `native_studio/protect.py` — protection layers

| Layer | API | Protects against |
|---|---|---|
| Atomic write | `atomic_write_text/json(path, ..., backups=3)` | Crash/power-cut mid-save: temp file in same dir + fsync + `os.replace`; previous copy rotated to `.bak1`..`.bak3` first. Failed replace leaves the original intact and no temp behind. |
| Safe load | `safe_load_json(path, default)` -> `(data, recovered_from)` | Corrupt/half-written JSON: falls back main -> bak1 -> bak2 -> bak3 -> deep-copied default (`strict=True` re-raises). |
| Disk check | `check_disk_space(path, needed_bytes)` | Export dying at 98%: named `disk-full` **before** writing (64 MiB margin default; unmeasurable never blocks). |
| RAM check | `ram_info()` / `check_ram(min_bytes)` | OOM on the 2 GB target: Windows `GlobalMemoryStatusEx` (ctypes), Linux `/proc/meminfo`; `ok=None` when unmeasurable. |
| Guarded subprocess | `run_guarded(cmd, timeout)` | Hung ffmpeg/whisper: hard timeout + process-tree kill (`taskkill /T` / `killpg`), no console flash, never `shell=True`. Codes: `ok`/`timeout`/`tool-missing`/`tool-failed`. |
| Input validation | `validate_video_input(path, max_bytes)` | Exact codes: `file-not-found`, `path-is-folder`, `empty-file`, `unsupported-format`, `too-big`, `file-permission`. |
| Magic sniff | `sniff_file(path)` / `check_media_magic(path)` | Renamed/corrupt files: ftyp brand, EBML, RIFF, ID3, fLaC, OggS, FLV, ASF, MPEG-PS, ADTS, zip. Known-but-wrong container -> `corrupt-media`; unknown magic is **not** condemned (`unknown-magic`, ffmpeg judges). |
| Crash guard | `install_crash_guard(log, recovery_note, on_crash)` -> `uninstall()` | Silent death: sys + threading excepthooks append a scrubbed traceback, drop a JSON recovery note for next launch, then delegate to the previous hook. `KeyboardInterrupt` is not a crash. |
| Autosave recovery | `write_recovery` / `read_recovery` / `detect_stale_recovery` / `clear_recovery` | Lost work: timestamped atomic snapshot; stale = older than the limit **or** unknown age (never silently trusted); corrupt recovery reads as absent, not a crash. |

All `code` values returned by `protect.py` exist in the `errors.py`
catalog, so the UI can do `errors.entry_for(result["code"])` for the
Arabic cause + fix button.

## Suggested wiring (not done here — UI owner decides)

- Startup: `install_crash_guard(...)`; if a recovery note/autosave exists
  and is not stale, offer restore; if stale, offer discard.
- Every project/settings save: `atomic_write_json`; every load:
  `safe_load_json` and tell the user when `recovered_from` is not `None`.
- Before export/transcribe: `check_disk_space` + `check_ram`; on open:
  `validate_video_input` + `check_media_magic`.
- Any `except` that shows a dialog: `errors.recognize(exc)` for the
  Arabic text + fix button, `build_copy_report` behind "انسخ التقرير".

## Tests

`tests/test_protect.py` — failure simulation for both modules: every
message-pattern family, exception/errno/HTTP mapping, secret+username
scrubbing, backup rotation cap, failed-replace atomicity, corrupt-main
recovery, disk-full/RAM-low, hung-process kill, renamed-text-as-mp4,
crash-guard log+note+uninstall, stale/corrupt recovery.
