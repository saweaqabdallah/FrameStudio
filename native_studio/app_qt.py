# -*- coding: utf-8 -*-
"""Frame Studio Native - PyQt5 UI. Proper Arabic RTL, native window, offline.
Simple 3-step flow: افتح فيديو -> اسمع واكتب -> صدّر. Advanced tools tucked away.
Falls back to Tkinter UI (app.py) if PyQt5 is not installed."""
import os, sys, threading, time
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QObject, QThread, QAbstractTableModel, QModelIndex, QEvent, QSize
from PyQt5.QtGui import QPixmap, QPainter, QColor, QFont, QPen, QKeySequence
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QTableWidget, QTableWidgetItem, QTextEdit, QLineEdit, QSlider,
    QFileDialog, QMessageBox, QCheckBox, QGroupBox, QSplitter, QInputDialog, QDialog,
    QRadioButton, QButtonGroup, QTableView, QMenu, QProgressBar, QStyledItemDelegate, QStyle, QShortcut)
from . import core, media, transcribe, helpers, portable

APP_DIR = media.APP_DIR
AUTOSAVE = os.path.join(APP_DIR, "autosave-project.json")
BIG = "font-size:17px; padding:12px 18px; border-radius:10px;"
STEP = "font-size:15px; font-weight:bold; padding:6px 14px; border-radius:14px; background:#e8eaf6;"

class Bridge(QObject):
    done = pyqtSignal(object)

class Worker(QThread):
    """Run work() off the UI thread; emit result on the UI thread."""
    finished_result = pyqtSignal(object)
    def __init__(self, work):
        super(Worker, self).__init__(); self._work = work
    def run(self):
        try: result = self._work()
        except Exception as e: result = ("__error__", type(e).__name__)
        self.finished_result.emit(result)

class CueModel(QAbstractTableModel):
    """Windowed cue rows (time + text): Qt only asks for visible rows,
    so 5000 cues stay fast on 2GB RAM. Current (playing) row highlighted."""
    def __init__(self):
        super(CueModel, self).__init__(); self.cues = []; self.current = -1
        self.hi = QColor("#FFF3D6"); self.ink = QColor("#1F2430")
    def set_cues(self, cues):
        self.beginResetModel(); self.cues = cues; self.current = -1; self.endResetModel()
    def set_current(self, row):
        if row == self.current:
            return
        old, self.current = self.current, row
        for r in (old, row):
            if 0 <= r < len(self.cues):
                self.dataChanged.emit(self.index(r, 0), self.index(r, 1))
    def rowCount(self, parent=QModelIndex()): return len(self.cues)
    def columnCount(self, parent=QModelIndex()): return 2
    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        c = self.cues[index.row()]
        if role == Qt.DisplayRole:
            return core.fmt_clock(c.start) if index.column() == 0 else c.text.replace("\n", " / ")
        if role == Qt.BackgroundRole and index.row() == self.current:
            return self.hi
        if role == Qt.ForegroundRole:
            return self.ink
        if role == Qt.TextAlignmentRole and index.column() == 0:
            return Qt.AlignCenter
        return None

class CueDelegate(QStyledItemDelegate):
    """48px cue rows, time small/green, text big; no per-row widgets."""
    def __init__(self, get_theme, get_scale):
        super(CueDelegate, self).__init__(); self.get_theme = get_theme; self.get_scale = get_scale
    def sizeHint(self, option, index):
        return QSize(option.rect.width(), int(48 * self.get_scale()))
    def paint(self, painter, option, index):
        t = self.get_theme(); scale = self.get_scale()
        painter.save(); painter.setRenderHint(QPainter.Antialiasing)
        selected = bool(option.state & QStyle.State_Selected)
        card = option.rect.adjusted(4, 3, -4, -3)
        painter.setBrush(QColor(t["cue_hi"] if selected else t["surface"]))
        painter.setPen(QPen(QColor(t["primary"] if selected else t["border"]),
                            2 if selected else 1))
        painter.drawRoundedRect(card, 9, 9)
        text = index.data(Qt.DisplayRole) or ""
        if index.column() == 0:
            painter.setPen(QColor(t["primary_ink"]))
            painter.setFont(QFont("Tahoma", int(11 * scale), QFont.Bold))
            painter.drawText(card, Qt.AlignCenter, text)
        else:
            painter.setPen(QColor(t["ink"]))
            painter.setFont(QFont("Tahoma", int(13 * scale),
                                  QFont.Bold if selected else QFont.Normal))
            rect = card.adjusted(10, 2, -10, -2)
            align = Qt.AlignRight | Qt.AlignVCenter if self.parent_lang() == "ar" else Qt.AlignLeft | Qt.AlignVCenter
            painter.drawText(rect, align | Qt.TextWordWrap, text)
        painter.restore()
    def parent_lang(self):
        return getattr(self, "lang", "ar")

class Strip(QWidget):
    """Timeline / waveform strip."""
    clicked = pyqtSignal(float)
    range_selected = pyqtSignal(float, float)
    def __init__(self, height=56, wave=False):
        super(Strip, self).__init__()
        self.wave = wave
        self.setMinimumHeight(height); self.cues = []; self.cuts = []
        self.peaks = []; self.duration = 0.0; self.position = 0.0; self.keep_only = False
    def _time_at(self, x):
        dur = max(self.duration, max([c.end for c in self.cues] + [0.0]))
        return max(0.0, min(1.0, x / float(max(self.width(), 1)))) * dur
    def mousePressEvent(self, e):
        self._press_x = e.x(); self._drag = None
    def mouseMoveEvent(self, e):
        if getattr(self, "_press_x", None) is not None and abs(e.x() - self._press_x) > 8:
            self._drag = (self._time_at(self._press_x), self._time_at(e.x())); self.update()
    def mouseReleaseEvent(self, e):
        if getattr(self, "_drag", None):
            a, b = sorted(self._drag); self._drag = None; self.update()
            self.range_selected.emit(a, b)
        elif self.duration or self.cues:
            self.clicked.emit(self._time_at(e.x()))
        self._press_x = None
    def paintEvent(self, _e):
        p = QPainter(self); w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#141722"))
        dur = max(self.duration, max([c.end for c in self.cues] + [0.001]))
        for c in self.cues:  # cue band at top, waveform below it
            p.fillRect(int(c.start / dur * w), 2, max(2, int((c.end - c.start) / dur * w)), 10,
                       QColor("#8B7CF6"))
        if self.wave and self.peaks:
            p.setPen(QColor("#38C8D8")); step = w / float(len(self.peaks))
            mid = (h + 12) / 2.0
            for i, v in enumerate(self.peaks):
                y = max(1.0, v * (h / 2 - 8))
                p.drawLine(int(i * step), int(mid - y), int(i * step), int(mid + y))
        for a, b in self.cuts:
            p.fillRect(int(a / dur * w), h - 12, max(2, int((b - a) / dur * w)), 9, QColor("#b71c1c"))
        if getattr(self, "_drag", None):
            a, b = sorted(self._drag)
            p.fillRect(int(a / dur * w), 0, max(2, int((b - a) / dur * w)), h, QColor("#F5B84C"))
        x = int(self.position / dur * w)
        p.setPen(QColor("#F5B84C")); p.drawLine(x, 0, x, h)
        p.end()

class FilmStrip(Strip):
    """Modern filmstrip: keyframe thumbnails across the timeline.
    Frames are tiny cached JPEGs; painting is pixmap blits only."""
    def __init__(self):
        super(FilmStrip, self).__init__(54)
        self.frames = []  # [(time, QPixmap)]
        self._scaled = {}; self._scaled_size = None
        self.setToolTip("لقطات من الفيديو — دوس أو اسحب للتنقل")
    def set_frames(self, frames):
        self.frames = []; self._scaled = {}; self._scaled_size = None
        for t, img in frames or []:
            pix = QPixmap()
            if pix.loadFromData(img) and not pix.isNull():
                self.frames.append((t, pix))
        self.update()
    def nearest(self, t):
        if not self.frames:
            return None
        return min(self.frames, key=lambda f: abs(f[0] - t))[1]
    def paintEvent(self, _e):
        p = QPainter(self); w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#141722"))
        dur = max(self.duration, 0.001)
        if self.frames:
            seg = w / float(len(self.frames))
            tw, th = max(2, int(seg) - 2), h - 14
            if self._scaled_size != (tw, th, len(self.frames)):
                self._scaled = {i: pix.scaled(tw, th, Qt.IgnoreAspectRatio,
                                              Qt.FastTransformation)
                                for i, (_t, pix) in enumerate(self.frames)}
                self._scaled_size = (tw, th, len(self.frames))
            for i in range(len(self.frames)):
                pix = self._scaled.get(i)
                if pix is not None:
                    p.drawPixmap(int(i * seg) + 1, 2, pix)
        else:
            p.setPen(QColor("#767D9C")); p.setFont(QFont("Tahoma", 11))
            p.drawText(self.rect(), Qt.AlignCenter, "لقطات الفيديو بتتجهز…")
        for c in self.cues:
            p.fillRect(int(c.start / dur * w), h - 10,
                       max(2, int((c.end - c.start) / dur * w)), 6,
                       QColor("#8B7CF6"))
        for a, b in self.cuts:
            p.fillRect(int(a / dur * w), h - 10,
                       max(2, int((b - a) / dur * w)), 6, QColor("#F26D6D"))
        x = int(self.position / dur * w)
        p.setPen(QPen(QColor("#F5B84C"), 2)); p.drawLine(x, 0, x, h)
        p.end()

class Main(QMainWindow):
    def __init__(self):
        super(Main, self).__init__()
        self.setWindowTitle("Frame Studio Native — استوديو الترجمة (أوفلاين)")
        self.resize(1180, 740)
        self.setLayoutDirection(Qt.RightToLeft)
        self.video = ""; self.duration = 0.0; self.position = 0.0
        self.cues = []; self.cuts = []; self.undo_stack = []; self.peaks = []
        self.play_proc = None; self.play_started = 0.0; self.mark_in = None; self.mark_out = None
        self.bridge = Bridge(); self.bridge.done.connect(lambda fn: fn())
        self.settings = helpers.Settings(); self.cache = helpers.Cache(self.settings.dir)
        if not self.settings.get("look_studio_131"):
            self.settings.set("theme", "studio")
            self.settings.set("look_studio_131", True)
        self._workers = []; self._resume = {}; self._open_gen = 0
        self.setAcceptDrops(True)
        self._build(); self._load_autosave(); self.refresh()
        self.timer = QTimer(self); self.timer.timeout.connect(self._tick); self.timer.start(200)

    # ---------- layout: UI-UX-SIMPLE (3 steps, one primary) ----------
    def _t(self):
        return helpers.THEMES.get(self.settings.get("theme", "studio"), helpers.THEMES["studio"])
    def _scale(self):
        try: return float(self.settings.get("font_scale", 1.0))
        except Exception: return 1.0
    def _lang(self):
        return self.settings.get("lang", "ar")
    def tr(self, key):
        return helpers.tr(self._lang(), key)
    def _stylesheet(self):
        t, s = self._t(), self._scale()
        return (
          "QWidget{background:%(bg)s; color:%(ink)s; font-family:Tahoma,'Segoe UI',Arial; font-size:%(body)dpx;}"
          "QPushButton{background:%(panel2)s; color:%(ink)s; border:1px solid %(border)s;"
          " border-radius:9px; padding:8px 14px; min-height:32px; font-weight:bold;}"
          "QPushButton:hover{border-color:%(primary)s;}"
          "QPushButton:focus{border:2px solid %(accent2)s;}"
          "QPushButton#primary{background:qlineargradient(x1:0,y1:0,x2:1,y2:1,"
          " stop:0 %(primary)s, stop:1 %(primary_dark)s); color:white; border:none;"
          " font-size:%(big)dpx; font-weight:bold; min-height:52px; border-radius:12px;}"
          "QPushButton#accent{background:qlineargradient(x1:0,y1:0,x2:1,y2:1,"
          " stop:0 %(accent2)s, stop:1 %(accent2_dark)s); color:#06222A; border:none;"
          " font-size:%(big)dpx; font-weight:bold; min-height:52px; border-radius:12px;}"
          "QPushButton#playbtn{background:%(primary)s; color:white; border:none;"
          " border-radius:24px; font-size:%(body)dpx; font-weight:bold;}"
          "QPushButton#danger{color:%(danger)s; border:1px solid %(danger)s; background:%(surface)s;}"
          "QTableView{background:%(dim)s; border:1px solid %(border)s; border-radius:14px;"
          " gridline-color:transparent; selection-background-color:transparent;"
          " selection-color:%(ink)s; outline:none;}"
          "QTextEdit,QLineEdit{background:%(surface)s; color:%(ink)s; border:1px solid %(border)s;"
          " border-radius:9px; padding:8px; font-size:%(body)dpx;}"
          "QTextEdit:focus,QLineEdit:focus{border:2px solid %(accent2)s;}"
          "QMenu{background:%(panel2)s; color:%(ink)s; border:1px solid %(border)s; border-radius:9px;}"
          "QMenu::item{padding:10px 22px; border-radius:7px;} QMenu::item:selected{background:%(chip)s;}"
          "QDialog{background:%(bg)s; color:%(ink)s;}"
          "QSlider::groove:horizontal{height:8px; background:%(panel2)s; border-radius:4px;}"
          "QSlider::sub-page:horizontal{background:%(primary)s; border-radius:4px;}"
          "QSlider::handle:horizontal{background:%(primary)s; width:20px; height:20px;"
          " margin:-7px 0; border-radius:10px; border:2px solid %(ink)s;}"
          "QProgressBar{background:%(dim)s; border:none; border-radius:6px;}"
          "QProgressBar::chunk{background:%(primary)s; border-radius:6px;}"
          "QStatusBar{background:%(bg)s; color:%(muted)s;}"
          "QScrollBar:vertical{background:%(dim)s; width:12px; border-radius:6px;}"
          "QScrollBar::handle:vertical{background:%(border)s; border-radius:6px; min-height:30px;}"
        ) % dict(t, body=int(15 * s), big=int(19 * s))
    def _build(self):
        self.setMinimumSize(1024, 600)
        root = QWidget(); self.setCentralWidget(root); self.root = root
        lay = QVBoxLayout(root); lay.setContentsMargins(14, 10, 14, 8); lay.setSpacing(8)
        # title bar: title + offline badge | undo + more + help
        top = QHBoxLayout()
        self.title_lbl = QLabel(); self.title_lbl.setStyleSheet("font-size:20px; font-weight:bold;")
        top.addWidget(self.title_lbl)
        self.badge = QLabel(); top.addWidget(self.badge)
        top.addStretch(1)
        self.undo_btn = QPushButton(); self.undo_btn.clicked.connect(self.undo); top.addWidget(self.undo_btn)
        self.more_btn = QPushButton(); self.more_btn.setMinimumHeight(44)
        self.more_btn.clicked.connect(self.show_more_menu); top.addWidget(self.more_btn)
        self.help_btn = QPushButton(); self.help_btn.clicked.connect(self.show_help_menu); top.addWidget(self.help_btn)
        lay.addLayout(top)
        # step bar
        steps = QHBoxLayout(); steps.setSpacing(8); self.step_lbls = []
        for i in range(3):
            lab = QLabel(); lab.setAlignment(Qt.AlignCenter); lab.setMinimumHeight(44)
            self.step_lbls.append(lab); steps.addWidget(lab, 1)
        lay.addLayout(steps)
        # ---- home (empty) panel ----
        self.home = QWidget(); hl = QVBoxLayout(self.home); hl.setSpacing(12)
        self.home_zone = QLabel(); self.home_zone.setAlignment(Qt.AlignCenter); self.home_zone.setWordWrap(True)
        self.home_zone.setMinimumHeight(170); hl.addWidget(self.home_zone, 1)
        self.home_open = QPushButton(); self.home_open.setObjectName("primary")
        self.home_open.clicked.connect(self.open_video); hl.addWidget(self.home_open)
        home_row = QHBoxLayout()
        self.home_subs = QPushButton("افتح ترجمة جاهزة"); self.home_subs.clicked.connect(self.open_subs)
        self.home_sample = QPushButton(); self.home_sample.clicked.connect(self.open_sample)
        self.home_recent = QPushButton(); self.home_recent.clicked.connect(
            lambda: self.show_menu(self.recent_menu(), self.home_recent))
        for b in (self.home_subs, self.home_sample, self.home_recent):
            b.setMinimumHeight(48); home_row.addWidget(b)
        hl.addLayout(home_row); lay.addWidget(self.home, 1)
        # ---- main split: video (RTL start = right) + cues ----
        self.split = QSplitter(Qt.Horizontal); lay.addWidget(self.split, 1)
        left = QWidget(); ll = QVBoxLayout(left); ll.setContentsMargins(0, 0, 0, 0); ll.setSpacing(8)
        self.preview = QLabel(); self.preview.setAlignment(Qt.AlignCenter); self.preview.setWordWrap(True)
        self.preview.setMinimumHeight(140); ll.addWidget(self.preview, 1)
        self.cue_now = QLabel(""); self.cue_now.setAlignment(Qt.AlignCenter); self.cue_now.setWordWrap(True)
        self.cue_now.setMinimumHeight(40); ll.addWidget(self.cue_now)
        ctl = QHBoxLayout()
        self.play_btn = QPushButton(); self.play_btn.setObjectName("playbtn"); self.play_btn.setMinimumSize(110, 48)
        self.play_btn.clicked.connect(self.toggle_play); ctl.addWidget(self.play_btn)
        self.time_lbl = QLabel("00:00:00.0 / 00:00:00.0")
        self.time_lbl.setLayoutDirection(Qt.LeftToRight); ctl.addWidget(self.time_lbl)
        ctl.addStretch(1); ll.addLayout(ctl)
        self.seek = QSlider(Qt.Horizontal); self.seek.setRange(0, 1000)
        self.seek.setLayoutDirection(Qt.LeftToRight)  # timeline always LTR
        self.seek.sliderMoved.connect(self.on_seek); ll.addWidget(self.seek)
        self.timeline = Strip(44); self.timeline.clicked.connect(self.seek_to)
        self.timeline.range_selected.connect(self.cue_from_range)
        self.wave = Strip(56, wave=True); self.wave.clicked.connect(self.seek_to)
        self.wave.range_selected.connect(self.cue_from_range)
        self.timeline.setVisible(False); self.wave.setVisible(False)
        self.film = FilmStrip(); self.film.setVisible(False)
        self.film.clicked.connect(self.seek_to)
        self.film.range_selected.connect(self.cue_from_range)
        ll.addWidget(self.film)
        ll.addWidget(self.timeline); ll.addWidget(self.wave)
        self.primary_btn = QPushButton(); self.primary_btn.setObjectName("primary")
        self.primary_btn.clicked.connect(self.primary_action); ll.addWidget(self.primary_btn)
        self.secondary_btn = QPushButton(); self.secondary_btn.setMinimumHeight(44)
        self.secondary_btn.clicked.connect(self.secondary_action); ll.addWidget(self.secondary_btn)
        self.split.addWidget(left)
        right = QWidget(); rl = QVBoxLayout(right); rl.setContentsMargins(0, 0, 0, 0); rl.setSpacing(8)
        self.cues_lbl = QLabel(); rl.addWidget(self.cues_lbl)
        self.cue_model = CueModel()
        self.table = QTableView(); self.table.setModel(self.cue_model)
        self.delegate = CueDelegate(self._t, self._scale); self.table.setItemDelegate(self.delegate)
        self.table.setColumnWidth(0, 86); self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setVisible(False); self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setShowGrid(False)
        self.table.selectionModel().selectionChanged.connect(lambda *_a: self.on_select(user=True))
        self.table.setAcceptDrops(True)
        self.table.dragEnterEvent = self.dragEnterEvent
        self.table.dropEvent = self.dropEvent
        rl.addWidget(self.table, 1)
        self.empty_cues_lbl = QLabel(); self.empty_cues_lbl.setWordWrap(True)
        self.empty_cues_lbl.setAlignment(Qt.AlignCenter); rl.addWidget(self.empty_cues_lbl)
        self.text_edit = QTextEdit(); self.text_edit.setMaximumHeight(62)
        self.text_edit.installEventFilter(self); rl.addWidget(self.text_edit)
        row = QHBoxLayout()
        self.new_cue_btn = QPushButton(); self.new_cue_btn.clicked.connect(self.add_cue)
        self.del_cue_btn = QPushButton(); self.del_cue_btn.setObjectName("danger")
        self.del_cue_btn.clicked.connect(self.delete_cue)
        for b in (self.new_cue_btn, self.del_cue_btn):
            b.setMinimumHeight(48); row.addWidget(b)
        rl.addLayout(row)
        self.split.addWidget(right); self.split.setSizes([640, 500])
        # hidden timing fields (used by timing dialog / apply_edit)
        self.start_edit = QLineEdit(root); self.end_edit = QLineEdit(root)
        self.start_edit.setVisible(False); self.end_edit.setVisible(False)
        self.keep_only = QCheckBox(root); self.keep_only.setVisible(False)
        self.cuts_lbl = QLabel(""); self.cuts_lbl.setVisible(False); lay.addWidget(self.cuts_lbl)
        prog_row = QHBoxLayout()
        self.progress_lbl = QLabel("بيفتح الفيديو…"); self.progress_lbl.setVisible(False)
        prog_row.addWidget(self.progress_lbl)
        self.progress = QProgressBar(); self.progress.setRange(0, 0)
        self.progress.setVisible(False); self.progress.setMaximumHeight(14); prog_row.addWidget(self.progress, 1)
        self.cancel_btn = QPushButton("وقّف"); self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._cancel_open); prog_row.addWidget(self.cancel_btn)
        lay.addLayout(prog_row)
        self.drop_hint = QLabel(); self.drop_hint.setAlignment(Qt.AlignCenter); self.drop_hint.setWordWrap(True)
        self.drop_hint.setVisible(False); lay.addWidget(self.drop_hint)
        self.toast_lbl = QLabel(""); self.toast_lbl.setAlignment(Qt.AlignCenter)
        self.toast_lbl.setVisible(False); lay.addWidget(self.toast_lbl)
        self._toast_timer = QTimer(self); self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(lambda: self.toast_lbl.setVisible(False))
        self._install_shortcuts(); self.retranslate(); self.apply_theme()
    def _install_shortcuts(self):
        def sc(keys, fn):
            s = QShortcut(QKeySequence(keys), self); s.activated.connect(fn); return s
        sc("Ctrl+Z", self.undo); sc("Ctrl+O", self.open_video)
        sc("Ctrl+S", self.export_sheet); sc("Ctrl+E", self.export_sheet)
        sc("Right", lambda: self.seek_to(min(self.position + 5, self.duration or 1e9)))
        sc("Left", lambda: self.seek_to(max(0.0, self.position - 5)))
        sc("Down", lambda: self._step_cue(1)); sc("Up", lambda: self._step_cue(-1))
        sc("I", lambda: self.mark(True)); sc("O", lambda: self.mark(False))
    def _step_cue(self, d):
        if not self.cues: return
        i = self.selected(); i = 0 if i is None else max(0, min(len(self.cues) - 1, i + d))
        self.select_row(i); self.seek_to(self.cues[i].start)
    def eventFilter(self, obj, event):
        # Enter in edit box applies; Space toggles play outside text fields
        if obj is self.text_edit and event.type() == QEvent.KeyPress:
            if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (event.modifiers() & Qt.ShiftModifier):
                self.apply_edit(); return True
        if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Space:
            focus = QApplication.focusWidget()
            if not isinstance(focus, (QTextEdit, QLineEdit)):
                self.toggle_play(); return True
        return QMainWindow.eventFilter(self, obj, event)
    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Space:
            focus = QApplication.focusWidget()
            if not isinstance(focus, (QTextEdit, QLineEdit)):
                self.toggle_play(); return
        QMainWindow.keyPressEvent(self, event)
    def toggle_play(self):
        if self.play_proc: self.stop_play(); self.say("وقف")
        else: self.play()
    def apply_theme(self):
        t = self._t(); qss = self._stylesheet()
        self.root.setStyleSheet(qss)
        app = QApplication.instance()
        if app is not None: app.setStyleSheet(qss)  # dialogs/menus too
        self.badge.setStyleSheet("background:%s; color:%s; font-weight:bold; padding:6px 12px;"
                               "border-radius:12px;" % (t["chip"], t["primary_ink"]))
        self.preview.setStyleSheet("background:%s; color:#EEF0F8; font-size:17px;"
          "border:1px solid %s; border-radius:14px;" % (t["video"], t["border"]))
        self.cue_now.setStyleSheet("background:rgba(0,0,0,0.75); color:white; font-size:%dpx;"
          "font-weight:bold; padding:8px; border-radius:10px;" % int(19 * self._scale()))
        self.home_zone.setStyleSheet(
          "background:qradialgradient(cx:0.5, cy:0, radius:0.9, fx:0.5, fy:0,"
          " stop:0 %s, stop:1 %s); color:%s; font-size:20px; font-weight:bold;"
          "border:2px dashed %s; border-radius:16px; padding:24px;"
          % (t["chip"], t["surface"], t["muted"], t["primary"]))
        self.drop_hint.setStyleSheet("background:%s; color:%s; font-size:19px; font-weight:bold;"
          "padding:14px; border:2px dashed %s; border-radius:12px;" % (t["cue_hi"], t["ink"], t["primary"]))
        self.toast_lbl.setStyleSheet("background:%s; color:%s; font-size:16px; font-weight:bold;"
          "padding:10px; border-radius:10px;" % (t["chip"], t["primary_ink"]))
        self.cue_model.hi = QColor(t["cue_hi"]); self.cue_model.ink = QColor(t["ink"])
        self.table.verticalHeader().setDefaultSectionSize(int(48 * self._scale()))
        self._update_steps()
    def retranslate(self):
        ar = self._lang() == "ar"
        self.setLayoutDirection(Qt.RightToLeft if ar else Qt.LeftToRight)
        self.delegate.lang = self._lang()
        self.setWindowTitle("Frame Studio — استوديو الترجمة" if ar else "Frame Studio — Subtitles")
        t = self._t()
        if ar:
            self.title_lbl.setText(
              '%s <span style="color:%s">|</span> '
              '<span style="color:%s">Frame</span> '
              '<span style="color:%s">Studio</span>'
              % (self.tr("title"), t["faint"], t["primary"], t["accent2"]))
        else:
            self.title_lbl.setText(
              '<span style="color:%s">Frame</span> '
              '<span style="color:%s">Studio</span> · %s'
              % (t["primary"], t["accent2"], self.tr("title")))
        self.badge.setText("● " + self.tr("offline"))
        self.undo_btn.setText(self.tr("undo")); self.more_btn.setText(self.tr("more"))
        self.help_btn.setText(self.tr("help"))
        for i, key in enumerate(("step1", "step2", "step3")):
            self.step_lbls[i].setText(self.tr(key))
        self.home_zone.setText(self.tr("empty_home"))
        self.home_open.setText(self.tr("open_video"))
        self.home_sample.setText(self.tr("try_sample")); self.home_recent.setText(self.tr("recent"))
        self.home_subs.setText("افتح ترجمة جاهزة" if ar else "Open existing subtitles")
        self.preview.setText("افتح فيديو عشان يظهر هنا" if ar else "Open a video to see it here")
        self.play_btn.setText(self.tr("play"))
        self.new_cue_btn.setText(self.tr("new_cue")); self.del_cue_btn.setText(self.tr("delete_cue"))
        self.empty_cues_lbl.setText(self.tr("empty_cues"))
        self.drop_hint.setText("سيب الفيديو هنا — أو فيديو وترجمة مع بعض، أو مجلد كامل" if ar
                               else "Drop video here — or video + subtitles, or a whole folder")
        self._update_steps()
    def current_step(self):
        if not self.video and not self.cues: return 1
        if not self.cues: return 2
        return 3
    def _update_steps(self):
        if not hasattr(self, "step_lbls"): return
        t = self._t(); cur = self.current_step()
        for i, lab in enumerate(self.step_lbls, 1):
            if i == cur:
                style = "background:%s; color:white;" % t["primary"]
            elif i < cur:
                style = "background:%s; color:%s;" % (t["chip"], t["accent2"])
            else:
                style = "background:%s; color:%s;" % (t["dim"], t["muted"])
            lab.setStyleSheet(style + "font-size:18px; font-weight:bold; border-radius:14px; padding:8px;")
        # one primary button follows the step; the other action demotes
        if cur == 1:
            self._btn(self.primary_btn, self.tr("open_video")); self._btn(self.secondary_btn, self.tr("try_sample"))
        elif cur == 2:
            self._btn(self.primary_btn, self.tr("listen")); self._btn(self.secondary_btn, self.tr("open_video"))
        else:
            self._btn(self.primary_btn, self.tr("export")); self._btn(self.secondary_btn, self.tr("listen"))
        self.primary_btn.setObjectName("accent" if cur == 3 else "primary")
        self.primary_btn.style().unpolish(self.primary_btn)
        self.primary_btn.style().polish(self.primary_btn)
        home = cur == 1
        self.home.setVisible(home); self.split.setVisible(not home)
        self.empty_cues_lbl.setVisible(not self.cues)
        self.cues_lbl.setText("%s: %s" % (self.tr("cues"),
            helpers.arabic_digits(len(self.cues)) if self._lang() == "ar" else len(self.cues)))
    def _btn(self, btn, text):
        btn.setText(text.replace("&", "&&"))
    def primary_action(self):
        step = self.current_step()
        if step == 1: self.open_video()
        elif step == 2: self.auto_subtitles()
        else: self.export_sheet()
    def secondary_action(self):
        step = self.current_step()
        if step == 1: self.open_sample()
        elif step == 2: self.open_video()
        else: self.auto_subtitles()
    def toast(self, msg):
        self.toast_lbl.setText(msg); self.toast_lbl.setVisible(True)
        self._toast_timer.start(3500); self.say(msg)
    def confirm(self, title, msg, verb):
        """Verb-labelled confirm: buttons restate the answer, never Yes/No."""
        box = QMessageBox(self); box.setWindowTitle(title); box.setText(msg)
        yes = box.addButton(verb, QMessageBox.AcceptRole)
        box.addButton("إلغاء — ما تغيّرش حاجة", QMessageBox.RejectRole)
        box.exec_(); return box.clickedButton() is yes
    def show_menu(self, menu, btn):
        """Popup clamped on-screen; never an invisible modal grab."""
        from PyQt5.QtCore import QPoint
        menu.adjustSize()
        pos = btn.mapToGlobal(btn.rect().bottomLeft())
        screen = QApplication.desktop().availableGeometry(btn)
        x = max(screen.left() + 4,
                min(pos.x(), screen.right() - menu.width() - 4))
        y = max(screen.top() + 4,
                min(pos.y(), screen.bottom() - menu.height() - 4))
        menu.exec_(QPoint(x, y))
    def show_error(self, detail=""):
        """Direct Arabic error dialog with copy-report button.
        Never a dead-end pointing at the Help tab."""
        if getattr(self, "_error_open", False):
            return
        self._error_open = True
        try:
            box = QMessageBox(self); box.setWindowTitle("حصلت مشكلة")
            box.setText("حصلت مشكلة صغيرة وشغلك محفوظ.\n"
                        "دوس «نسخ التقرير» وابعت النص اللي اتنسخ، "
                        "وهنعرف السبب على طول."
                        + ("\n\n" + detail if detail else ""))
            copy = box.addButton("نسخ التقرير", QMessageBox.ActionRole)
            box.addButton("تمام، كمّل", QMessageBox.AcceptRole)
            box.exec_()
            if box.clickedButton() is copy:
                self.copy_error_report()
        finally:
            self._error_open = False
    # ---- أدوات أكثر / help menus ----
    def show_more_menu(self):
        menu = QMenu(self); ar = self._lang() == "ar"
        def sec(title): menu.addSection(title)
        def act(label, fn):
            a = menu.addAction(label); a.triggered.connect(fn); return a
        sec("الترجمة" if ar else "Subtitles")
        act("افتح ترجمة جاهزة", self.open_subs); act("احفظ / صدّر الترجمة", self.export_sheet)
        act("بحث واستبدال", self.search_replace); act("توقيت السطر", self.timing_dialog)
        act("اقسم السطر", self.split_cue); act("ادمج مع اللي بعده", self.merge_cue)
        act("جودة الترجمة وإصلاحها", self.quality_dialog)
        sec("الفيديو والقص" if ar else "Video & cuts")
        act("بداية قطع (I)", lambda: self.mark(True)); act("نهاية قطع (O)", lambda: self.mark(False))
        act("أضف القطع", self.add_cut)
        keep = act("الاحتفاظ بالمحدد فقط", lambda: self.keep_only.setChecked(not self.keep_only.isChecked()))
        keep.setCheckable(True); keep.setChecked(self.keep_only.isChecked())
        act("صدّر الفيديو المقطوع", self.export_video)
        wave = act("الموجة الصوتية والتايملاين", self.toggle_wave)
        wave.setCheckable(True); wave.setChecked(self.wave.isVisible())
        act("اقترح صمت", self.suggest_silence); act("تحسين التوقيت", self.improve_timing)
        act("جهّز للنشر", self.publish_dialog)
        act("عالج مجلد كامل (إصلاح وتصدير)", self.batch_dialog)
        sec("السماع والذكاء" if ar else "Listening")
        act("اسمع واكتب (أوفلاين / Gemini)", self.auto_subtitles)
        act("إعدادات مفتاح Gemini", self.key_dialog)
        sec("البرنامج" if ar else "Program")
        act("آخر فيديوهات", lambda: self.show_menu(self.recent_menu(), self.more_btn))
        act("جرّب بمثال", self.open_sample)
        act("الإعدادات (مظهر / خط / لغة)", self.settings_dialog)
        act("اختصارات لوحة المفاتيح", self.shortcuts_dialog)
        act("عن البرنامج والتشخيص", self.about_dialog)
        act("فحص تحديثات (رابط بس)", self.check_updates)
        self.show_menu(menu, self.more_btn)
    def show_help_menu(self):
        menu = QMenu(self)
        a = menu.addAction(self.tr("tour")); a.triggered.connect(self.start_tour)
        a = menu.addAction("اختصارات لوحة المفاتيح"); a.triggered.connect(self.shortcuts_dialog)
        a = menu.addAction("جرّب بمثال"); a.triggered.connect(self.open_sample)
        a = menu.addAction("نسخ تقرير خطأ (من غير مفتاح ولا نص ترجمة)"); a.triggered.connect(self.copy_error_report)
        a = menu.addAction("عن البرنامج"); a.triggered.connect(self.about_dialog)
        self.show_menu(menu, self.help_btn)
    def toggle_wave(self):
        show = not self.wave.isVisible()
        self.wave.setVisible(show); self.timeline.setVisible(show)
        if show and not self.peaks: self.compute_wave()
    def timing_dialog(self):
        i = self.selected()
        if i is None: self.toast("اختار سطر الأول"); return
        c = self.cues[i]; dlg = QDialog(self); dlg.setWindowTitle("توقيت السطر")
        lay = QVBoxLayout(dlg)
        row = QHBoxLayout(); row.addWidget(QLabel("من"))
        start = QLineEdit(core.fmt_time(c.start)); row.addWidget(start)
        row.addWidget(QLabel("إلى")); end = QLineEdit(core.fmt_time(c.end)); row.addWidget(end)
        lay.addLayout(row)
        nudges = QHBoxLayout()
        for label, d in (("بدري ٠٫١", -0.1), ("متأخر ٠٫١", 0.1)):
            b = QPushButton(label)
            b.clicked.connect(lambda _c=False, d=d: (self.nudge(d), dlg.accept())); nudges.addWidget(b)
        lay.addLayout(nudges)
        apply_btn = QPushButton("طبّق التوقيت"); apply_btn.setObjectName("primary")
        def do_apply():
            self.start_edit.setText(start.text()); self.end_edit.setText(end.text())
            self.apply_edit(); dlg.accept()
        apply_btn.clicked.connect(do_apply); lay.addWidget(apply_btn); dlg.exec_()
    def settings_dialog(self):
        dlg = QDialog(self); dlg.setWindowTitle("الإعدادات"); dlg.resize(460, 420)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("المظهر")); theme_row = QHBoxLayout()
        for val, label in (("studio", "استوديو (شكل الويب)"), ("light", "فاتح"), ("dark", "غامق")):
            rb = QRadioButton(label); rb.setChecked(self.settings.get("theme") == val)
            rb.toggled.connect(lambda on, v=val: on and (self.settings.set("theme", v), self.apply_theme()))
            theme_row.addWidget(rb)
        lay.addLayout(theme_row)
        lay.addWidget(QLabel("حجم الخط")); font_row = QHBoxLayout()
        for val, label in ((0.9, "صغير"), (1.0, "عادي"), (1.15, "كبير"), (1.3, "كبير جدًا")):
            rb = QRadioButton(label); rb.setChecked(abs(self._scale() - val) < 0.01)
            rb.toggled.connect(lambda on, v=val: on and (self.settings.set("font_scale", v),
                                                         self.apply_theme(), self.refresh()))
            font_row.addWidget(rb)
        lay.addLayout(font_row)
        lay.addWidget(QLabel("اللغة / Language")); lang_row = QHBoxLayout()
        for val, label in (("ar", "عربي"), ("en", "English")):
            rb = QRadioButton(label); rb.setChecked(self._lang() == val)
            rb.toggled.connect(lambda on, v=val: on and (self.settings.set("lang", v),
                                                         self.retranslate(), self.refresh()))
            lang_row.addWidget(rb)
        lay.addLayout(lang_row)
        lite = QCheckBox("وضع خفيف (من غير موجة تلقائية — أسرع على الأجهزة القديمة)")
        lite.setChecked(bool(self.settings.get("lite")))
        lite.toggled.connect(lambda on: self.settings.set("lite", bool(on))); lay.addWidget(lite)
        note = QLabel("الإعدادات بتتحفظ " + ("جنب البرنامج (وضع محمول)" if helpers.is_portable()
                                             else "في مجلد بيانات البرنامج"))
        note.setWordWrap(True); lay.addWidget(note)
        close = QPushButton("تمام"); close.setObjectName("primary"); close.clicked.connect(dlg.accept)
        lay.addWidget(close); dlg.exec_()
    def shortcuts_dialog(self):
        rows = [("مسافة", "شغّل / وقّف"), ("Ctrl+O", "افتح فيديو"), ("Ctrl+S / Ctrl+E", "صدّر الترجمة"),
                ("Ctrl+Z", "تراجع"), ("← / →", "٥ ثواني ورا / قدام"),
                ("↑ / ↓", "السطر اللي قبله / بعده"), ("Enter في صندوق التعديل", "طبّق التعديل"),
                ("I / O", "بداية / نهاية قطع"), ("Esc", "اقفل الورقة")]
        dlg = QDialog(self); dlg.setWindowTitle("اختصارات لوحة المفاتيح"); dlg.resize(440, 420)
        lay = QVBoxLayout(dlg)
        for key, what in rows:
            lab = QLabel("<b>%s</b> — %s" % (key, what)); lab.setMinimumHeight(34); lay.addWidget(lab)
        close = QPushButton("تمام"); close.setObjectName("primary"); close.clicked.connect(dlg.accept)
        lay.addWidget(close); dlg.exec_()
    def key_dialog(self):
        dlg = QDialog(self); dlg.setWindowTitle("مفتاح Gemini (اختياري — أونلاين)"); dlg.resize(500, 300)
        lay = QVBoxLayout(dlg)
        has = bool(transcribe.saved_gemini_key())
        info = QLabel(("المفتاح محفوظ عندك على الجهاز." if has else "لسه مفيش مفتاح محفوظ.") +
                    "\nالبرنامج بيشتغل أوفلاين من غيره. المفتاح بيتحفظ على جهازك بس،"
                    " ومش بيظهر ولا بيتبعت لأي حد غير جوجل وقت ما تختار السماع الأونلاين بنفسك.")
        info.setWordWrap(True); lay.addWidget(info)
        field = QLineEdit(); field.setEchoMode(QLineEdit.Password)
        field.setPlaceholderText("الصق المفتاح هنا"); lay.addWidget(field)
        save = QPushButton("احفظ المفتاح"); save.setObjectName("primary")
        def do_save():
            key = field.text().strip()
            if not key: self.toast("الصق المفتاح الأول"); return
            ok = transcribe.save_gemini_key(key); field.clear()
            self.toast("اتحفظ المفتاح على جهازك" if ok else "ما قدرتش أحفظ المفتاح")
            dlg.accept()
        save.clicked.connect(do_save); lay.addWidget(save); dlg.exec_()
    def export_sheet(self):
        if not self.cues:
            self.toast("مفيش ترجمة لسه — دوس «اسمع واكتب» الأول"); return
        dlg = QDialog(self); dlg.setWindowTitle("صدّر الترجمة"); dlg.resize(520, 430)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("اختر الصيغة:"))
        fmt = {"v": "srt"}; group = QButtonGroup(dlg)
        for val, label in (("srt", "SRT (الأشهر — يوتيوب وأغلب المشغلات)"),
                           ("vtt", "VTT (مواقع الويب)"), ("txt", "نص عادي (من غير توقيتات)"),
                           ("ass", "ASS (تنسيق متقدم)")):
            rb = QRadioButton(label); rb.setChecked(val == "srt"); rb.setMinimumHeight(44)
            rb.toggled.connect(lambda on, v=val: on and fmt.update(v=v))
            group.addButton(rb); lay.addWidget(rb)
        dest = {"v": "beside"}; dgroup = QButtonGroup(dlg)
        lay.addWidget(QLabel("يتحفظ فين؟"))
        for val, label in (("beside", "جنب الفيديو (نفس المجلد)"), ("choose", "أختار المكان بنفسي")):
            rb = QRadioButton(label); rb.setChecked(val == "beside"); rb.setMinimumHeight(40)
            rb.toggled.connect(lambda on, v=val: on and dest.update(v=v))
            dgroup.addButton(rb); lay.addWidget(rb)
        go = QPushButton("صدّر دلوقتي"); go.setObjectName("primary")
        def do_export():
            dlg.accept(); self.do_export(fmt["v"], dest["v"])
        go.clicked.connect(do_export); lay.addWidget(go); dlg.exec_()
    def do_export(self, fmt="srt", dest="beside"):
        if not self.cues: return None
        if dest == "beside" and self.video:
            base = os.path.splitext(self.video)[0]
            path = base + "." + fmt
            same = os.path.abspath(path) == os.path.abspath(getattr(self, "sub_path", "") or "/none")
            if os.path.exists(path) and not same and not self.confirm("الملف موجود",
                  "في ملف بنفس الاسم جنب الفيديو. أستبدله؟", "استبدل الملف القديم"):
                return None
        else:
            path, _ = QFileDialog.getSaveFileName(self, "احفظ الترجمة", "subtitles." + fmt,
                                                "Subtitles (*.%s)" % fmt)
            if not path: return None
        cues = self.cues
        if self.cuts and self.confirm("القطوع",
              "تظبط التوقيتات على الفيديو بعد القطع؟", "ظبّطها على الفيديو المقطوع"):
            cues = core.shift_cues_through_cuts(cues, core.kept_segments(
                self.cuts, self.duration, self.keep_only.isChecked()))
        with open(path, "w", encoding="utf-8") as f:
            f.write(core.export_subtitles(cues, fmt))
        self.toast("تمام — اتصدّرت الترجمة: %s" % os.path.basename(path))
        self._last_export = path
        return path
    def save_subs(self):
        self.export_sheet()

    # ---- quality / publish / about / report (expanded in later rounds) ----
    def quality_dialog(self):
        if not self.cues:
            self.toast("مفيش ترجمة لسه عشان أقيّمها"); return
        rep = helpers.quality_report(self.cues); iss = rep["issues"]
        dlg = QDialog(self); dlg.setWindowTitle("جودة الترجمة"); dlg.resize(480, 380)
        lay = QVBoxLayout(dlg)
        score = QLabel("النتيجة: %s من ١٠٠" % helpers.arabic_digits(rep["score"]))
        score.setStyleSheet("font-size:26px; font-weight:bold;"); score.setAlignment(Qt.AlignCenter)
        lay.addWidget(score)
        lines = [("سطور متداخلة في الوقت", iss["overlap"]), ("سطور طويلة", iss["long_line"]),
                 ("سريعة على القراءة", iss["fast"]), ("قصيرة جدًا", iss["short"]),
                 ("فاضية", iss["empty"])]
        for label, n in lines:
            lab = QLabel("%s: %s" % (label, helpers.arabic_digits(n))); lab.setMinimumHeight(32)
            lay.addWidget(lab)
        fix = QPushButton("صلّح الكل تلقائيًا (النص مش هيتغير)"); fix.setObjectName("primary")
        def do_fix():
            self.snapshot(); self.cues, changed = helpers.fix_all(self.cues)
            self.refresh(); dlg.accept()
            self.toast("اتصلّح %s سطر — تقدر تتراجع" % helpers.arabic_digits(changed))
        fix.clicked.connect(do_fix); lay.addWidget(fix); dlg.exec_()
    def publish_dialog(self):
        if not self.cues:
            self.toast("مفيش ترجمة لسه — جهّز الترجمة الأول"); return
        dlg = QDialog(self); dlg.setWindowTitle("جهّز للنشر"); dlg.resize(500, 340)
        lay = QVBoxLayout(dlg)
        info = QLabel("هيتعمل في مجلد «جاهز-للنشر» جنب الفيديو:\n"
                    "• ملف ترجمة SRT\n• صورة مصغّرة من الفيديو\n"
                    "• فيديو ٤٨٠p والترجمة محروقة جواه (لو ffmpeg موجود)")
        info.setWordWrap(True); lay.addWidget(info)
        go = QPushButton("جهّز للنشر دلوقتي"); go.setObjectName("primary")
        go.clicked.connect(lambda: (dlg.accept(), self.do_publish())); lay.addWidget(go)
        dlg.exec_()
    def do_publish(self, out_dir=None):
        if not self.cues: return None
        base_dir = out_dir or (os.path.join(os.path.dirname(os.path.abspath(self.video)),
                                          "جاهز-للنشر") if self.video else self.settings.dir)
        try:
            if not os.path.isdir(base_dir): os.makedirs(base_dir)
        except Exception:
            self.toast("ما قدرتش أعمل مجلد النشر"); return None
        stem = os.path.splitext(os.path.basename(self.video))[0] if self.video else "subtitles"
        srt = os.path.join(base_dir, stem + ".srt")
        with open(srt, "w", encoding="utf-8") as f:
            f.write(core.to_srt(self.cues))
        made = [srt]; video, cues, pos = self.video, list(self.cues), self.position
        self.toast("بيجهّز ملفات النشر…")
        def work():
            out = []
            if video and media.ffmpeg():
                thumb = media.extract_frame(video, pos, 1280, fmt="png")
                if thumb:
                    tp = os.path.join(base_dir, stem + "-thumbnail.png")
                    with open(tp, "wb") as f: f.write(thumb)
                    out.append(tp)
                burned = os.path.join(base_dir, stem + "-480p.mp4")
                ok, _msg = media.export_cut_video(video, [(0.0, self.duration or 0)],
                                                  burned, lite=True, burn_srt=srt)
                if ok: out.append(burned)
            return out
        def done(out):
            self.toast("جاهز للنشر: %s ملف في مجلد «جاهز-للنشر»" %
                       helpers.arabic_digits(len(made) + len(out)))
            self._last_publish = made + out
        if video and media.ffmpeg():
            self.bg(work, done)
        else:
            done([])
        return base_dir
    def about_dialog(self):
        check = portable.self_check(media.tool_versions())
        dlg = QDialog(self); dlg.setWindowTitle("عن البرنامج والتشخيص"); dlg.resize(520, 440)
        lay = QVBoxLayout(dlg)
        vers = "\n".join("%s: %s" % (k, v or "غير موجود") for k, v in sorted(check["versions"].items()))
        status = "كله جاهز ✔" if check["ok"] else "في مشكلة: " + "، ".join(check["problems"])
        lab = QLabel("استوديو الترجمة — Frame Studio Native %s\n\n"
                   "برنامج ترجمة فيديو بسيط وخفيف، بيشتغل أوفلاين.\n"
                   "الحد الأدنى: Windows 7 ‏(64-bit)، رام 2GB.\n\n"
                   "الفحص الذاتي: %s\n%s\n\nمجلد البيانات: %s\n"
                   "ما تبعتش مجلد Data لحد — فيه مفتاحك لو حفظته.\n"
                   "مفتوح المصدر (GPL). شكرًا إنك بتستخدمه."
                   % (portable.VERSION, status, vers, self.settings.dir))
        lab.setWordWrap(True); lay.addWidget(lab)
        row = QHBoxLayout()
        open_data = QPushButton("افتح مجلد البيانات")
        open_data.clicked.connect(lambda: self._open_folder(self.settings.dir)); row.addWidget(open_data)
        copy = QPushButton("نسخ تقرير تشخيص")
        copy.clicked.connect(self.copy_error_report); row.addWidget(copy)
        lay.addLayout(row)
        close = QPushButton("تمام"); close.setObjectName("primary"); close.clicked.connect(dlg.accept)
        lay.addWidget(close); dlg.exec_()
    def _open_folder(self, folder):
        try:
            if sys.platform.startswith("win"):
                os.startfile(folder)
            else:
                import subprocess; subprocess.Popen(["xdg-open", folder])
        except Exception:
            self.toast(folder)
    def check_updates(self):
        self.toast("بيفحص التحديثات…")
        def work(): return portable.check_update()
        def done(res):
            tag, url = res
            if tag and tag.lstrip("v") != portable.VERSION:
                self.toast("في إصدار جديد %s — من صفحة الإصدارات: %s" % (tag, url))
            elif tag:
                self.toast("أنت على أحدث إصدار ✔")
            else:
                self.toast("ما قدرش يوصل — افتح صفحة الإصدارات: " + url)
        self.bg(work, done)
    def first_run_welcome(self):
        if self.video:  # user already opened a video; never trap them
            self.settings.set("welcome_seen", True); return
        check = portable.self_check(media.tool_versions())
        if check["ok"]:
            line = "كله جاهز ✔ — أدوات الفيديو موجودة جوه البرنامج."
        else:
            line = "في حاجة ناقصة في النسخة دي (%s). نزّل النسخة من جديد من صفحة الإصدارات." % "، ".join(check["problems"])
        if check.get("fallback"):
            line += "\nالمجلد للقراءة بس، فالإعدادات هتتحفظ في: " + self.settings.dir
        box = QMessageBox(self); box.setWindowTitle("أهلًا بيك في استوديو الترجمة")
        box.setText("١ افتح فيديو ← ٢ اسمع واكتب ← ٣ صدّر\n\n"
                    "كل حاجة جوه المجلد ده: مسحه = إزالة البرنامج.\n" + line)
        box.addButton("ابدأ", QMessageBox.AcceptRole)
        sample = box.addButton("جرّب بمثال", QMessageBox.ActionRole)
        box.exec_()
        self.settings.set("welcome_seen", True)
        if box.clickedButton() is sample:
            self.open_sample()
    def copy_error_report(self):
        report = helpers.error_report(self.settings.dir, portable.VERSION,
            {"theme": self.settings.get("theme"), "lang": self._lang(),
           "lite": self.settings.get("lite"), "ffmpeg": bool(media.ffmpeg()),
           "cues": len(self.cues)})
        QApplication.clipboard().setText(report)
        self.toast("اتنسخ تقرير الخطأ — من غير مفتاح ولا نص ترجمة")
        return report
    def cue_from_range(self, start, end):
        if end - start < 0.2: return
        self.snapshot()
        self.cues = core.sort_cues(self.cues + [core.Cue(start, end, "نص جديد")])
        self.refresh()
        for i, c in enumerate(self.cues):
            if abs(c.start - start) < 0.01:
                self.select_row(i); break
        self.text_edit.setFocus(); self.text_edit.selectAll()
        self.toast("اتعمل سطر جديد من الجزء المحدد — اكتب نصه")
    def batch_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, "اختار مجلد الفيديوهات")
        if not folder: return
        plan = helpers.batch_plan(folder)
        if not plan:
            self.toast("مفيش فيديوهات في المجلد ده"); return
        with_subs = [p for p in plan if p[1]]
        if not self.confirm("معالجة مجلد",
                "لقيت %s فيديو، منهم %s معاهم ترجمة. هصلّح كل ترجمة "
                "(تداخلات وسطور طويلة وسرعة قراءة) وأحفظها SRT جنب الفيديو. "
                "النص مش هيتغير، والملفات الأصلية مش هتتمسح."
                % (helpers.arabic_digits(len(plan)), helpers.arabic_digits(len(with_subs))),
                "عالج المجلد كله"):
            return
        self.toast("بيعالج المجلد…")
        def work():
            done, skipped = [], []
            for video, sub in plan:
                if not sub:
                    skipped.append(os.path.basename(video)); continue
                try:
                    with open(sub, "r", encoding="utf-8-sig", errors="replace") as f:
                        cues = core.parse_subtitles(f.read(), sub)
                    fixed, _changed = helpers.fix_all(cues)
                    out = os.path.splitext(video)[0] + ".srt"
                    if os.path.abspath(out) == os.path.abspath(sub):
                        out = os.path.splitext(video)[0] + ".fixed.srt"
                    with open(out, "w", encoding="utf-8") as f:
                        f.write(core.to_srt(fixed))
                    done.append(os.path.basename(out))
                except Exception:
                    skipped.append(os.path.basename(video))
            return done, skipped
        def done(res):
            done_files, skipped = res
            msg = "خلّص: اتعالج %s ملف" % helpers.arabic_digits(len(done_files))
            if skipped:
                msg += "، واتخطّى %s (من غير ترجمة)" % helpers.arabic_digits(len(skipped))
            self.toast(msg); self._last_batch = res
        self.bg(work, done)
    def open_sample(self):
        from . import sample
        video, sub = sample.ensure_sample(self.settings.dir)
        if video:
            self.open_video_path(video, sub)
            self.toast("ده مثال جاهز — جرّب تعدّل وتصدّر")
        elif sub:
            self.load_subs_path(sub); self.toast("ده مثال ترجمة جاهز")
    def start_tour(self):
        from . import tour
        tour.start(self)

    def say(self, m): self.statusBar().showMessage(m)
    def snapshot(self):
        self.undo_stack.append(([c.copy() for c in self.cues], list(self.cuts)))
        if len(self.undo_stack) > 50: self.undo_stack.pop(0)
    def undo(self):
        if self.undo_stack:
            self.cues, self.cuts = self.undo_stack.pop(); self.refresh(); self.say("↩ تم التراجع")
    def selected(self):
        r = self.table.currentIndex().row()
        return r if 0 <= r < len(self.cues) else None
    def select_row(self, i):
        if 0 <= i < len(self.cues):
            idx = self.cue_model.index(i, 0)
            from PyQt5.QtCore import QItemSelectionModel
            self.table.setCurrentIndex(idx)
            self.table.selectionModel().select(idx, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
            self.table.scrollTo(idx); self.on_select()
    def _autosave_soon(self):
        # debounce: refresh() fires constantly; writing JSON each time
        # stutters opening big cue files on old disks
        if not hasattr(self, "_autosave_timer"):
            self._autosave_timer = QTimer(self); self._autosave_timer.setSingleShot(True)
            self._autosave_timer.timeout.connect(self.autosave)
        self._autosave_timer.start(800)
    def autosave(self):
        try:
            import json as _json
            d = _json.loads(core.project_to_json(self.video, self.cues, self.cuts,
                                                 self.keep_only.isChecked()))
            d["position"] = round(self.position, 3)
            d["selected"] = self.selected()
            d["video"] = portable.tokenize(d.get("video", ""))
            d["schema_version"] = portable.SCHEMA_VERSION
            portable.atomic_write_json(
                os.path.join(self.settings.dir, "autosave", "project.json"), d)
        except Exception:
            pass
    def _load_autosave(self):
        # smart resume: video + cues + playhead + selected cue, async probe
        for cand in (os.path.join(self.settings.dir, "autosave", "project.json"),
                     os.path.join(self.settings.dir, "autosave-project.json"), AUTOSAVE):
            try:
                with open(cand, "r", encoding="utf-8") as f: text = f.read()
                self.video, self.cues, self.cuts, keep = core.project_from_json(text)
                self.video = portable.relink(self.video)
                import json as _json; d = _json.loads(text)
                self._resume = {"position": float(d.get("position", 0) or 0),
                              "selected": d.get("selected")}
                break
            except Exception:
                continue
        try: self.keep_only.setChecked(keep)
        except Exception: pass
        if self.video and os.path.isfile(self.video):
            self.position = self._resume.get("position", 0.0)
            self._probe_async(self.video, resume=True)
    def refresh(self):
        keep = self.selected()
        self.cue_model.set_cues(self.cues)
        if keep is not None and keep < len(self.cues):
            self._restoring = True
            try: self.select_row(keep)
            finally: self._restoring = False
        for strip in (self.timeline, self.wave, self.film):
            strip.cues, strip.cuts = self.cues, self.cuts
            strip.duration, strip.position = self.duration, self.position
            strip.peaks = self.peaks; strip.update()
        self.cuts_lbl.setText("القطوع: " + "، ".join(
          "%s–%s" % (core.fmt_clock(a), core.fmt_clock(b)) for a, b in self.cuts))
        self.cuts_lbl.setVisible(bool(self.cuts))
        self.film.setVisible(bool(self.video))
        self._update_steps(); self.update_time(); self._autosave_soon()
    def update_time(self):
        self.time_lbl.setText("%s / %s" % (core.fmt_clock(self.position), core.fmt_clock(self.duration)))
        cur = next((i for i, c in enumerate(self.cues)
                    if c.start <= self.position <= c.end), -1)
        self.cue_now.setText(self.cues[cur].text if cur >= 0 else "")
        if hasattr(self, "cue_model"):
            prev = self.cue_model.current; self.cue_model.set_current(cur)
            if cur >= 0 and cur != prev and self.play_proc:
                self.table.scrollTo(self.cue_model.index(cur, 0))
        if self.duration: self.seek.setValue(int(self.position / self.duration * 1000))
        for strip in (self.timeline, self.wave, self.film):
            strip.position = self.position; strip.update()
    def bg(self, work, done, busy=True):
        worker = Worker(work); self._workers.append(worker)
        if busy:
            self.progress.setVisible(True); self.progress_lbl.setVisible(True)
            self.cancel_btn.setVisible(True)
        def _done(result, w=worker):
            if w in self._workers: self._workers.remove(w)
            if not self._workers:
                self.progress.setVisible(False); self.progress_lbl.setVisible(False)
                self.cancel_btn.setVisible(False)
            if isinstance(result, tuple) and result and result[0] == "__error__":
                helpers.log_error(self.settings.dir, "worker: " + str(result[1]))
                self.show_error("ترجمتك زي ما هي، ما اتغيّرش حاجة.")
                return
            done(result)
        worker.finished_result.connect(_done); worker.start()
        return worker

    # ---------- video ----------
    def open_video(self):
        path, _ = QFileDialog.getOpenFileName(self, "افتح فيديو", "",
                  "Video (*.mp4 *.mkv *.webm *.avi *.mov *.mp3 *.wav *.m4a);;All (*)")
        if path: self.open_video_path(path)
    def _cancel_open(self):
        # ignore in-flight probe/thumb/wave results; UI stays responsive
        self._open_gen += 1
        self.progress.setVisible(False); self.progress_lbl.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.say("وقّفت الفتح — تقدر تفتح فيديو تاني")
    def open_video_path(self, path, sub_path=None):
        """Fast open: cached duration/thumb/peaks instantly; probe and
        thumbnail in PARALLEL workers; waveform lazy (only when shown),
        never blocking open. Cancel ignores stale results."""
        self._open_gen += 1; gen = self._open_gen
        tour = getattr(self, "_tour", None)
        if tour is not None:
            try: tour.finish()
            except Exception: pass
        self.video = path; self.position = 0.0; self.peaks = []
        self.film.set_frames(self.cache.get_filmstrip(path))
        self.duration = self.cache.get_duration(path) or 0.0
        self.settings.add_recent(path)
        self.progress_lbl.setText("بيفتح %s …" % os.path.basename(path))
        self.say("بيفتح %s …" % os.path.basename(path))
        cached_thumb = self.cache.get_thumb(path)
        if cached_thumb: self._show_png(cached_thumb)
        cached_peaks = self.cache.get_peaks(path)
        if cached_peaks and cached_peaks[0]: self.peaks = cached_peaks[0]
        if sub_path: self.load_subs_path(sub_path)
        self.refresh()
        self._probe_async(path, gen=gen, need_thumb=not cached_thumb)
    def _probe_async(self, path, resume=False, gen=None, need_thumb=True):
        gen = self._open_gen if gen is None else gen
        def probe_work():
            dur = self.cache.get_duration(path) or media.probe_duration(path)
            if dur: self.cache.put_duration(path, dur)
            return dur
        def probe_done(dur):
            if gen != self._open_gen or self.video != path: return
            self.duration = dur
            if resume:
                self.position = min(self._resume.get("position", 0.0), self.duration or 1e9)
                sel = self._resume.get("selected")
                if isinstance(sel, int): self.select_row(sel)
                self.show_frame()
                if self.cues or self.position:
                    self.say("كمّلنا من مكان ما وقفت: %s" % os.path.basename(path))
            else:
                self.say("%s%s" % (os.path.basename(path),
                  " — المدة " + core.fmt_clock(self.duration) if self.duration
                    else " — تحرير الترجمة شغال؛ المعاينة محتاجة ffmpeg في مجلد tools"))
            self.refresh()
            self._load_filmstrip(path, gen)
            # waveform is LAZY: only compute if the strip is actually shown
            if not self.peaks and self.wave.isVisible() and media.ffmpeg() \
                    and not self.settings.get("lite"):
                self.compute_wave(quiet=True)
        self.bg(probe_work, probe_done)
        if need_thumb:
            def thumb_work():
                thumb = media.extract_frame(path, 1.0, 480)
                if thumb: self.cache.put_thumb(path, thumb)
                return thumb
            def thumb_done(thumb):
                if gen != self._open_gen or self.video != path: return
                if thumb and not resume: self._show_png(thumb)
            self.bg(thumb_work, thumb_done, busy=False)
    def _load_filmstrip(self, path, gen):
        """Background once per video, then Data/cache forever. Lite = 8."""
        if self.film.frames or not self.duration or not media.ffmpeg():
            return
        dur, cap = self.duration, (8 if self.settings.get("lite") else 12)
        def work():
            frames = media.extract_filmstrip(path, dur, cap=cap)
            if frames: self.cache.put_filmstrip(path, frames)
            return frames
        def done(frames):
            if gen == self._open_gen and self.video == path and frames:
                self.film.set_frames(frames)
        def start():
            if gen == self._open_gen and self.video == path:
                self.bg(work, done, busy=False)
        QTimer.singleShot(1200, start)
    def _show_png(self, png):
        pix = QPixmap(); pix.loadFromData(png)
        if not pix.isNull():
            self.preview.setPixmap(pix.scaled(max(self.preview.width(), 320),
                max(self.preview.height(), 180), Qt.KeepAspectRatio, Qt.SmoothTransformation))
    def load_subs_path(self, path):
        try:
            with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
                cues = core.parse_subtitles(f.read(), path)
        except Exception:
            self.say("ما قدرتش أفتح ملف الترجمة ده"); return
        self.snapshot(); self.cues = cues; self.sub_path = path; self.refresh()
        self.say("اتفتحت الترجمة: %s سطر" % helpers.arabic_digits(len(cues)))
    # ---- drag & drop everywhere ----
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction(); self.drop_hint.setVisible(True)
    def dragLeaveEvent(self, e): self.drop_hint.setVisible(False)
    def dropEvent(self, e):
        self.drop_hint.setVisible(False)
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile()]
        if paths: self.handle_drop(paths)
    def handle_drop(self, paths):
        plan = helpers.plan_drop(paths)
        if plan["unsupported"] and not plan["video"] and not plan["sub"]:
            QMessageBox.information(self, "استوديو الترجمة",
              "الملف ده مش فيديو ولا ترجمة أعرفها. جرّب MP4 أو MKV أو SRT.")
            return plan
        if plan["video"]:
            self.open_video_path(plan["video"], plan["sub"])
            if plan["extra_videos"]:
                self.say("فتحت أول فيديو؛ الباقي في «آخر فيديوهات» بعد ما تفتحه")
                for v in reversed(plan["extra_videos"]): self.settings.add_recent(v)
        elif plan["sub"]:
            self.load_subs_path(plan["sub"])
        if plan["unsupported"]:
            self.say("تجاهلت ملف مش مدعوم: %s" % os.path.basename(plan["unsupported"][0]))
        return plan
    def recent_menu(self):
        menu = QMenu(self)
        recent = self.settings.recent_existing()
        if not recent:
            act = menu.addAction("لسه مفيش فيديوهات سابقة"); act.setEnabled(False)
        for path in recent:
            act = menu.addAction(os.path.basename(path))
            act.triggered.connect(lambda _c=False, p=path: self.open_video_path(p))
        return menu
    def show_frame(self):
        if not self.video: return
        pos, video = self.position, self.video
        def done(png):
            if png:
                pix = QPixmap(); pix.loadFromData(png)
                self.preview.setPixmap(pix.scaled(self.preview.size(), Qt.KeepAspectRatio,
                                                  Qt.SmoothTransformation))
        self.bg(lambda: media.extract_frame(video, pos, 480), done, busy=False)
    def play(self):
        if not self.video:
            QMessageBox.information(self, "Frame Studio", "افتح فيديو الأول"); return
        self.stop_play()
        proc = media.play_video(self.video, self.position)
        if proc is None:
            QMessageBox.warning(self, "ffplay", "ffplay مش موجود — نزّل ffmpeg وحطه في مجلد tools "
                                              "(التعليمات في README). تحرير الترجمة شغال أوفلاين عادي.")
            return
        self.play_proc = proc; self.play_started = time.time() - self.position
        self.play_btn.setText(self.tr("pause"))
        self.say("▶ بيشغّل في نافذة ffplay")
    def stop_play(self):
        if self.play_proc and self.play_proc.poll() is None:
            try: self.play_proc.terminate()
            except Exception: pass
        self.play_proc = None
        if hasattr(self, "play_btn"): self.play_btn.setText(self.tr("play"))
    def on_seek(self, v):
        if self.duration:
            self.position = v / 1000.0 * self.duration; self.update_time()
            pix = self.film.nearest(self.position)
            if pix is not None:  # instant, no decode while scrubbing
                self.preview.setPixmap(pix.scaled(
                    max(self.preview.width(), 320), max(self.preview.height(), 180),
                    Qt.KeepAspectRatio, Qt.FastTransformation))
            if not hasattr(self, "_scrub_timer"):
                self._scrub_timer = QTimer(self); self._scrub_timer.setSingleShot(True)
                self._scrub_timer.timeout.connect(self.show_frame)
            self._scrub_timer.start(350)
    def seek_to(self, t):
        self.position = t; self.update_time(); self.show_frame()
    def seek_to_selected(self):
        i = self.selected()
        if i is not None: self.seek_to(self.cues[i].start)
    def _tick(self):
        if self.play_proc:
            if self.play_proc.poll() is not None:
                self.play_proc = None; self.show_frame()
            else:
                self.position = min(time.time() - self.play_started, self.duration or 1e9)
                self.update_time()
    def closeEvent(self, e):
        self.stop_play(); self.autosave(); e.accept()

    # ---------- subtitles ----------
    def open_subs(self):
        path, _ = QFileDialog.getOpenFileName(self, "افتح ترجمة", "",
                                            "Subtitles (*.srt *.vtt *.ass *.ssa *.txt);;All (*)")
        if path: self.load_subs_path(path)
    def on_select(self, user=False):
        i = self.selected()
        if i is None: return
        c = self.cues[i]
        self.start_edit.setText(core.fmt_time(c.start)); self.end_edit.setText(core.fmt_time(c.end))
        if self.text_edit.toPlainText() != c.text:
            self.text_edit.setPlainText(c.text)
        if user and not getattr(self, "_restoring", False):  # click = seek + edit
            self.position = c.start; self.update_time(); self.show_frame()
    def apply_edit(self):
        i = self.selected()
        if i is None: return
        self.snapshot()
        self.cues[i] = core.Cue(core.parse_time(self.start_edit.text()),
                                core.parse_time(self.end_edit.text()),
                                self.text_edit.toPlainText().strip())
        self.cues = core.sort_cues(self.cues); self.refresh()
    def add_cue(self):
        self.snapshot()
        self.cues = core.sort_cues(self.cues + [core.Cue(self.position, self.position + 2.5, "نص جديد")])
        self.refresh()
    def delete_cue(self):
        i = self.selected()
        if i is not None:
            self.snapshot(); del self.cues[i]; self.refresh()
    def split_cue(self):
        i = self.selected()
        if i is None: return
        self.snapshot(); c = self.cues[i]
        a, b = core.split_cue(c, self.position if c.start < self.position < c.end else None)
        self.cues[i:i+1] = [a, b]; self.refresh()
    def merge_cue(self):
        i = self.selected()
        if i is not None and i + 1 < len(self.cues):
            self.snapshot()
            self.cues[i:i+2] = [core.merge_cues(self.cues[i], self.cues[i+1])]; self.refresh()
    def nudge(self, d):
        i = self.selected()
        if i is None: return
        self.snapshot(); c = self.cues[i]
        c.start = max(0.0, c.start + d); c.end = max(c.start + 0.1, c.end + d)
        self.refresh(); self.select_row(i); self.on_select()
    def search_replace(self):
        find, ok = QInputDialog.getText(self, "بحث", "ابحث عن:")
        if not ok or not find: return
        repl, ok = QInputDialog.getText(self, "استبدال", "استبدل بـ:")
        if not ok: return
        self.snapshot(); n = 0
        for c in self.cues:
            if find in c.text: c.text = c.text.replace(find, repl); n += 1
        self.refresh(); self.say(" اتبدل في %d سطر" % n)

    # ---------- cuts / wave / timing / export ----------
    def mark(self, is_in):
        if is_in: self.mark_in = self.position
        else: self.mark_out = self.position
        self.say("%s = %s" % ("I" if is_in else "O", core.fmt_clock(self.position)))
    def add_cut(self):
        if self.mark_in is None or self.mark_out is None:
            QMessageBox.information(self, "القطع", "حدد I و O الأول"); return
        self.snapshot()
        self.cuts = core.normalize_ranges(self.cuts + [(self.mark_in, self.mark_out)],
                                          self.duration or None)
        self.refresh()
    def compute_wave(self, then=None, quiet=False):
        if not self.video:
            QMessageBox.information(self, "Frame Studio", "افتح فيديو الأول"); return
        cached = self.cache.get_peaks(self.video)
        if cached and cached[0]:
            self.peaks = cached[0]; self.refresh()
            if then: then()
            return
        if not media.ffmpeg():
            if not quiet:
                QMessageBox.warning(self, "ffmpeg", "الموجة محتاجة ffmpeg في مجلد tools")
            return
        if not quiet: self.say("بيحسب الموجة الصوتية…")
        video = self.video
        duration = self.duration
        def work():
            peaks = media.extract_peaks(video, duration, 900)
            if peaks: self.cache.put_peaks(video, peaks, duration)
            return peaks
        def done(peaks):
            if self.video != video: return
            self.peaks = peaks or []; self.refresh()
            if not quiet: self.say("الموجة جاهزة" if self.peaks else "مفيش صوت واضح")
            if then and self.peaks: then()
        self.bg(work, done, busy=not quiet)
    def suggest_silence(self):
        if not self.peaks: self.compute_wave(then=self.suggest_silence); return
        ranges = core.silence_ranges(self.peaks, self.duration)
        if not ranges:
            QMessageBox.information(self, "الصمت", "مفيش صمت طويل واضح"); return
        txt = "\n".join("%s – %s" % (core.fmt_clock(a), core.fmt_clock(b)) for a, b in ranges[:20])
        if self.confirm("اقتراحات صمت", txt + "\n\nتضيفها كلها كقطوع؟ (تقدر تتراجع)",
                      "ضيفها كلها كقطوع"):
            self.snapshot()
            self.cuts = core.normalize_ranges(self.cuts + ranges, self.duration or None)
            self.refresh()
    def improve_timing(self):
        if not self.cues:
            QMessageBox.information(self, "التوقيت", "مفيش ترجمة لسه"); return
        if not self.peaks: self.compute_wave(then=self.improve_timing); return
        new, changed = core.improve_time_codes(self.cues, self.peaks, self.duration)
        if not changed:
            QMessageBox.information(self, " تحسين التوقيت", "التوقيتات كويسة أصلًا"); return
        if self.confirm("تحسين التوقيت",
              "هيتظبط %d سطر على الكلام. النص مش هيتغير." % changed, "طبّق تحسين التوقيت"):
            self.snapshot(); self.cues = new; self.refresh()
    def export_video(self):
        if not self.video:
            QMessageBox.information(self, "Frame Studio", "افتح فيديو الأول"); return
        if not media.ffmpeg():
            QMessageBox.warning(self, "ffmpeg", "تصدير الفيديو محتاج ffmpeg في مجلد tools (README). "
                                              "الترجمة نفسها بتتحفظ أوفلاين من غيره."); return
        segments = core.kept_segments(self.cuts, self.duration, self.keep_only.isChecked()) \
            if self.cuts else [(0.0, self.duration)]
        out, _ = QFileDialog.getSaveFileName(self, "صدّر الفيديو", "edited.mp4", "MP4 (*.mp4)")
        if not out: return
        burn = None
        if self.cues and self.confirm("حرق الترجمة",
              "الترجمة هتظهر جوه الفيديو نفسه ومش هتتشال.", "احرق الترجمة جوه الفيديو"):
            burn = os.path.join(APP_DIR, "burn-temp.srt")
            with open(burn, "w", encoding="utf-8") as f:
                f.write(core.to_srt(core.shift_cues_through_cuts(self.cues, segments)))
        self.say(" بيصدّر…")
        video = self.video
        def done(res):
            ok, msg = res
            if ok: self.say(" اتصدّر: " + out)
            else: QMessageBox.critical(self, "التصدير فشل", msg[-400:])
        self.bg(lambda: media.export_cut_video(video, segments, out, lite=True, burn_srt=burn), done)

    # ---------- auto subtitles ----------
    def auto_subtitles(self):
        if not self.video:
            QMessageBox.information(self, " اسمع واكتب", "افتح فيديو الأول (خطوة ١)"); return
        st = transcribe.offline_status()
        dlg = QDialog(self); dlg.setWindowTitle(" اسمع واكتب — ترجمة تلقائية")
        dlg.resize(580, 380); lay = QVBoxLayout(dlg)
        info = QLabel(
          "اختر محرك السماع:\n\n"
          " أوفلاين whisper.cpp: %s\n"
          " أوفلاين Vosk: %s\n"
          " أونلاين Gemini بمفتاحك المحفوظ: %s — الصوت بيروح لجوجل بموافقتك بس.\n\n"
          "البرنامج نفسه بيشتغل أوفلاين بالكامل من غير أي محرك. تعليمات التثبيت في README."
            % ("جاهز " if st["whisper"] and st["whisper_model"] else "مش متثبت (tools\\ + models\\)",
             "جاهز " if st["vosk_model"] else "مش متثبت (models\\)",
             "المفتاح موجود " if transcribe.saved_gemini_key() else "مفيش مفتاح محفوظ"))
        info.setWordWrap(True); info.setFont(QFont("Arial", 13)); lay.addWidget(info)
        langs = QHBoxLayout(); group = QButtonGroup(dlg); self._lang = "auto"
        for val, label in (("auto", "تلقائي"), ("ar", "عربي / مصري"), ("en", "English")):
            rb = QRadioButton(label); rb.setChecked(val == "auto")
            rb.toggled.connect(lambda on, v=val: on and setattr(self, "_lang", v))
            group.addButton(rb); langs.addWidget(rb)
        lay.addLayout(langs)
        row = QHBoxLayout()
        for t, eng in ((" أوفلاين whisper", "whisper"), (" أوفلاين Vosk", "vosk"),
                       (" Gemini أونلاين", "gemini")):
            b = QPushButton(t); b.setStyleSheet("font-size:15px; padding:10px;")
            b.clicked.connect(lambda _c=False, e=eng: (dlg.accept(), self._run_transcribe(e)))
            row.addWidget(b)
        lay.addLayout(row); dlg.exec_()
    def _run_transcribe(self, engine):
        if engine == "gemini" and not self.confirm("سماع أونلاين",
              "الصوت هيروح لجوجل Gemini بمفتاحك عشان يتكتب.", "موافق — ابعت الصوت لجوجل"):
            return
        self.say(" بيسمع الفيديو… ده ممكن ياخد وقت")
        video, dur, lang = self.video, self.duration, self._lang
        def work():
            if engine == "whisper": return transcribe.transcribe_whisper(video, lang)
            if engine == "vosk": return transcribe.transcribe_vosk(video)
            return transcribe.transcribe_gemini(video, dur, lang)
        self.bg(work, lambda res: self._transcribe_done(res[0], res[1]))
    def _transcribe_done(self, cues, msg):
        if not cues:
            QMessageBox.warning(self, " اسمع واكتب",
              "ما قدرش يكتب ترجمة (%s). شوف تعليمات المحركات في README." % msg)
            self.say(" فشل السماع: " + msg); return
        preview = "\n".join("%s  %s" % (core.fmt_clock(c.start), c.text.replace("\n", " "))
                            for c in cues[:12])
        box = QMessageBox(self); box.setWindowTitle(" ترجمة جاهزة")
        box.setText("اتكتب %d سطر:\n\n%s" % (len(cues), preview))
        rep = box.addButton("استبدال الحالية", QMessageBox.AcceptRole)
        add = box.addButton("إضافتها عليها", QMessageBox.ActionRole)
        box.addButton("إلغاء", QMessageBox.RejectRole); box.exec_()
        if box.clickedButton() not in (rep, add): return
        self.snapshot()
        self.cues = cues if box.clickedButton() is rep else core.sort_cues(self.cues + cues)
        self.refresh(); self.say(" اتكتبت %d سطر (تراجع متاح)" % len(cues))

def main(argv=None):
    portable.apply_env()
    app = QApplication(sys.argv)
    # Single instance per Data folder: named mutex key + QLocalServer
    # forwarding (QLockFile breaks on non-ASCII hostnames).
    import hashlib as _h
    from PyQt5.QtNetwork import QLocalServer, QLocalSocket
    key = "FrameStudio-" + _h.sha1(portable.data_dir().encode("utf-8")).hexdigest()[:16]
    sock = QLocalSocket()
    sock.connectToServer(key)
    files_arg = [a for a in (argv if argv is not None else sys.argv[1:])
                 if os.path.isfile(a)]
    if sock.waitForConnected(300):
        sock.write(("\n".join(files_arg)).encode("utf-8")); sock.flush()
        sock.waitForBytesWritten(500); sock.disconnectFromServer()
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(key)
    server.listen(key)
    win = Main(); win.show()
    def _forward():
        conn = server.nextPendingConnection()
        if conn and conn.waitForReadyRead(500):
            paths = [p for p in bytes(conn.readAll()).decode("utf-8", "replace").splitlines()
                     if os.path.isfile(p)]
            win.raise_(); win.activateWindow()
            if paths: win.handle_drop(paths)
    server.newConnection.connect(_forward)
    def _excepthook(exc_type, exc, tb):
        helpers.log_error(win.settings.dir, "crash: %s: %s" % (exc_type.__name__, exc))
        try:
            win.show_error()
        except Exception:
            pass
    sys.excepthook = _excepthook
    argv = argv if argv is not None else sys.argv[1:]
    if files_arg: win.handle_drop(files_arg)
    if not win.settings.get("welcome_seen") and "--no-tour" not in argv:
        QTimer.singleShot(500, win.first_run_welcome)
    elif not win.settings.get("tour_seen") and "--no-tour" not in argv:
        QTimer.singleShot(700, win.start_tour)
    return app.exec_()

if __name__ == "__main__":
    sys.exit(main())
