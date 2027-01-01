# -*- coding: utf-8 -*-
"""Frame Studio Native launcher: PyQt5 UI if available, else Tkinter UI.
Portable/installed: writes only to Data/ (see native_studio/portable.py).
Any startup failure is logged and shown in Arabic - never silent.
Run: python main.py [video]"""
import os, sys, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")


def _log_path():
    root = os.environ.get("FRAME_STUDIO_ROOT") or os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))
    d = os.path.join(root, "Data", "logs")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = root
    return os.path.join(d, "launch-error.log")


def _fail_dialog(log):
    msg = ("Frame Studio ما قدرش يفتح.\n\n"
           "تفاصيل الخطأ محفوظة في الملف ده:\n" + log + "\n\n"
           "صوّر الرسالة دي وابعتها، وما تمسحش مجلد Data.")
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, "Frame Studio", 0x10)
    except Exception:
        sys.stderr.write(msg + "\n")


if __name__ == "__main__":
    try:
        from native_studio import protect as _protect
        _protect.install_crash_guard(
            _log_path(),
            os.path.join(os.path.dirname(_log_path()), "recovery-note.json"))
    except Exception:
        pass
    try:
        try:
            from native_studio.app_qt import main
        except ImportError:
            from native_studio.app import main
            _r = os.environ.get("FRAME_STUDIO_READY_FILE")
            if _r:
                try:
                    open(_r, "w").write("ready-tk")
                except Exception:
                    pass
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:
        log = _log_path()
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(traceback.format_exc() + "\n")
        except Exception:
            pass
        traceback.print_exc()
        _fail_dialog(log)
        sys.exit(1)
