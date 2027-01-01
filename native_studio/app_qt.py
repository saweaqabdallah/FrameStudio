# -*- coding: utf-8 -*-
"""Frame Studio Native - PyQt5 UI. Proper Arabic RTL, native window, offline.
Simple 3-step flow: افتح فيديو -> اسمع واكتب -> صدّر. Advanced tools tucked away.
Falls back to Tkinter UI (app.py) if PyQt5 is not installed."""
import os, sys, threading, time
from PyQt5.QtCore import (Qt, QTimer, pyqtSignal, QObject, QThread, QAbstractTableModel,
    QModelIndex, QEvent, QSize, QPropertyAnimation, QEasingCurve)
from PyQt5.QtGui import QPixmap, QPainter, QColor, QFont, QPen, QKeySequence
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QTableWidget, QTableWidgetItem, QTextEdit, QLineEdit, QSlider,
    QFileDialog, QMessageBox, QCheckBox, QGroupBox, QSplitter, QInputDialog, QDialog,
    QRadioButton, QButtonGroup, QTableView, QMenu, QProgressBar, QStyledItemDelegate, QStyle, QShortcut,
    QFrame, QComboBox, QScrollArea, QGraphicsOpacityEffect)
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
        self.hi = QColor("#FFF3D6"); self.ink = QColor("#1F2430"); self.pulse = 0.0
    def set_cues(self, cues):
        self.beginResetModel(); self.cues = cues; self.current = -1; self.endResetModel()
    def set_current(self, row):
        if row == self.current:
            return
        old, self.current = self.current, row
        for r in (old, row):
            if 0 <= r < len(self.cues):
                self.dataChanged.emit(self.index(r, 0), self.index(r, 0))
    def rowCount(self, parent=QModelIndex()): return len(self.cues)
    def columnCount(self, parent=QModelIndex()): return 1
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
    """Web cue card: index chip, start->end times, duration, CPS chip,
    two-line text. Painted, no per-row widgets (5000 cues stay fast)."""
    def __init__(self, get_theme, get_scale):
        super(CueDelegate, self).__init__(); self.get_theme = get_theme; self.get_scale = get_scale
        self.lang = "ar"
    def sizeHint(self, option, index):
        return QSize(option.rect.width(), int(96 * self.get_scale()))
    def paint(self, painter, option, index):
        t = self.get_theme(); scale = self.get_scale()
        model = index.model(); cue = model.cues[index.row()]
        painter.save(); painter.setRenderHint(QPainter.Antialiasing)
        selected = bool(option.state & QStyle.State_Selected)
        active = index.row() == getattr(model, "current", -1)
        card = option.rect.adjusted(5, 4, -5, -4)
        bg = QColor(t["cue_hi"] if active else t["surface"])
        if active and getattr(model, "pulse", 0) > 0:
            bg = bg.lighter(100 + int(28 * model.pulse))
        painter.setBrush(bg)
        painter.setPen(QPen(QColor(t["accent2"] if selected else
                                   t["primary"] if active else t["border"]),
                            2 if (selected or active) else 1))
        painter.drawRoundedRect(card, 10, 10)
        ar = self.lang == "ar"
        # header row: index chip (start side), times, duration, CPS chip
        chip_w = int(34 * scale)
        chip = card.adjusted(0, 0, 0, 0)
        if ar: chip.setLeft(card.right() - chip_w - 8); chip.setRight(card.right() - 8)
        else: chip.setLeft(card.left() + 8); chip.setRight(card.left() + 8 + chip_w)
        chip.setTop(card.top() + 7); chip.setBottom(card.top() + int(30 * scale))
        painter.setBrush(QColor(t["primary"] if active else t["panel2"]))
        painter.setPen(QPen(QColor(t["border"]), 1))
        painter.drawRoundedRect(chip, 7, 7)
        painter.setPen(QColor("#FFFFFF" if active else t["muted"]))
        painter.setFont(QFont("Tahoma", int(11 * scale), QFont.Bold))
        painter.drawText(chip, Qt.AlignCenter, str(index.row() + 1))
        dur = max(0.001, cue.end - cue.start)
        cps = len(cue.text.replace("\n", " ")) / dur
        cps_col = t["good"] if cps <= 17 else t["amber"] if cps <= 21 else t["danger"]
        head = card.adjusted(10, 6, -10, 0); head.setHeight(int(26 * scale))
        if ar: head.setRight(chip.left() - 8)
        else: head.setLeft(chip.right() + 8)
        painter.setPen(QColor(t["ink"]))
        painter.setFont(QFont("Tahoma", int(11 * scale), QFont.Bold))
        times = "%s  \u2190  %s   \u00b7   %.2fs" % (
            core.fmt_clock(cue.end), core.fmt_clock(cue.start), dur) if ar else \
            "%s  \u2192  %s   \u00b7   %.2fs" % (
            core.fmt_clock(cue.start), core.fmt_clock(cue.end), dur)
        painter.drawText(head, (Qt.AlignRight if ar else Qt.AlignLeft) | Qt.AlignVCenter, times)
        painter.setPen(QColor(cps_col))
        painter.setFont(QFont("Tahoma", int(10 * scale), QFont.Bold))
        painter.drawText(head, (Qt.AlignLeft if ar else Qt.AlignRight) | Qt.AlignVCenter,
                         "CPS %.1f" % cps)
        # text, two lines
        painter.setPen(QColor(t["ink"]))
        painter.setFont(QFont("Tahoma", int(13 * scale),
                              QFont.Bold if selected else QFont.Normal))
        rect = card.adjusted(12, int(36 * scale), -12, -6)
        align = Qt.AlignRight if ar else Qt.AlignLeft
        painter.drawText(rect, align | Qt.AlignTop | Qt.TextWordWrap,
                         cue.text.replace("\n", " / "))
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
        self.setMouseTracking(True); self._hover_x = None
    def mouseMoveEvent(self, e):
        self._hover_x = e.x(); self.update()
        Strip.mouseMoveEvent(self, e)
    def leaveEvent(self, e):
        self._hover_x = None; self.update()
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
        if self._hover_x is not None and self.frames:
            seg = w / float(len(self.frames)); i = int(self._hover_x / max(seg, 1))
            if 0 <= i < len(self.frames):
                p.setPen(QPen(QColor("#38C8D8"), 2))
                p.drawRoundedRect(int(i * seg) + 1, 1, int(seg) - 3, h - 13, 5, 5)
                p.setPen(QColor("#EEF0F8")); p.setFont(QFont("Tahoma", 10, QFont.Bold))
                p.drawText(int(i * seg) + 4, h - 14, core.fmt_clock(self.frames[i][0]))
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
        self.cues = []; self.cuts = []; self.undo_stack = []; self.redo_stack = []; self.peaks = []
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
        # Full modern web design (frame-studio/webui/style.css tokens):
        # topbar, cards radius 14, pill tabs, gradient primary/accent/ai.
        t, s = self._t(), self._scale()
        return (
          "QWidget{background:%(bg)s; color:%(ink)s; font-family:Tahoma,'Segoe UI',Arial; font-size:%(body)dpx;}"
          "QFrame#topbar{background:%(dim)s; border:1px solid %(border)s; border-radius:14px;}"
          "QFrame#card{background:%(dim)s; border:1px solid %(border)s; border-radius:14px;}"
          "QFrame#cuecol{background:%(dim)s; border:1px solid %(border)s; border-radius:14px;}"
          "QFrame#stage{background:%(video)s; border:1px solid %(border)s; border-radius:14px;}"
          "QPushButton{background:%(panel2)s; color:%(ink)s; border:1px solid %(border)s;"
          " border-radius:10px; padding:7px 14px; min-height:32px; font-weight:bold;}"
          "QPushButton:hover{background:%(chip)s; border-color:%(primary)s;}"
          "QPushButton:pressed{background:%(primary)s; color:white; padding-top:9px; padding-bottom:5px;}"
          "QPushButton#primary:pressed,QPushButton#accent:pressed,QPushButton#playbtn:pressed{padding-top:9px; padding-bottom:5px;}"
          "QToolTip{background:%(panel2)s; color:%(ink)s; border:1px solid %(primary)s; border-radius:8px; padding:6px 10px; font-size:13px;}"
          "QPushButton:focus{border:2px solid %(accent2)s;}"
          "QPushButton:disabled{color:%(faint)s; background:%(surface)s; border-color:%(border)s;}"
          "QPushButton#primary{background:qlineargradient(x1:0,y1:0,x2:1,y2:1,"
          " stop:0 %(primary)s, stop:1 %(primary_dark)s); color:white; border:none;"
          " font-weight:bold; border-radius:9px;}"
          "QPushButton#accent{background:qlineargradient(x1:0,y1:0,x2:1,y2:1,"
          " stop:0 %(accent2)s, stop:1 %(accent2_dark)s); color:#06222A; border:none;"
          " font-weight:bold; border-radius:9px;}"
          "QPushButton#ai{background:qlineargradient(x1:0,y1:0,x2:1,y2:1,"
          " stop:0 %(chip)s, stop:1 %(panel2)s); color:%(ink)s;"
          " border:1px solid %(primary)s; font-weight:bold; border-radius:9px;}"
          "QPushButton#playbtn{background:qlineargradient(x1:0,y1:0,x2:1,y2:1,"
          " stop:0 %(primary)s, stop:1 %(primary_dark)s); color:white; border:none;"
          " border-radius:24px; font-size:17px; font-weight:bold;}"
          "QPushButton#tab{background:%(surface)s; color:%(muted)s;"
          " border:1px solid %(border)s; border-radius:17px; padding:7px 16px;}"
          "QPushButton#tabon{background:%(primary)s; color:white; border:none;"
          " border-radius:17px; padding:7px 16px; font-weight:bold;}"
          "QPushButton#danger{color:%(danger)s; border:1px solid %(danger)s; background:%(surface)s;}"
          "QPushButton#toggleon{background:%(primary)s; color:white; border:none;}"
          "QTableView{background:transparent; border:none;"
          " gridline-color:transparent; selection-background-color:transparent;"
          " selection-color:%(ink)s; outline:none;}"
          "QTextEdit,QLineEdit,QComboBox{background:%(surface)s; color:%(ink)s;"
          " border:1px solid %(border)s; border-radius:8px; padding:7px 9px;}"
          "QTextEdit:focus,QLineEdit:focus,QComboBox:focus{border:2px solid %(accent2)s;}"
          "QComboBox::drop-down{border:none; width:22px;}"
          "QCheckBox{spacing:7px;} QCheckBox::indicator{width:19px; height:19px;"
          " border:1px solid %(border)s; border-radius:5px; background:%(surface)s;}"
          "QCheckBox::indicator:checked{background:%(primary)s;}"
          "QMenu{background:%(panel2)s; color:%(ink)s; border:1px solid %(border)s; border-radius:9px;}"
          "QMenu::item{padding:10px 22px; border-radius:7px;} QMenu::item:selected{background:%(chip)s;}"
          "QDialog{background:%(dim)s; color:%(ink)s;}"
          "QMessageBox{background:%(dim)s;}"
          "QSlider::groove:horizontal{height:8px; background:%(panel2)s; border-radius:4px;}"
          "QSlider::sub-page:horizontal{background:%(primary)s; border-radius:4px;}"
          "QSlider::handle:horizontal{background:%(primary)s; width:20px; height:20px;"
          " margin:-7px 0; border-radius:10px; border:2px solid %(ink)s;}"
          "QProgressBar{background:%(surface)s; border:none; border-radius:6px;}"
          "QProgressBar::chunk{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
          " stop:0 %(primary)s, stop:1 %(accent2)s); border-radius:6px;}"
          "QStatusBar{background:%(bg)s; color:%(muted)s;}"
          "QScrollArea{border:none; background:transparent;}"
          "QScrollBar:vertical{background:transparent; width:11px; border-radius:5px;}"
          "QScrollBar::handle:vertical{background:%(border)s; border-radius:5px; min-height:30px;}"
          "QScrollBar:horizontal{background:transparent; height:11px; border-radius:5px;}"
          "QScrollBar::handle:horizontal{background:%(border)s; border-radius:5px; min-width:30px;}"
        ) % dict(t, body=int(15 * s), big=int(19 * s))
    def _card(self, name="card"):
        f = QFrame(); f.setObjectName(name); return f
    def _btn2(self, text, fn, name=None, tip=None):
        b = QPushButton(text)
        if name: b.setObjectName(name)
        if tip: b.setToolTip(tip)
        b.clicked.connect(fn); return b
    def _build(self):
        # Full modern web layout: topbar / stage+transport+cutbar+
        # timeline+tabs (scrolls like the web page) | cue column card.
        self.setMinimumSize(920, 560)
        self.resize(1280, 800)
        root = QWidget(); self.setCentralWidget(root); self.root = root
        lay = QVBoxLayout(root); lay.setContentsMargins(16, 12, 16, 10); lay.setSpacing(12)
        # ---- topbar (web .topbar) ----
        topbar = self._card("topbar"); lay.addWidget(topbar)
        top_v = QVBoxLayout(topbar); top_v.setContentsMargins(14, 8, 14, 8); top_v.setSpacing(7)
        top = QHBoxLayout(); top.setSpacing(7); top_v.addLayout(top)
        top2 = QHBoxLayout(); top2.setSpacing(7); top_v.addLayout(top2)
        self.title_lbl = QLabel(); self.title_lbl.setStyleSheet("font-size:20px; font-weight:bold; background:transparent;")
        top.addWidget(self.title_lbl)
        self.project_name = QLineEdit("مشروعي الأول"); self.project_name.setMaximumWidth(190)
        self.project_name.setToolTip("اسم المشروع"); top.addWidget(self.project_name)
        self.badge = QLabel(); top.addWidget(self.badge)
        top.addStretch(1)
        self.home_open = self._btn2("فتح فيديو", self.open_video, "primary", "Ctrl+O")
        self.open_subs_btn = self._btn2("فتح ترجمة", self.open_subs)
        self.home_sample = self._btn2("مثال", self.open_sample)
        self.home_recent = self._btn2("آخر فيديوهات", lambda: self.show_menu(self.recent_menu(), self.home_recent))
        self.export_btn = self._btn2("تصدير \u25be", self.export_sheet, "accent", "Ctrl+S")
        self.ai_btn = self._btn2("ترجمة بالذكاء", self.auto_subtitles, "ai")
        self.lite_btn = self._btn2("وضع خفيف", self._toggle_lite)
        self.lang_btn = self._btn2("EN", self._toggle_lang)
        self.more_btn = self._btn2("أدوات أكثر \u25be", self.show_more_menu)
        self.help_btn = self._btn2("؟", self.show_help_menu, None, "مساعدة واختصارات")
        for b in (self.home_open, self.open_subs_btn, self.export_btn,
                  self.ai_btn, self.help_btn):
            top.addWidget(b)
        self.step_pill = QLabel(); self.step_pill.setAlignment(Qt.AlignCenter)
        top2.addWidget(self.step_pill); top2.addStretch(1)
        for b in (self.home_sample, self.home_recent, self.lite_btn,
                  self.lang_btn, self.more_btn):
            top2.addWidget(b)
        # ---- main split: stage column | cue column (web 1.55fr / 1fr) ----
        # NOTE: QSplitter.addWidget(deep stage tree) crashes Qt5.15/Wine
        # (verified bisect 1.3.3); plain HBox like the web grid instead.
        self.split = QWidget(); _sl = QHBoxLayout(self.split)
        _sl.setContentsMargins(0, 0, 0, 0); _sl.setSpacing(10)
        lay.addWidget(self.split, 1)
        # NOTE: QScrollArea + tab panel switching crashes Qt5.15/Wine
        # (verified bisect 1.3.3); stage column is direct, window resizes.
        left = QWidget(); ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 4, 0); ll.setSpacing(10)
        # stage: BIG 16/9 preview, overlay subtitle inside, empty state
        self.stage = self._card("stage"); self.stage.setMinimumHeight(262)
        sl = QVBoxLayout(self.stage); sl.setContentsMargins(0, 0, 0, 0)
        self.preview = QLabel(); self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setWordWrap(True); self.preview.setMinimumHeight(262)
        sl.addWidget(self.preview, 1)
        self.home_zone = QLabel(self.stage); self.home_zone.setAlignment(Qt.AlignCenter)
        self.home_zone.setWordWrap(True)
        self.cue_now = QLabel("", self.stage); self.cue_now.setAlignment(Qt.AlignCenter)
        self.cue_now.setWordWrap(True)
        ll.addWidget(self.stage)
        # transport card (web .transport, LTR)
        transport = self._card(); transport.setLayoutDirection(Qt.LeftToRight)
        tl_v = QVBoxLayout(transport); tl_v.setContentsMargins(12, 8, 12, 8); tl_v.setSpacing(6)
        tl = QHBoxLayout(); tl.setSpacing(7); tl_v.addLayout(tl)
        tl2 = QHBoxLayout(); tl2.setSpacing(7); tl_v.addLayout(tl2)
        self.prev_cue_btn = self._btn2("\u23ee", lambda: self._step_cue(-1), None, "السطر اللي قبله")
        self.back_btn = self._btn2("-0.1s", lambda: self.seek_to(max(0.0, self.position - 0.1)))
        self.play_btn = QPushButton(); self.play_btn.setObjectName("playbtn")
        self.play_btn.setMinimumSize(52, 52); self.play_btn.clicked.connect(self.toggle_play)
        self.fwd_btn = self._btn2("+0.1s", lambda: self.seek_to(min(self.position + 0.1, self.duration or 1e9)))
        self.next_cue_btn = self._btn2("\u23ed", lambda: self._step_cue(1), None, "السطر اللي بعده")
        self.time_lbl = QLabel("00:00.000 / 00:00.000")
        self.time_lbl.setStyleSheet("font-weight:bold; background:transparent;")
        self.seek = QSlider(Qt.Horizontal); self.seek.setRange(0, 1000)
        self.seek.setLayoutDirection(Qt.LeftToRight)
        self.seek.sliderMoved.connect(self.on_seek)
        self.speed_combo = QComboBox(); self.speed_combo.addItems(
            ["0.5\u00d7", "0.75\u00d7", "1\u00d7", "1.25\u00d7", "1.5\u00d7", "2\u00d7"])
        self.speed_combo.setCurrentIndex(2)
        self.speed_combo.currentIndexChanged.connect(self._speed_changed)
        self.loop_btn = self._btn2("تكرار السطر", self._toggle_loop)
        for w in (self.prev_cue_btn, self.back_btn, self.play_btn, self.fwd_btn,
                  self.next_cue_btn, self.time_lbl):
            tl.addWidget(w)
        tl.addWidget(self.seek, 1)
        tl2.addStretch(1); tl2.addWidget(QLabel("السرعة"))
        tl2.addWidget(self.speed_combo); tl2.addWidget(self.loop_btn)
        ll.addWidget(transport)
        # cut bar card (web .cut-bar)
        cutbar = self._card(); cl_v = QVBoxLayout(cutbar)
        cl_v.setContentsMargins(12, 8, 12, 8); cl_v.setSpacing(6)
        cl = QHBoxLayout(); cl.setSpacing(7); cl_v.addLayout(cl)
        cl2 = QHBoxLayout(); cl2.setSpacing(7); cl_v.addLayout(cl2)
        cut_title = QLabel("القص"); cut_title.setStyleSheet("font-weight:bold; background:transparent;")
        cl.addWidget(cut_title)
        self.in_btn = self._btn2("بداية (I)", lambda: self.mark(True))
        self.out_btn = self._btn2("نهاية (O)", lambda: self.mark(False))
        self.clear_range_btn = self._btn2("مسح التحديد", self._clear_range)
        self.range_lbl = QLabel(""); self.range_lbl.setStyleSheet("background:transparent; font-weight:bold;")
        self.add_cut_btn = self._btn2("اقطع الجزء ده", self.add_cut, "danger")
        self.keep_only = QCheckBox("الاحتفاظ بالمحدد فقط")
        self.export_video_btn = self._btn2("تصدير الفيديو بعد القص", self.export_video, "accent")
        self.silence_btn = self._btn2("اكتشف الصمت", self.suggest_silence)
        self.timing_btn = self._btn2("تحسين التوقيت", self.improve_timing)
        self.asr_btn = self._btn2("اسمع واكتب", self.auto_subtitles, "ai")
        for w in (self.in_btn, self.out_btn, self.clear_range_btn, self.range_lbl,
                  self.add_cut_btn, self.keep_only):
            cl.addWidget(w)
        cl.addStretch(1)
        for w in (self.export_video_btn, self.silence_btn,
                  self.timing_btn, self.asr_btn):
            cl2.addWidget(w)
        cl2.addStretch(1); ll.addWidget(cutbar)
        self.cuts_lbl = QLabel(""); self.cuts_lbl.setVisible(False); ll.addWidget(self.cuts_lbl)
        # timeline card: title + zoom + filmstrip + cue strip + waveform
        tlcard = self._card(); tcl = QVBoxLayout(tlcard)
        tcl.setContentsMargins(12, 8, 12, 10); tcl.setSpacing(6)
        tl_head = QHBoxLayout()
        tl_title = QLabel("الخط الزمني"); tl_title.setStyleSheet("font-weight:bold; background:transparent;")
        tl_head.addWidget(tl_title); tl_head.addWidget(QLabel("تكبير"))
        self.zoom_slider = QSlider(Qt.Horizontal); self.zoom_slider.setRange(4, 160)
        self.zoom_slider.setValue(36); self.zoom_slider.setMaximumWidth(170)
        self.zoom_slider.setLayoutDirection(Qt.LeftToRight)
        self.zoom_lbl = QLabel("36 px/s"); self.zoom_lbl.setStyleSheet("background:transparent;")
        self.zoom_slider.valueChanged.connect(
            lambda v: self.zoom_lbl.setText("%d px/s" % v))
        tl_head.addWidget(self.zoom_slider); tl_head.addWidget(self.zoom_lbl)
        tl_head.addStretch(1)
        self.wave_btn = self._btn2("الموجة الصوتية", self.toggle_wave)
        tl_head.addWidget(self.wave_btn); tcl.addLayout(tl_head)
        self.film = FilmStrip(); self.film.setVisible(False)
        self.film.clicked.connect(self.seek_to)
        self.film.range_selected.connect(self.cue_from_range)
        self.timeline = Strip(44); self.timeline.clicked.connect(self.seek_to)
        self.timeline.range_selected.connect(self.cue_from_range)
        self.wave = Strip(56, wave=True); self.wave.clicked.connect(self.seek_to)
        self.wave.range_selected.connect(self.cue_from_range)
        self.timeline.setVisible(False); self.wave.setVisible(False)
        tcl.addWidget(self.film); tcl.addWidget(self.timeline); tcl.addWidget(self.wave)
        ll.addWidget(tlcard)
        # tabs (web pill tabs) + panel card
        tabs_row = QHBoxLayout(); tabs_row.setSpacing(7); self.tab_btns = {}
        for key, label in (("qa", "فحص الجودة"), ("tools", "أدوات"),
                           ("stats", "إحصائيات"), ("style", "مظهر الترجمة")):
            b = self._btn2(label, lambda _c=False, k=key: self._show_tab(k), "tab")
            self.tab_btns[key] = b; tabs_row.addWidget(b)
        tabs_row.addStretch(1); ll.addLayout(tabs_row)
        panel = self._card(); pl = QVBoxLayout(panel)
        pl.setContentsMargins(14, 12, 14, 12); self.tab_panels = {}
        # QA panel
        qa = QWidget(); ql = QVBoxLayout(qa); ql.setContentsMargins(0, 0, 0, 0)
        qa_row = QHBoxLayout()
        qa_row.addWidget(self._btn2("تشغيل الفحص", self.quality_dialog, "primary"))
        qa_row.addWidget(self._btn2("إصلاح الكل", self._fix_all))
        qa_row.addWidget(self._btn2("ترتيب وإعادة ترقيم", self._sort_cues))
        qa_row.addStretch(1); ql.addLayout(qa_row)
        self.qa_lbl = QLabel(""); self.qa_lbl.setWordWrap(True); ql.addWidget(self.qa_lbl)
        self.tab_panels["qa"] = qa; pl.addWidget(qa)
        # tools panel
        tools = QWidget(); tol = QVBoxLayout(tools); tol.setContentsMargins(0, 0, 0, 0)
        shift_row = QHBoxLayout(); shift_row.addWidget(QLabel("إزاحة كل الأسطر (ثوانٍ):"))
        self.shift_edit = QLineEdit("0.5"); self.shift_edit.setMaximumWidth(90)
        shift_row.addWidget(self.shift_edit)
        shift_row.addWidget(self._btn2("تطبيق الإزاحة", self._shift_all))
        shift_row.addWidget(self._btn2("بحث واستبدال", self.search_replace))
        shift_row.addStretch(1); tol.addLayout(shift_row)
        cue_ops = QHBoxLayout()
        cue_ops.addWidget(self._btn2("اقسم السطر", self.split_cue))
        cue_ops.addWidget(self._btn2("ادمج مع اللي بعده", self.merge_cue))
        cue_ops.addWidget(self._btn2("بدري ٠٫١", lambda: self.nudge(-0.1)))
        cue_ops.addWidget(self._btn2("متأخر ٠٫١", lambda: self.nudge(0.1)))
        cue_ops.addWidget(self._btn2("توقيت السطر", self.timing_dialog))
        cue_ops.addStretch(1); tol.addLayout(cue_ops)
        self.tab_panels["tools"] = tools; pl.addWidget(tools)
        # stats panel
        stats = QWidget(); stl = QVBoxLayout(stats); stl.setContentsMargins(0, 0, 0, 0)
        self.stats_lbl = QLabel(""); self.stats_lbl.setWordWrap(True)
        self.stats_lbl.setStyleSheet("font-size:17px; background:transparent;")
        stl.addWidget(self.stats_lbl)
        self.tab_panels["stats"] = stats; pl.addWidget(stats)
        # style panel: presets like web
        style = QWidget(); syl = QVBoxLayout(style); syl.setContentsMargins(0, 0, 0, 0)
        syl.addWidget(QLabel("أنماط جاهزة لمظهر الترجمة على المعاينة:"))
        preset_row = QHBoxLayout()
        for name, size, color, bg in (
                ("كلاسيك", 19, "#FFFFFF", "rgba(0,0,0,0.75)"),
                ("يوتيوب أصفر", 21, "#FFE14D", "rgba(0,0,0,0.65)"),
                ("سينما", 17, "#FFFFFF", "rgba(0,0,0,0.35)"),
                ("كبير وواضح", 26, "#FFFFFF", "rgba(0,0,0,0.85)")):
            preset_row.addWidget(self._btn2(name, lambda _c=False, s=size, c=color, b=bg:
                                            self._apply_sub_style(s, c, b)))
        preset_row.addStretch(1); syl.addLayout(preset_row)
        self.tab_panels["style"] = style; pl.addWidget(style)
        ll.addWidget(panel); ll.addStretch(1)
        for _k, _panel in self.tab_panels.items(): _panel.setVisible(_k == "qa")
        self.tab_btns["qa"].setObjectName("tabon")
        _sl.addWidget(left, 3)
        # ---- cue column card (web .cue-col) ----
        right = self._card("cuecol"); rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 10); rl.setSpacing(8)
        cue_toolbar = QWidget(); ctl2 = QHBoxLayout(cue_toolbar)
        ctl2.setContentsMargins(12, 10, 12, 2); ctl2.setSpacing(7)
        self.search_box = QLineEdit(); self.search_box.setPlaceholderText("بحث في الأسطر…")
        self.search_box.textChanged.connect(self._apply_search)
        ctl2.addWidget(self.search_box, 1)
        self.cues_lbl = QLabel(); ctl2.addWidget(self.cues_lbl)
        self.new_cue_btn = self._btn2("＋ سطر جديد", self.add_cue, "primary")
        ctl2.addWidget(self.new_cue_btn)
        self.undo_btn = self._btn2("تراجع", self.undo, None, "Ctrl+Z")
        self.redo_btn = self._btn2("إعادة", self.redo, None, "Ctrl+Y")
        ctl2.addWidget(self.undo_btn); ctl2.addWidget(self.redo_btn)
        rl.addWidget(cue_toolbar)
        auto_row = QHBoxLayout(); auto_row.setContentsMargins(12, 0, 12, 0)
        self.autoscroll_chk = QCheckBox("تمرير تلقائي"); self.autoscroll_chk.setChecked(True)
        auto_row.addWidget(self.autoscroll_chk); auto_row.addStretch(1)
        rl.addLayout(auto_row)
        self.cue_model = CueModel()
        self.table = QTableView(); self.table.setModel(self.cue_model)
        self.delegate = CueDelegate(self._t, self._scale); self.table.setItemDelegate(self.delegate)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setVisible(False); self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(96)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setShowGrid(False)
        self.table.selectionModel().selectionChanged.connect(lambda *_a: self.on_select(user=True))
        self.table.setAcceptDrops(True)
        self.table.dragEnterEvent = self.dragEnterEvent
        self.table.dropEvent = self.dropEvent
        rl.addWidget(self.table, 1)
        self.empty_cues_lbl = QLabel(); self.empty_cues_lbl.setWordWrap(True)
        self.empty_cues_lbl.setAlignment(Qt.AlignCenter); rl.addWidget(self.empty_cues_lbl)
        edit_box = QWidget(); ebl = QVBoxLayout(edit_box)
        ebl.setContentsMargins(12, 0, 12, 0); ebl.setSpacing(7)
        time_row = QHBoxLayout()
        time_row.addWidget(QLabel("من")); self.start_edit = QLineEdit(); time_row.addWidget(self.start_edit)
        time_row.addWidget(QLabel("إلى")); self.end_edit = QLineEdit(); time_row.addWidget(self.end_edit)
        self.apply_edit_btn = self._btn2("طبّق", self.apply_edit, "primary")
        self.apply_edit_btn.setMinimumWidth(92)
        time_row.addWidget(self.apply_edit_btn); ebl.addLayout(time_row)
        self.text_edit = QTextEdit(); self.text_edit.setMaximumHeight(74)
        self.text_edit.installEventFilter(self); ebl.addWidget(self.text_edit)
        row = QHBoxLayout()
        self.del_cue_btn = self._btn2("احذف السطر", self.delete_cue, "danger")
        row.addWidget(self.del_cue_btn); row.addStretch(1); ebl.addLayout(row)
        rl.addWidget(edit_box)
        _sl.addWidget(right, 2)
        # aliases kept for tour/older code paths
        self.home = self.stage; self.primary_btn = self.export_btn
        self.secondary_btn = self.asr_btn; self.step_lbls = []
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
        self._install_shortcuts(); self._apply_tooltips(); self.retranslate(); self.apply_theme()
    def _apply_tooltips(self):
        tips = {
         "home_open": "افتح فيديو من جهازك (Ctrl+O)", "open_subs_btn": "افتح ملف ترجمة جاهز SRT أو VTT",
         "home_sample": "جرّب بمثال جاهز من غير ما تفتح ملفاتك",
         "home_recent": "آخر فيديوهات فتحتها", "export_btn": "صدّر الترجمة (Ctrl+S)",
         "ai_btn": "اسمع واكتب الترجمة بالذكاء", "lite_btn": "وضع خفيف للأجهزة القديمة: حركة وموجة أقل",
         "lang_btn": "بدّل اللغة عربي / English", "more_btn": "أدوات أكثر",
         "help_btn": "مساعدة واختصارات لوحة المفاتيح", "play_btn": "شغّل / وقّف (مسافة)",
         "seek": "اسحب للتنقل في الفيديو", "speed_combo": "سرعة التشغيل",
         "loop_btn": "كرّر السطر الحالي", "in_btn": "علّم بداية القطع (I)",
         "out_btn": "علّم نهاية القطع (O)", "add_cut_btn": "اقطع الجزء المعلّم",
         "export_video_btn": "صدّر الفيديو بعد القص", "silence_btn": "اكتشف أجزاء الصمت",
         "timing_btn": "حسّن توقيت الأسطر تلقائيًا", "asr_btn": "اسمع واكتب الترجمة",
         "wave_btn": "أظهر أو اخفي الموجة الصوتية", "search_box": "ابحث في نص الأسطر",
         "new_cue_btn": "أضف سطر ترجمة جديد", "undo_btn": "تراجع (Ctrl+Z)",
         "redo_btn": "إعادة (Ctrl+Y)", "del_cue_btn": "احذف السطر المختار",
         "apply_edit_btn": "طبّق التعديل (Enter)", "zoom_slider": "تكبير الخط الزمني",
         "prev_cue_btn": "السطر اللي قبله (↑)", "next_cue_btn": "السطر اللي بعده (↓)",
         "back_btn": "ارجع ٠٫١ ثانية", "fwd_btn": "قدّم ٠٫١ ثانية",
         "clear_range_btn": "امسح تعليم بداية/نهاية القطع"}
        for attr, tip in tips.items():
            w = getattr(self, attr, None)
            if w is not None and not w.toolTip():
                w.setToolTip(tip)
    def resizeEvent(self, event):
        QMainWindow.resizeEvent(self, event)
        narrow = self.width() < 1150; tiny = self.width() < 1000
        if hasattr(self, "badge"):
            self.badge.setVisible(not narrow)
            self.project_name.setVisible(not narrow)
            self.prev_cue_btn.setVisible(not narrow)
            self.next_cue_btn.setVisible(not narrow)
            self.back_btn.setVisible(not narrow)
            self.fwd_btn.setVisible(not narrow)
            self.open_subs_btn.setVisible(not tiny)
            self.home_sample.setVisible(not tiny)
            self.step_pill.setVisible(not tiny)
            self.stage.setMinimumHeight(200 if tiny else 262)
            self.preview.setMinimumHeight(200 if tiny else 262)
        self._place_overlays()
    def _place_overlays(self):
        if not hasattr(self, "stage"):
            return
        w, h = self.stage.width(), self.stage.height()
        self.home_zone.setGeometry(24, 24, max(0, w - 48), max(0, h - 48)); self.home_zone.raise_()
        self.cue_now.setGeometry(40, max(0, h - 92), max(0, w - 80), 72); self.cue_now.raise_()
        pix = getattr(self, "_preview_pix", None)
        if pix is not None and not pix.isNull() and w > 80 and h > 80:
            self.preview.setPixmap(pix.scaled(w - 4, h - 4, Qt.KeepAspectRatio,
                                              Qt.SmoothTransformation))
    def _show_tab(self, key):
        for k, panel in self.tab_panels.items():
            panel.setVisible(k == key)
        for k, b in self.tab_btns.items():
            b.setObjectName("tabon" if k == key else "tab")
            b.setStyleSheet(b.styleSheet())
        self._fade_in(self.tab_panels[key], 160)
        if key == "stats": self._update_stats()
        if key == "qa": self._update_qa()
    def _update_qa(self):
        if not self.cues:
            self.qa_lbl.setText("لسه مفيش ترجمة — افتح فيديو ودوس «اسمع واكتب».")
            return
        rep = helpers.quality_report(self.cues); iss = rep["issues"]
        self.qa_lbl.setText(
            "النتيجة %s من ١٠٠ · متداخلة %s · طويلة %s · سريعة %s · قصيرة %s · فاضية %s"
            % tuple(helpers.arabic_digits(n) for n in (
                rep["score"], iss["overlap"], iss["long_line"],
                iss["fast"], iss["short"], iss["empty"])))
    def _update_stats(self):
        chars = sum(len(c.text) for c in self.cues)
        words = sum(len(c.text.split()) for c in self.cues)
        self.stats_lbl.setText(
            "الأسطر: %s    الكلمات: %s    الحروف: %s    مدة الفيديو: %s    القطوع: %s"
            % (helpers.arabic_digits(len(self.cues)), helpers.arabic_digits(words),
               helpers.arabic_digits(chars), core.fmt_clock(self.duration),
               helpers.arabic_digits(len(self.cuts))))
    def _fix_all(self):
        if not self.cues: self.toast("مفيش ترجمة لسه"); return
        self.snapshot(); self.cues, changed = helpers.fix_all(self.cues)
        self.refresh(); self._update_qa()
        self.toast("اتصلّح %s سطر — تقدر تتراجع" % helpers.arabic_digits(changed))
    def _sort_cues(self):
        self.snapshot(); self.cues = core.sort_cues(self.cues); self.refresh()
    def _shift_all(self):
        try: d = float(self.shift_edit.text())
        except Exception: self.toast("اكتب رقم ثوانٍ صحيح"); return
        self.snapshot()
        for c in self.cues:
            c.start = max(0.0, c.start + d); c.end = max(c.start + 0.1, c.end + d)
        self.refresh()
    def _apply_sub_style(self, size, color, bg):
        self._sub_style = (size, color, bg)
        self.cue_now.setStyleSheet(
            "background:%s; color:%s; font-size:%dpx; font-weight:bold;"
            "padding:8px 18px; border-radius:10px;" % (bg, color, int(size * self._scale())))
    def _toggle_lite(self):
        on = not bool(self.settings.get("lite"))
        self.settings.set("lite", on)
        self.lite_btn.setObjectName("toggleon" if on else "")
        self.lite_btn.setStyleSheet(self.lite_btn.styleSheet())
        self.toast("الوضع الخفيف شغال" if on else "الوضع الخفيف وقف")
    def _toggle_lang(self):
        self.settings.set("lang", "en" if self._lang() == "ar" else "ar")
        self.retranslate(); self.refresh()
    def _speed_changed(self, idx):
        self._speed = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)[idx]
    def _toggle_loop(self):
        self._loop_cue = not getattr(self, "_loop_cue", False)
        self.loop_btn.setObjectName("toggleon" if self._loop_cue else "")
        self.loop_btn.setStyleSheet(self.loop_btn.styleSheet())
    def _clear_range(self):
        self.mark_in = self.mark_out = None; self.range_lbl.setText("")
    def _apply_search(self, text):
        q = (text or "").strip().lower(); shown = 0
        for i, c in enumerate(self.cues):
            hide = bool(q) and q not in c.text.lower()
            self.table.setRowHidden(i, hide); shown += 0 if hide else 1
        if q and self.cues and shown == 0:
            self.empty_cues_lbl.setText("مفيش سطر فيه «%s» — جرّب كلمة تانية أو امسح البحث" % text.strip())
            self.empty_cues_lbl.setVisible(True)
        elif hasattr(self, "empty_cues_lbl"):
            self.empty_cues_lbl.setText(self.tr("empty_cues"))
            self.empty_cues_lbl.setVisible(not self.cues)
    def redo(self):
        stack = getattr(self, "redo_stack", [])
        if stack:
            self.undo_stack.append(([c.copy() for c in self.cues], list(self.cuts)))
            self.cues, self.cuts = stack.pop(); self.refresh(); self.say("تمت الإعادة")
    def _install_shortcuts(self):
        def sc(keys, fn):
            s = QShortcut(QKeySequence(keys), self); s.activated.connect(fn); return s
        sc("Ctrl+Z", self.undo); sc("Ctrl+Y", self.redo); sc("Ctrl+O", self.open_video)
        sc("Ctrl+/", self.shortcuts_dialog); sc("F1", self.shortcuts_dialog)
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
          "border:none; border-radius:14px;" % t["video"])
        st = getattr(self, "_sub_style", (19, "#FFFFFF", "rgba(0,0,0,0.75)"))
        self._apply_sub_style(*st)
        self.home_zone.setStyleSheet(
          "background:qradialgradient(cx:0.5, cy:0, radius:0.9, fx:0.5, fy:0,"
          " stop:0 %s, stop:1 %s); color:%s; font-size:21px; font-weight:bold;"
          "border:none; border-radius:14px; padding:24px;"
          % (t["chip"], t["video"], t["ink"]))
        self.drop_hint.setStyleSheet("background:%s; color:%s; font-size:19px; font-weight:bold;"
          "padding:14px; border:2px dashed %s; border-radius:12px;" % (t["cue_hi"], t["ink"], t["primary"]))
        self.toast_lbl.setStyleSheet("background:%s; color:%s; font-size:16px; font-weight:bold;"
          "padding:10px; border-radius:10px;" % (t["chip"], t["primary_ink"]))
        self.cue_model.hi = QColor(t["cue_hi"]); self.cue_model.ink = QColor(t["ink"])
        self.table.verticalHeader().setDefaultSectionSize(int(96 * self._scale()))
        self._update_steps(); self._place_overlays()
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
        self.lang_btn.setText("EN" if ar else "عربي")
        self.home_zone.setText(
            "لا يوجد فيديو بعد — وهذا عادي!\n"
            "اسحب فيديو إلى هنا أو اضغط «فتح فيديو». "
            "الفيديو لا يُرفع إلى أي مكان أبدًا." if ar else
            "No video yet — that's fine!\nDrag a video here or press Open video.")
        self.home_open.setText(self.tr("open_video"))
        self.home_sample.setText(self.tr("try_sample")); self.home_recent.setText(self.tr("recent"))
        if not self.video:
            self.preview.setText("")
        self.play_btn.setText(self.tr("play"))
        self.new_cue_btn.setText("＋ " + self.tr("new_cue")); self.del_cue_btn.setText(self.tr("delete_cue"))
        self.empty_cues_lbl.setText(self.tr("empty_cues"))
        self.drop_hint.setText("سيب الفيديو هنا — أو فيديو وترجمة مع بعض، أو مجلد كامل" if ar
                               else "Drop video here — or video + subtitles, or a whole folder")
        self._update_steps()
    def current_step(self):
        if not self.video and not self.cues: return 1
        if not self.cues: return 2
        return 3
    def _update_steps(self):
        if not hasattr(self, "home_zone"): return
        self.home_zone.setVisible(not self.video)
        self.cue_now.setVisible(bool(self.video and self.cue_now.text()))
        self.empty_cues_lbl.setVisible(not self.cues)
        if hasattr(self, "step_pill"):
            ar = self._lang() == "ar"; step = self.current_step()
            labels = ("١ افتح فيديو", "٢ اسمع واكتب", "٣ صدّر") if ar else ("1 Open", "2 Listen", "3 Export")
            self.step_pill.setText("   ←   ".join(
                ("● " + l) if i + 1 == step else l for i, l in enumerate(labels)))
            t = self._t()
            self.step_pill.setStyleSheet(
                "background:%s; color:%s; font-weight:bold; padding:6px 14px; border-radius:14px;"
                % (t["chip"], t["primary_ink"]))
        n = helpers.arabic_digits(len(self.cues)) if self._lang() == "ar" else len(self.cues)
        self.cues_lbl.setText("%s سطر" % n if self._lang() == "ar" else "%s cues" % n)
        self._place_overlays()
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
    def _anim_on(self):
        return bool(self.settings.get("animations", True)) and not self.settings.get("lite")
    def _fade_in(self, widget, ms=180):
        """Simple fade; no-op in lite/reduced-motion. Effect removed after
        so Win7 never keeps paying for it."""
        if not self._anim_on() or widget is None:
            return
        try:
            eff = QGraphicsOpacityEffect(widget); widget.setGraphicsEffect(eff)
            anim = QPropertyAnimation(eff, b"opacity", widget)
            anim.setDuration(ms); anim.setStartValue(0.25); anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            anim.finished.connect(lambda w=widget: w.setGraphicsEffect(None))
            self._anims = getattr(self, "_anims", []) + [anim]; anim.start()
        except Exception:
            pass
    def toast(self, msg):
        self.toast_lbl.setText(msg); self.toast_lbl.setVisible(True)
        self._fade_in(self.toast_lbl, 200)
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
        anim = QCheckBox("حركات بسيطة (ظهور ناعم ونبض خفيف — بتقف في الوضع الخفيف)")
        anim.setChecked(bool(self.settings.get("animations", True)))
        anim.toggled.connect(lambda on: self.settings.set("animations", bool(on))); lay.addWidget(anim)
        note = QLabel("الإعدادات بتتحفظ " + ("جنب البرنامج (وضع محمول)" if helpers.is_portable()
                                             else "في مجلد بيانات البرنامج"))
        note.setWordWrap(True); lay.addWidget(note)
        close = QPushButton("تمام"); close.setObjectName("primary"); close.clicked.connect(dlg.accept)
        lay.addWidget(close); dlg.exec_()
    def shortcuts_dialog(self):
        rows = [("مسافة", "شغّل / وقّف"), ("Ctrl+O", "افتح فيديو"), ("Ctrl+S / Ctrl+E", "صدّر الترجمة"),
                ("Ctrl+Z", "تراجع"), ("← / →", "٥ ثواني ورا / قدام"),
                ("↑ / ↓", "السطر اللي قبله / بعده"), ("Enter في صندوق التعديل", "طبّق التعديل"),
                ("I / O", "بداية / نهاية قطع"), ("Ctrl+Y", "إعادة"),
                ("Ctrl+/ أو F1", "ورقة الاختصارات دي"), ("Esc", "اقفل الورقة")]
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
                    " ومش بيظهر ولا بيتبعت لأي حد غير جوجل وقت ما تختار السماع الأونلاين بنفسك."
                    "\n⚠ ما تشاركش مجلد Data ولا ملف config.json مع أي حد — فيه مفتاحك.")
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
        save.clicked.connect(do_save); lay.addWidget(save)
        test_btn = QPushButton("اختبار المفتاح"); lay.addWidget(test_btn)
        def do_test():
            test_btn.setEnabled(False); test_btn.setText("بيختبر…")
            typed = field.text().strip()
            def done(res):
                ok, code = res
                test_btn.setEnabled(True); test_btn.setText("اختبار المفتاح")
                self.toast("المفتاح شغال" if ok else transcribe.gemini_error_ar(code))
            self.bg(lambda: transcribe.test_gemini_key(typed or None), done, busy=False)
        test_btn.clicked.connect(do_test); dlg.exec_()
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
        self.redo_stack = []
    def undo(self):
        if self.undo_stack:
            if not hasattr(self, "redo_stack"): self.redo_stack = []
            self.redo_stack.append(([c.copy() for c in self.cues], list(self.cuts)))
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
        if hasattr(self, "search_box"): self._apply_search(self.search_box.text())
        if hasattr(self, "qa_lbl"): self._update_qa(); self._update_stats()
        self._update_steps(); self.update_time(); self._autosave_soon()
    def update_time(self):
        self.time_lbl.setText("%s / %s" % (core.fmt_clock(self.position), core.fmt_clock(self.duration)))
        cur = next((i for i, c in enumerate(self.cues)
                    if c.start <= self.position <= c.end), -1)
        self.cue_now.setText(self.cues[cur].text if cur >= 0 else "")
        self.cue_now.setVisible(bool(self.video and cur >= 0))
        if hasattr(self, "cue_model"):
            prev = self.cue_model.current; self.cue_model.set_current(cur)
            if cur >= 0 and cur != prev and self._anim_on():
                self._pulse_cue()
            if cur >= 0 and cur != prev and self.play_proc and self.autoscroll_chk.isChecked():
                self.table.scrollTo(self.cue_model.index(cur, 0))
        if self.duration: self.seek.setValue(int(self.position / self.duration * 1000))
        for strip in (self.timeline, self.wave, self.film):
            strip.position = self.position; strip.update()
    def _shimmer(self, on):
        """Progress shimmer: alternate chunk gradient twice a second,
        only while work runs and animations are on."""
        if getattr(self, "_shimmer_timer", None) is None:
            self._shimmer_timer = QTimer(self); self._shimmer_phase = False
            def tick():
                self._shimmer_phase = not self._shimmer_phase
                t = self._t(); a, b = ((t["primary"], t["accent2"]) if self._shimmer_phase
                                       else (t["accent2"], t["primary"]))
                self.progress.setStyleSheet(
                    "QProgressBar{background:%s;border:none;border-radius:6px;}"
                    "QProgressBar::chunk{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
                    "stop:0 %s,stop:1 %s);border-radius:6px;}" % (t["surface"], a, b))
            self._shimmer_timer.timeout.connect(tick)
        if on and self._anim_on(): self._shimmer_timer.start(450)
        else: self._shimmer_timer.stop(); self.progress.setStyleSheet("")
    def _pulse_cue(self):
        # 6 short steps then stop: a gentle highlight pulse, no idle CPU.
        if getattr(self, "_pulse_timer", None) is None:
            self._pulse_timer = QTimer(self); self._pulse_step = 0
            def step():
                self._pulse_step += 1
                self.cue_model.pulse = max(0.0, 1.0 - self._pulse_step / 6.0)
                cur = self.cue_model.current
                if 0 <= cur < len(self.cues):
                    self.cue_model.dataChanged.emit(self.cue_model.index(cur, 0),
                                                    self.cue_model.index(cur, 0))
                if self._pulse_step >= 6:
                    self._pulse_timer.stop(); self.cue_model.pulse = 0.0
            self._pulse_timer.timeout.connect(step)
        self._pulse_step = 0; self.cue_model.pulse = 1.0
        self._pulse_timer.start(45)
    def bg(self, work, done, busy=True):
        worker = Worker(work); self._workers.append(worker)
        if busy:
            self.progress.setVisible(True); self.progress_lbl.setVisible(True)
            self.cancel_btn.setVisible(True); self._shimmer(True)
        def _done(result, w=worker):
            if w in self._workers: self._workers.remove(w)
            if not self._workers:
                self.progress.setVisible(False); self.progress_lbl.setVisible(False)
                self.cancel_btn.setVisible(False); self._shimmer(False)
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
            self._preview_pix = pix; self._place_overlays()
    def load_subs_path(self, path):
        try:
            with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
                cues = core.parse_subtitles(f.read(), path)
        except Exception:
            self.say("ما قدرتش أفتح ملف الترجمة ده"); return
        self.snapshot(); self.cues = cues; self.sub_path = path; self.refresh()
        self.say("اتفتحت الترجمة: %s سطر" % helpers.arabic_digits(len(cues)))
    # ---- drag & drop everywhere ----
    def _drag_highlight(self, on):
        t = self._t()
        self.stage.setStyleSheet(
            "QFrame#stage{background:%s; border:2px dashed %s; border-radius:14px;}"
            % (t["video"], t["accent2"] if on else t["border"]))
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction(); self.drop_hint.setVisible(True)
            self._fade_in(self.drop_hint, 140); self._drag_highlight(True)
    def dragLeaveEvent(self, e):
        self.drop_hint.setVisible(False); self._drag_highlight(False)
    def dropEvent(self, e):
        self.drop_hint.setVisible(False); self._drag_highlight(False)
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
                if not pix.isNull():
                    self._preview_pix = pix; self._place_overlays()
        self.bg(lambda: media.extract_frame(video, pos, 720), done, busy=False)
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
                self._preview_pix = pix; self._place_overlays()
            if not hasattr(self, "_scrub_timer"):
                self._scrub_timer = QTimer(self); self._scrub_timer.setSingleShot(True)
                self._scrub_timer.timeout.connect(self.show_frame)
            self._scrub_timer.start(100)  # Amanda: 80-120ms debounce
    def seek_to(self, t):
        self.position = t; self.update_time(); self.show_frame()
    def seek_to_selected(self):
        i = self.selected()
        if i is not None: self.seek_to(self.cues[i].start)
    def _tick(self):
        if self.play_proc:
            if getattr(self, "_loop_cue", False) and self.cues:
                cur = next((c for c in self.cues if c.start <= self.position <= c.end), None)
                if cur is not None and self.position >= cur.end - 0.25:
                    self.stop_play(); self.position = cur.start; self.play(); return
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
        self.range_lbl.setText("%s \u2192 %s" % (
            core.fmt_clock(self.mark_in or 0), core.fmt_clock(self.mark_out or 0)))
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
        langs = QHBoxLayout(); group = QButtonGroup(dlg); self._asr_lang = "auto"
        for val, label in (("auto", "تلقائي"), ("ar", "عربي / مصري"), ("en", "English")):
            rb = QRadioButton(label); rb.setChecked(val == "auto")
            rb.toggled.connect(lambda on, v=val: on and setattr(self, "_asr_lang", v))
            group.addButton(rb); langs.addWidget(rb)
        lay.addLayout(langs)
        row = QHBoxLayout()
        for t, eng in ((" أوفلاين whisper", "whisper"), (" أوفلاين Vosk", "vosk"),
                       (" Gemini أونلاين", "gemini")):
            b = QPushButton(t); b.setStyleSheet("font-size:15px; padding:10px;")
            b.clicked.connect(lambda _c=False, e=eng: (dlg.accept(), self._run_transcribe(e)))
            row.addWidget(b)
        lay.addLayout(row)
        mrow = QHBoxLayout()
        dl = QPushButton("نزّل نموذج Vosk العربي (318 ميجا، مرة واحدة)")
        dl.clicked.connect(lambda: (dlg.accept(), self._download_vosk_model()))
        imp = QPushButton("استورد نموذج…")
        imp.clicked.connect(lambda: (dlg.accept(), self._import_model()))
        mrow.addWidget(dl); mrow.addWidget(imp); lay.addLayout(mrow)
        wrow = QHBoxLayout()
        for m in transcribe.WHISPER_MODELS:
            wb = QPushButton("نزّل " + m["label"])
            wb.clicked.connect(lambda _c=False, mm=m: (dlg.accept(), self._download_whisper_model(mm)))
            wrow.addWidget(wb)
        lay.addLayout(wrow)
        dlg.exec_()
    def _download_vosk_model(self):
        from . import vosk_engine
        if not self.confirm("تنزيل نموذج Vosk",
              "هينزّل نموذج عربي مصري 318 ميجا مرة واحدة في Data\\models وبعدها السماع أوفلاين بالكامل.",
              "نزّله"):
            return
        dest = os.path.join(portable.data_dir(), "models", vosk_engine.VOSK_MODEL["name"] + ".zip")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        self.say(" بينزّل نموذج Vosk…")
        def work():
            ok, msg = transcribe.download_model(
                vosk_engine.VOSK_MODEL["url"], dest,
                sha256=vosk_engine.VOSK_MODEL["sha256"])
            if ok:
                ok, msg = transcribe.install_model_zip(dest)
                try: os.remove(dest)  # model extracted; zip not needed
                except OSError: pass
            return ok, msg
        def done(res):
            if res[0]:
                self.say(" نموذج Vosk جاهز — السماع أوفلاين دلوقتي")
                QMessageBox.information(self, "Vosk", "النموذج اتثبت في Data\\models. جرّب «أوفلاين Vosk» دلوقتي.")
            else:
                QMessageBox.warning(self, "Vosk", "التنزيل فشل (%s). تأكد من النت وجرّب تاني، أو استورد النموذج من ملف." % res[1])
        self.bg(work, done)
    def _download_whisper_model(self, m):
        if not self.confirm("تنزيل نموذج Whisper",
              "هينزّل %s مرة واحدة في Data\\models وبعدها السماع أوفلاين بالكامل." % m["label"],
              "نزّله"):
            return
        dest = os.path.join(portable.data_dir(), "models", m["name"])
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        self.say(" بينزّل نموذج Whisper…")
        def work():
            return transcribe.download_model(m["url"], dest, sha256=m["sha256"])
        def done(res):
            if res[0]:
                self.say(" نموذج Whisper جاهز — السماع أوفلاين دلوقتي")
                QMessageBox.information(self, "Whisper", "النموذج اتثبت. جرّب «أوفلاين whisper» دلوقتي.")
            else:
                QMessageBox.warning(self, "Whisper", "التنزيل فشل (%s). تأكد من النت وجرّب تاني." % res[1])
        self.bg(work, done)
    def _import_model(self):
        path, _ = QFileDialog.getOpenFileName(self, "استورد نموذج (zip أو bin)",
                                              "", "نماذج (*.zip *.bin);;الكل (*)")
        if not path:
            return
        if path.lower().endswith(".bin"):
            if os.path.getsize(path) < 10 * 1024 * 1024:
                self.say(" الملف ده صغير أوي على نموذج Whisper — شكله ناقص"); return
            dest = os.path.join(portable.data_dir(), "models", os.path.basename(path))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            import shutil; shutil.copyfile(path, dest + ".part")
            os.replace(dest + ".part", dest)
            self.say(" نموذج Whisper اتستورد: " + os.path.basename(path)); return
        ok, msg = transcribe.install_model_zip(path)
        self.say(" النموذج اتستورد" if ok else " الاستيراد فشل: " + msg)
    def _run_transcribe(self, engine):
        if engine == "gemini" and not self.confirm("سماع أونلاين",
              "الصوت هيروح لجوجل Gemini بمفتاحك عشان يتكتب.", "موافق — ابعت الصوت لجوجل"):
            return
        self.say(" بيسمع الفيديو… ده ممكن ياخد وقت")
        video, dur, lang = self.video, self.duration, getattr(self, "_asr_lang", "auto")
        def work():
            if engine == "whisper": return transcribe.transcribe_whisper(video, lang)
            if engine == "vosk": return transcribe.transcribe_vosk(video)
            return transcribe.transcribe_gemini(video, dur, lang)
        self.bg(work, lambda res: self._transcribe_done(res[0], res[1]))
    def _transcribe_done(self, cues, msg):
        if not cues:
            QMessageBox.warning(self, "اسمع واكتب",
              transcribe.gemini_error_ar(msg) if msg in (
                  "no-key", "quota", "key-rejected", "parse_error",
                  "no-speech", "network", "tls", "model",
                  "ffmpeg-needed", "ffmpeg-failed", "duration-unknown", "vosk-model-missing", "vosk-lib-missing", "whisper-not-installed")
              else "ما قدرش يكتب ترجمة (%s). جرّب محرك تاني." % msg)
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

def _ready():
    # Signal the native launcher / Setup that the window is really up.
    p = os.environ.get("FRAME_STUDIO_READY_FILE")
    if p:
        try:
            with open(p, "w") as f:
                f.write("ready")
        except Exception:
            pass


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
        _ready()
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(key)
    server.listen(key)
    win = Main(); win.show(); win.raise_(); win.activateWindow()
    _ready()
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
