# -*- coding: utf-8 -*-
"""Measure startup / RAM / big-cue rendering. Headless-safe.
Run: QT_QPA_PLATFORM=offscreen python scripts/perf_measure.py
Numbers are for THIS machine; Win7/2GB will differ but relative cost holds:
no browser, no per-row widgets, waveform/thumbnail cached."""
import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

def rss_mb():
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024.0
    except Exception:
        pass
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    except Exception:
        return -1

def main():
    t0 = time.time()
    from PyQt5.QtWidgets import QApplication
    from native_studio.app_qt import Main
    from native_studio import core
    t_import = time.time() - t0
    app = QApplication([])
    t0 = time.time(); win = Main(); win.resize(1024, 600); win.show()
    app.processEvents(); t_window = time.time() - t0
    print("import PyQt5+app : %.0f ms" % (t_import * 1000))
    print("window ready     : %.0f ms" % (t_window * 1000))
    print("RSS after start  : %.0f MB" % rss_mb())
    for n in (500, 5000):
        win.cues = [core.Cue(i * 3, i * 3 + 2, "سطر رقم %d" % i) for i in range(n)]
        t0 = time.time(); win.refresh(); app.processEvents()
        win.select_row(n - 1); app.processEvents()
        print("%d cues refresh+select: %.0f ms (RSS %.0f MB)"
              % (n, (time.time() - t0) * 1000, rss_mb()))
    # sample open (async probe; measure until duration known)
    win.open_sample(); t0 = time.time()
    while time.time() - t0 < 15:
        app.processEvents()
        if win.duration > 0:
            break
        time.sleep(0.02)
    print("sample open->duration: %.0f ms (duration %.1fs, %d cues)"
          % ((time.time() - t0) * 1000, win.duration, len(win.cues)))
    print("RSS final        : %.0f MB" % rss_mb())
    return 0

if __name__ == "__main__":
    sys.exit(main())
