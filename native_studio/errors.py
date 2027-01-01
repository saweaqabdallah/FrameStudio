# -*- coding: utf-8 -*-
"""Exact error recognizer: one catalog mapping code / exception type /
errno / message pattern -> Arabic cause + fix action + severity.

Python 3.8+, stdlib only, no imports from the rest of the package (so any
module can import it without cycles). Codes deliberately reuse the codes
the app already speaks (transcribe.gemini_error_ar: "quota", "key-rejected",
"ffmpeg-needed", "vosk-model-missing", ...) and add the file/system codes
that were previously lumped into "unknown".

Usage:
    entry = errors.recognize(exc_or_text)     # -> ErrorEntry (never raises)
    show(entry.title_ar, entry.cause_ar, entry.fix_ar)   # fix_ar = button label
    report = errors.build_copy_report(exc, context={"step": "export"})
    # report is scrubbed: no API keys/tokens, no username in paths.
"""
import errno as _errno
import os
import platform
import re
import ssl
import subprocess
import sys
import time
import traceback
import urllib.error
import zipfile
from collections import namedtuple

# severity: "info" | "warning" | "error" | "fatal"
# action: machine id for the UI button to wire up (retry, open-key-settings,
# free-disk, choose-file, download-model, download-tools, wait, restart,
# check-network, copy-report, none). fix_ar is its Arabic label.
ErrorEntry = namedtuple(
    "ErrorEntry",
    "code severity retryable action title_ar cause_ar fix_ar detail")
ErrorEntry.__new__.__defaults__ = ("",)  # detail optional

# code -> (severity, retryable, action, title_ar, cause_ar, fix_ar)
_CATALOG = {
    # ---- online ASR / API (codes shared with transcribe.py) ----
    "no-key": ("warning", False, "open-key-settings", "مفيش مفتاح محفوظ",
               "مفيش مفتاح Gemini محفوظ على الجهاز.", "حط المفتاح"),
    "key-rejected": ("error", False, "open-key-settings", "المفتاح اترفض",
                     "المفتاح غلط أو ناقص أو انتهى، فالخدمة رفضته.",
                     "راجع المفتاح"),
    "quota": ("warning", True, "wait", "الحصة خلصت دلوقتي",
              "حصة الاستخدام المجانية أو حد الطلبات خلص مؤقتًا.",
              "استنى وجرّب تاني"),
    "model": ("error", True, "retry", "النموذج مش متاح",
              "نموذج الذكاء الاصطناعي المطلوب مش متاح دلوقتي.",
              "جرّب تاني"),
    "network": ("error", True, "check-network", "مفيش اتصال",
                "الجهاز مش قادر يوصل للخدمة (نت مقطوع أو الاتصال اتقطع).",
                "اتأكد من النت"),
    "tls": ("error", False, "check-network", "مشكلة شهادات اتصال",
            "شهادة الأمان بتاعة الاتصال مش مقبولة على الجهاز (ساعة الجهاز أو شهادات ويندوز قديمة).",
            "جرّب أوفلاين"),
    "proxy": ("error", False, "check-network", "مشكلة بروكسي",
              "البروكسي المضبوط على الجهاز رفض أو ما ردّش.",
              "راجع البروكسي"),
    "timeout": ("warning", True, "retry", "العملية طولت وخلص وقتها",
                "الخدمة أو الأداة أخدت وقت أطول من المسموح واتوقفت.",
                "جرّب تاني"),
    "server": ("error", True, "wait", "عطل مؤقت في الخدمة",
               "الخدمة نفسها فيها عطل مؤقت من عندها.",
               "استنى وجرّب تاني"),
    "blocked": ("error", False, "use-offline", "الخدمة رفضت المحتوى",
                "فلتر الأمان بتاع الخدمة رفض المحتوى ده.",
                "جرّب محرك أوفلاين"),
    "permission": ("error", False, "open-key-settings", "المفتاح مش مسموح له",
                   "المفتاح موجود بس مش مفعّل له استخدام الخدمة دي.",
                   "فعّل الخدمة للمفتاح"),
    "bad-request": ("error", False, "retry", "الطلب اترفض",
                    "الخدمة رفضت الطلب قبل ما تنفذه.",
                    "جرّب تاني"),
    "too-big": ("error", False, "choose-file", "الملف أكبر من الحد",
                "حجم الصوت/الملف أكبر من الحد المسموح للخدمة.",
                "جرّب فيديو أقصر"),
    "parse_error": ("error", True, "retry", "الرد ما اتقراش",
                    "الخدمة ردّت بس الرد ما اتفهمش.",
                    "جرّب تاني"),
    "no-speech": ("warning", False, "retry", "ما سمعتش كلام واضح",
                  "مفيش كلام واضح في الصوت، أو الصوت واطي أوي.",
                  "جرّب محرك تاني"),
    "duration-unknown": ("error", False, "choose-file", "طول الفيديو مش معروف",
                         "ما قدرناش نعرف طول الفيديو فمش هنخاطر ونشتغل على جزء بس.",
                         "افتح الفيديو من جديد"),
    # ---- tools / models ----
    "ffmpeg-needed": ("error", False, "download-tools", "أدوات الفيديو ناقصة",
                      "ffmpeg مش موجود في النسخة دي، وهو لازم للمعاينة والتصدير وطلوع الصوت.",
                      "نزّل النسخة من جديد"),
    "ffmpeg-failed": ("error", True, "retry", "ffmpeg ما قدرش يكمل",
                      "أداة الفيديو وقفت أثناء الشغل على الملف ده.",
                      "جرّب تاني"),
    "tool-missing": ("error", False, "download-tools", "أداة ناقصة",
                     "برنامج مساعد محتاجينه مش موجود على الجهاز.",
                     "نزّل الأدوات"),
    "tool-failed": ("error", True, "retry", "أداة مساعدة وقفت",
                    "برنامج مساعد وقف بخطأ أثناء الشغل.",
                    "جرّب تاني"),
    "vosk-model-missing": ("warning", False, "download-model", "نموذج Vosk مش موجود",
                           "نموذج Vosk العربي مش منزّل على الجهاز.",
                           "نزّل نموذج Vosk"),
    "whisper-not-installed": ("warning", False, "download-model", "نموذج Whisper مش موجود",
                              "نموذج Whisper مش منزّل على الجهاز.",
                              "نزّل نموذج Whisper"),
    "vosk-lib-missing": ("error", False, "use-offline", "مكتبة Vosk ناقصة",
                         "مكتبة Vosk مش موجودة في النسخة دي.",
                         "جرّب محرك تاني"),
    "model-missing": ("warning", False, "download-model", "النموذج مش منزّل",
                      "نموذج السماع الأوفلاين مش موجود على الجهاز.",
                      "نزّل النموذج"),
    "sha-mismatch": ("error", True, "download-model", "الملف المنزّل مش مطابق",
                     "بصمة الملف المنزّل مش مطابقة، يعني ناقص أو اتغيّر أثناء التنزيل.",
                     "نزّله من جديد"),
    # ---- files / media ----
    "file-not-found": ("error", False, "choose-file", "الملف مش موجود",
                       "الملف اتنقل أو اتمسح أو اسمه اتغيّر.",
                       "اختار الملف من جديد"),
    "file-permission": ("error", False, "choose-file", "مفيش صلاحية للملف",
                        "ويندوز رفض فتح أو كتابة الملف (صلاحيات أو الملف محمي).",
                        "جرّب مكان تاني"),
    "file-locked": ("warning", True, "retry", "الملف مستخدم دلوقتي",
                    "برنامج تاني فاتح الملف ومقفّله.",
                    "اقفل البرنامج التاني وجرّب"),
    "read-only": ("error", False, "choose-file", "المكان للقراءة بس",
                  "المجلد أو القرص ده مش مسموح الكتابة عليه.",
                  "اختار مكان تاني للحفظ"),
    "path-too-long": ("error", False, "choose-file", "اسم/مسار الملف طويل أوي",
                      "مسار الملف أطول من اللي ويندوز يقبله.",
                      "انقل الملف لمجلد أقصر"),
    "path-is-folder": ("warning", False, "choose-file", "ده مجلد مش ملف",
                       "اللي اخترته مجلد، والمطلوب ملف.",
                       "اختار ملف"),
    "bad-path": ("error", False, "choose-file", "المسار مش سليم",
                 "مسار الملف مش صحيح أو فيه حروف مش مسموحة.",
                 "اختار الملف من جديد"),
    "file-exists": ("warning", False, "choose-file", "الملف موجود أصلًا",
                    "في ملف بنفس الاسم في المكان ده.",
                    "غيّر الاسم"),
    "empty-file": ("error", False, "choose-file", "الملف فاضي",
                   "الملف حجمه صفر، يعني ما اتكتبش أو التنزيل ما كملش.",
                   "اختار ملف تاني"),
    "corrupt-media": ("error", False, "choose-file", "الملف تالف أو ناقص",
                      "بيانات الفيديو/الصوت تالفة أو الملف ناقص، فمش بيتفتح.",
                      "جرّب نسخة تانية من الملف"),
    "unsupported-format": ("error", False, "choose-file", "الصيغة مش مدعومة",
                           "صيغة الملف أو الكودك بتاعه مش مدعوم هنا.",
                           "حوّل الملف لصيغة تانية"),
    "bad-zip": ("error", False, "choose-file", "الملف المضغوط تالف",
                "ملف الـ zip تالف أو مش ملف مضغوط أصلًا.",
                "نزّله من جديد"),
    "zip-too-big": ("error", False, "choose-file", "الملف المضغوط أكبر من الحد الآمن",
                    "فك الملف ده هيطلع حجم أكبر من الحد الآمن.",
                    "اتأكد إنه الملف الصح"),
    "json-corrupt": ("error", True, "restart", "ملف الإعدادات/المشروع تالف",
                     "ملف JSON ما اتقراش (غالبًا اتكتب نصه واتقطع). هنرجع من النسخة الاحتياطية لو موجودة.",
                     "ارجع من النسخة الاحتياطية"),
    "encoding": ("error", False, "choose-file", "ترميز النص مش مفهوم",
                 "الملف مكتوب بترميز حروف مش معروف.",
                 "احفظه UTF-8 وجرّب"),
    # ---- system ----
    "disk-full": ("fatal", False, "free-disk", "القرص مليان",
                  "مفيش مساحة فاضية كفاية على القرص للحفظ أو التصدير.",
                  "فضّي مساحة"),
    "memory": ("fatal", True, "restart", "الذاكرة خلصت",
               "رام الجهاز خلصت أثناء الشغل (ملف كبير أو برامج كتير مفتوحة).",
               "اقفل برامج وجرّب تاني"),
    "crash": ("fatal", True, "copy-report", "حصل عطل مفاجئ",
              "البرنامج وقع بخطأ مش متوقع، وشغلك المحفوظ/المسترد محفوظ على القرص.",
              "انسخ تقرير العطل"),
    "unknown": ("error", True, "copy-report", "حصلت مشكلة مش معروفة",
                "مش عارفين سبب المشكلة بالظبط من الرسالة دي.",
                "انسخ التقرير وابعه"),
}

_ALIASES = {
    "ffmpeg_missing": "ffmpeg-needed", "ffmpeg-missing": "ffmpeg-needed",
    "no_key": "no-key", "api-key-invalid": "key-rejected",
    "invalid-key": "key-rejected", "rate-limit": "quota", "429": "quota",
    "enospc": "disk-full", "oom": "memory", "out-of-memory": "memory",
    "bad_zip": "bad-zip", "zip-corrupt": "bad-zip",
    "json": "json-corrupt", "corrupt-json": "json-corrupt",
    "corrupt": "corrupt-media", "permission-denied": "file-permission",
    "not-found": "file-not-found", "missing-file": "file-not-found",
    "process-timeout": "timeout", "subprocess-timeout": "timeout",
}

# Ordered: most specific first. "No space left" inside ffmpeg stderr must
# beat generic ffmpeg-failed; "permission_denied" (API) must beat the
# space version (file). First match wins.
_PATTERNS = [
    ("disk-full", r"no space left|enospc|disk (is )?full|not enough (disk )?space|القرص مليان|مساحة (غير )?كافية"),
    ("memory", r"out of memory|cannot allocate memory|memoryerror|bad_alloc|\boom\b|الذاكرة خلصت"),
    ("quota", r"resource_exhausted|rate.?limit|quota|too many requests|\b429\b|الحصة خلصت"),
    ("key-rejected", r"api_key_invalid|invalid_api_key|api key not valid|api key expired|incorrect api key|invalid api key|unauthenticated|المفتاح اترفض"),
    ("no-key", r"no api key|missing api key|api key (is )?required|مفيش مفتاح"),
    ("tls", r"certificate verify failed|certificate_verify_failed|ssl|tlsv|self.signed certificate|شهادات"),
    ("proxy", r"proxy|tunnel connection failed|\b407\b"),
    ("timeout", r"timed out|timeout|deadline exceeded|\b408\b|خلص وقته"),
    ("network", r"getaddrinfo|name or service not known|temporary failure in name resolution|connection (refused|reset|aborted)|network is unreachable|no internet|failed to establish a new connection|nodename nor servname|مفيش اتصال"),
    ("server", r"internal server error|service unavailable|bad gateway|overloaded|\b50[0-9]\b"),
    ("blocked", r"prohibited_content|blockreason|safety (filter|block)|content blocked"),
    ("permission", r"permission_denied"),
    ("model", r"model.{0,40}not found|is not found for api version|not supported for generatecontent"),
    ("vosk-model-missing", r"vosk.{0,30}(model.{0,20}(missing|not found)|missing)"),
    ("whisper-not-installed", r"whisper.{0,30}(not installed|model.{0,20}(missing|not found)|missing)"),
    ("vosk-lib-missing", r"(no module named|importerror).{0,20}vosk|vosk.{0,20}library.{0,20}missing"),
    ("ffmpeg-needed", r"ffmpeg.{0,40}(not found|no such file|missing)|no such file.{0,40}ffmpeg|ffprobe.{0,40}not found"),
    ("bad-zip", r"not a zip|badzipfile|bad zip|zip.{0,20}(corrupt|invalid)|end-of-central-directory|file is not a zip"),
    ("json-corrupt", r"jsondecodeerror|expecting value|unterminated string|extra data: line|json.{0,20}(corrupt|invalid|parse)"),
    ("sha-mismatch", r"sha.{0,10}mismatch|checksum.{0,20}(mismatch|failed)"),
    ("file-locked", r"being used by another process|resource busy|sharing violation|file.{0,20}locked"),
    ("read-only", r"read-only file system|\berofs\b"),
    ("file-permission", r"permission denied|access is denied|operation not permitted|\beacces\b|\beperm\b"),
    ("path-too-long", r"file name too long|path too long|\benametoolong\b"),
    ("empty-file", r"file is empty|empty file|0 bytes"),
    ("corrupt-media", r"moov atom not found|invalid data found|could not find codec parameters|invalid nal|truncated (file|input)|malformed|corrupt(ed)? (file|media|input)|الملف تالف"),
    ("unsupported-format", r"unsupported (format|codec|file)|unknown format|صيغة مش مدعومة"),
    ("ffmpeg-failed", r"conversion failed|ffmpeg.{0,30}(failed|error)|error while (decoding|encoding)|unknown encoder|no such filter|muxing"),
    ("tool-missing", r"command not found|is not recognized as an internal|executable.{0,20}not found|no such tool"),
    ("model-missing", r"model.{0,30}(missing|not downloaded|not installed)"),
    ("too-big", r"payload too large|request entity too large|file too large|\b413\b"),
    ("encoding", r"unicodedecodeerror|codec can.t decode|invalid start byte|invalid continuation byte"),
    ("file-not-found", r"no such file|file not found|\benoent\b|الملف مش موجود"),
    ("bad-request", r"bad request|invalid argument.{0,30}(api|request)|\b400\b"),
]
_COMPILED = [(code, re.compile(pat, re.IGNORECASE)) for code, pat in _PATTERNS]

_ERRNO_MAP = {
    _errno.ENOSPC: "disk-full", getattr(_errno, "EDQUOT", -1): "disk-full",
    _errno.EACCES: "file-permission", _errno.EPERM: "file-permission",
    getattr(_errno, "EROFS", -2): "read-only",
    getattr(_errno, "ENAMETOOLONG", -3): "path-too-long",
    _errno.ENOENT: "file-not-found", _errno.ENOTDIR: "bad-path",
    _errno.EISDIR: "path-is-folder", _errno.EEXIST: "file-exists",
    getattr(_errno, "ENOMEM", -4): "memory",
    getattr(_errno, "ETIMEDOUT", -5): "timeout",
    getattr(_errno, "ECONNREFUSED", -6): "network",
    getattr(_errno, "ECONNRESET", -7): "network",
    getattr(_errno, "EPIPE", -8): "network",
    getattr(_errno, "EBUSY", -9): "file-locked",
    getattr(_errno, "ELOOP", -10): "bad-path",
}
_WINERROR_MAP = {2: "file-not-found", 3: "file-not-found", 5: "file-permission",
                 32: "file-locked", 33: "file-locked", 112: "disk-full",
                 206: "path-too-long"}
_HTTP_MAP = {400: "bad-request", 401: "key-rejected", 403: "key-rejected",
             404: "model", 408: "timeout", 413: "too-big", 429: "quota"}
_KNOWN_TOOLS = {"ffmpeg": "ffmpeg-needed", "ffprobe": "ffmpeg-needed",
                "ffplay": "ffmpeg-needed", "whisper": "whisper-not-installed",
                "whisper-cli": "whisper-not-installed", "main": "tool-missing"}


def entry_for(code, detail=""):
    """Catalog entry for an exact code (alias-aware); unknown -> 'unknown'."""
    code = _ALIASES.get(str(code).strip().lower(), str(code).strip().lower())
    if code not in _CATALOG:
        code = "unknown"
    sev, retry, action, title, cause, fix = _CATALOG[code]
    return ErrorEntry(code, sev, retry, action, title, cause, fix,
                      scrub(detail)[:500] if detail else "")


def catalog_codes():
    return sorted(_CATALOG)


def _code_from_exception(exc):
    # App's own named errors (TranscribeError etc.) carry a stable .code.
    code = getattr(exc, "code", None)
    if isinstance(code, str) and (code in _CATALOG or code in _ALIASES):
        return _ALIASES.get(code, code)
    if isinstance(exc, MemoryError):
        return "memory"
    if isinstance(exc, subprocess.TimeoutExpired):
        return "timeout"
    if isinstance(exc, subprocess.CalledProcessError):
        cmd = exc.cmd if isinstance(exc.cmd, (list, tuple)) else [exc.cmd]
        first = os.path.basename(str(cmd[0])).lower() if cmd else ""
        first = re.sub(r"\.exe$", "", first)
        if first in ("ffmpeg", "ffprobe", "ffplay"):
            return "ffmpeg-failed"
        return "tool-failed"
    if isinstance(exc, zipfile.BadZipFile):
        return "bad-zip"
    if isinstance(exc, UnicodeDecodeError):
        return "encoding"
    # json.JSONDecodeError without importing json's name into isinstance
    # cost: it is a ValueError subclass with .doc/.pos attributes.
    if type(exc).__name__ == "JSONDecodeError":
        return "json-corrupt"
    if isinstance(exc, ssl.SSLError):
        return "tls"
    if isinstance(exc, urllib.error.HTTPError):
        status = getattr(exc, "code", None)
        if isinstance(status, int):
            if status in _HTTP_MAP:
                return _HTTP_MAP[status]
            if status >= 500:
                return "server"
        return "network"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        if isinstance(reason, BaseException):
            inner = _code_from_exception(reason)
            if inner:
                return inner
        return None  # fall through to message patterns, else network
    if isinstance(exc, (TimeoutError,)):
        return "timeout"
    if isinstance(exc, ConnectionError):
        return "network"
    if isinstance(exc, FileNotFoundError):
        name = os.path.basename(str(getattr(exc, "filename", "") or "")).lower()
        name = re.sub(r"\.exe$", "", name)
        if name in _KNOWN_TOOLS:
            return _KNOWN_TOOLS[name]
        return "file-not-found"
    if isinstance(exc, PermissionError):
        return "file-permission"
    if isinstance(exc, IsADirectoryError):
        return "path-is-folder"
    if isinstance(exc, NotADirectoryError):
        return "bad-path"
    if isinstance(exc, FileExistsError):
        return "file-exists"
    if isinstance(exc, OSError):
        win = getattr(exc, "winerror", None)
        if win in _WINERROR_MAP:
            return _WINERROR_MAP[win]
        if exc.errno in _ERRNO_MAP:
            return _ERRNO_MAP[exc.errno]
    return None


def recognize(exc_or_text, context=""):
    """Exact entry for an exception, a stable code, or raw message text
    (ffmpeg stderr, API error body, log line). Never raises; worst case
    returns the 'unknown' entry with the scrubbed detail attached."""
    try:
        if exc_or_text is None:
            return entry_for("unknown", context)
        if isinstance(exc_or_text, str):
            text = exc_or_text.strip()
            low = text.lower()
            if low in _CATALOG or low in _ALIASES:
                return entry_for(low, context)
            for code, pat in _COMPILED:
                if pat.search(text):
                    return entry_for(code, text)
            return entry_for("unknown", text)
        exc = exc_or_text
        code = _code_from_exception(exc)
        detail = "%s: %s" % (type(exc).__name__, exc)
        if code:
            return entry_for(code, detail)
        for c, pat in _COMPILED:
            if pat.search(detail):
                return entry_for(c, detail)
        if isinstance(exc, urllib.error.URLError):
            return entry_for("network", detail)
        return entry_for("unknown", detail)
    except Exception:
        return entry_for("unknown", context)


def format_ar(entry):
    """One Arabic block for a dialog: title / cause / fix."""
    return "%s\n%s\nالحل: %s" % (entry.title_ar, entry.cause_ar, entry.fix_ar)


# ---------------- scrubbing / copy-report ----------------
_SECRET_RES = [
    re.compile(r"AIza[0-9A-Za-z_\-]{10,}"),               # Google API key
    re.compile(r"sk-[0-9A-Za-z_\-]{10,}"),                # OpenAI-style
    re.compile(r"gsk_[0-9A-Za-z_\-]{10,}"),               # Groq
    re.compile(r"gh[pousr]_[0-9A-Za-z]{10,}"),            # GitHub token
    re.compile(r"xox[baprs]-[0-9A-Za-z\-]{10,}"),         # Slack
    re.compile(r"(?i)\bBearer\s+\S+"),
    re.compile(r"(?i)\b(api[_-]?key|access[_-]?token|auth[_-]?token|token|"
               r"secret|password|passwd|authorization)\s*[:=]\s*\S+"),
    re.compile(r"(?i)([?&](?:key|api_key|token|access_token)=)[^&\s]+"),
    re.compile(r"[\w.+\-]+@[\w\-]+\.[\w.]+"),             # email
]
_USER_PATH_RES = [
    (re.compile(r"(?i)([A-Za-z]:\\Users\\)[^\\/\s]+"), r"\1<user>"),
    (re.compile(r"(?i)(\\Users\\)[^\\/\s]+"), r"\1<user>"),
    (re.compile(r"(/home/)[^/\s]+"), r"\1<user>"),
    (re.compile(r"(/Users/)[^/\s]+"), r"\1<user>"),
]


def scrub(text):
    """Strip secrets and the username out of paths. Safe on any input."""
    out = "" if text is None else str(text)
    for pat in _SECRET_RES:
        out = pat.sub("[hidden]", out)
    for pat, repl in _USER_PATH_RES:
        out = pat.sub(repl, out)
    return out


def build_copy_report(exc_or_text, context=None, app_version=""):
    """Scrubbed, paste-able report (Arabic cause/fix + technical detail).
    Context values are scrubbed; keys naming a secret are hidden whole."""
    entry = recognize(exc_or_text)
    lines = [
        "تقرير مشكلة — Frame Studio",
        "الوقت: %s" % time.strftime("%Y-%m-%d %H:%M:%S %z"),
        "النسخة: %s" % (app_version or "غير معروفة"),
        "النظام: %s | Python %s" % (platform.platform(),
                                    sys.version.split()[0]),
        "الكود: %s (%s%s)" % (entry.code, entry.severity,
                               "، ينفع إعادة المحاولة" if entry.retryable else ""),
        "المشكلة: %s" % entry.title_ar,
        "السبب: %s" % entry.cause_ar,
        "الحل المقترح: %s" % entry.fix_ar,
    ]
    if context:
        lines.append("السياق:")
        for key in sorted(context):
            if re.search(r"(?i)key|token|secret|password", str(key)):
                lines.append("  %s: [hidden]" % key)
            else:
                lines.append("  %s: %s" % (key, scrub(context[key])[:300]))
    if entry.detail:
        lines.append("التفاصيل: %s" % entry.detail)
    tb = getattr(exc_or_text, "__traceback__", None)
    if tb is not None:
        text = "".join(traceback.format_exception(
            type(exc_or_text), exc_or_text, tb))
        lines.append("Traceback:\n%s" % scrub(text)[:4000])
    return "\n".join(lines)
