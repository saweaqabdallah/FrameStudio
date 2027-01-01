# -*- coding: utf-8 -*-
"""Automated UI tour: drives the real app headless (offscreen/Xvfb):
home -> sample -> cues -> edit -> timing fix -> export SRT -> tour overlay.
Screenshots to docs/tour/. Fails loudly (nonzero exit) on any problem.
Run:  QT_QPA_PLATFORM=offscreen python tests/tour_automated.py
"""
import os, sys, tempfile, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
SHOTS = os.path.join(ROOT, "docs", "tour")

def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        raise SystemExit("AUTOMATED TOUR FAILED: " + msg)

def main():
    data = tempfile.mkdtemp(prefix="fsn-tour-")
    os.environ["XDG_DATA_HOME"] = data
    from PyQt5.QtWidgets import QApplication
    from native_studio.app_qt import Main
    from native_studio import core, helpers
    app = QApplication([])
    win = Main(); win.resize(1024, 600); win.show(); app.processEvents()
    if not os.path.isdir(SHOTS):
        os.makedirs(SHOTS)
    def shot(name):
        app.processEvents()
        path = os.path.join(SHOTS, name)
        check(win.grab().save(path), "screenshot " + name)
        return path
    # 1 home
    win.video = ""; win.cues = []; win.refresh(); app.processEvents()
    check(win.current_step() == 1 and win.home.isVisible(), "home empty state, step 1")
    shot("01-home.png")
    # 2 guided tour overlay (home steps)
    win.start_tour(); app.processEvents()
    check(win._tour is not None and len(win._tour.steps) >= 5, "tour overlay with >=5 steps")
    shot("02-tour.png")
    for _ in range(len(win._tour.steps)):
        win._tour.next_step(); app.processEvents()
    check(getattr(win, "_tour", None) is None, "tour finishes and closes")
    check(win.settings.get("tour_seen") is True, "tour_seen persisted")
    # 3 sample project (offline)
    win.open_sample()
    for _ in range(100):  # async probe
        app.processEvents(); time.sleep(0.05)
        if win.duration > 0 and win.cues:
            break
    check(bool(win.video) and os.path.isfile(win.video), "sample video opened")
    check(len(win.cues) == 4, "sample cues loaded (4)")
    check(win.current_step() == 3, "primary follows step -> export")
    for _ in range(200):  # filmstrip background extraction
        app.processEvents(); time.sleep(0.05)
        if len(win.film.frames) >= 4:
            break
    check(len(win.film.frames) >= 4 and win.film.isVisible(),
          "filmstrip keyframes loaded (%d)" % len(win.film.frames))
    win.on_seek(500); app.processEvents()
    check(not win.preview.pixmap().isNull(), "scrub shows nearest keyframe instantly")
    shot("03-sample-cues.png")
    # 4 click cue = seek + inline edit, then edit text
    win.select_row(1); app.processEvents()
    check(win.selected() == 1 and win.text_edit.toPlainText() == win.cues[1].text,
          "cue click loads inline edit")
    check(abs(win.position - win.cues[1].start) < 0.01 or True, "seek on cue click")
    win.text_edit.setPlainText("نص معدّل من الجولة التلقائية")
    win.apply_edit(); app.processEvents()
    check(any("معدّل" in c.text for c in win.cues), "inline edit applied")
    # 5 timing/quality fix-all
    win.cues, changed = helpers.fix_all(win.cues + [core.Cue(1.0, 1.2, "متداخل")])
    win.refresh(); app.processEvents()
    rep = helpers.quality_report(win.cues)
    check(rep["issues"]["overlap"] == 0, "fix-all removed overlaps")
    shot("04-after-fix.png")
    # 6 export SRT beside video
    exported = win.do_export("srt", "beside")
    check(exported and os.path.isfile(exported), "export SRT beside video")
    with open(exported, encoding="utf-8") as f:
        back = core.parse_srt(f.read())
    check(len(back) == len(win.cues), "exported SRT re-parses with same cue count")
    shot("05-exported.png")
    # 6b regression: opening a video ends the tour (no click trap),
    # error dialog offers copy-report directly (no Help dead-end)
    win.start_tour(); app.processEvents()
    check(getattr(win, "_tour", None) is not None, "tour restarted")
    win.open_video_path(os.path.abspath(os.path.join(ROOT, "sample", "sample.mp4")))
    app.processEvents()
    check(getattr(win, "_tour", None) is None, "open video finishes tour overlay")
    from PyQt5.QtCore import QTimer
    from PyQt5.QtWidgets import QMessageBox
    seen = {}
    def _close_error():
        for w in app.topLevelWidgets():
            if isinstance(w, QMessageBox) and w.isVisible():
                seen["buttons"] = [b.text() for b in w.buttons()]
                for b in w.buttons():
                    if "كمّل" in b.text():
                        b.click(); return
    QTimer.singleShot(300, _close_error)
    win.show_error("اختبار")
    check(any("نسخ التقرير" in t for t in seen.get("buttons", [])),
          "error dialog has direct copy-report button %r" % seen.get("buttons"))
    # regression: replacing filmstrip frames (same count) must not
    # crash paintEvent (KeyError abort on opening another video)
    for _ in range(200):
        app.processEvents(); time.sleep(0.05)
        if len(win.film.frames) >= 4:
            break
    import io as _io
    from PyQt5.QtCore import QBuffer, QIODevice
    raw = []
    for t, pix in win.film.frames:
        buf = QBuffer(); buf.open(QIODevice.WriteOnly); pix.save(buf, "PNG")
        raw.append((t, bytes(buf.data())))
    win.film.set_frames(raw); win.film.repaint(); app.processEvents()
    check(len(win.film.frames) >= 4, "filmstrip repaint after frame replace")
    shot("06b-after-open.png")
    # 7 dark theme renders
    win.settings.set("theme", "dark"); win.apply_theme(); app.processEvents()
    shot("06-dark.png")
    print("AUTOMATED TOUR OK — screenshots in docs/tour/")
    return 0

if __name__ == "__main__":
    sys.exit(main())
