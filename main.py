# -*- coding: utf-8 -*-
"""Frame Studio Native launcher: PyQt5 UI if available, else Tkinter UI.
Portable: writes only to Data/ (see native_studio/portable.py).
Run: python main.py [video]"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
if __name__ == "__main__":
    try:
        from native_studio.app_qt import main
    except ImportError:
        from native_studio.app import main
    sys.exit(main())
