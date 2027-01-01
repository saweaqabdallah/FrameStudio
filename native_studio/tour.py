# -*- coding: utf-8 -*-
"""First-run guided tour: dim overlay + spotlight hole + Arabic card.
5-7 steps, skippable, replayable from Help «جولة تعريفية». No animation."""
from PyQt5.QtCore import Qt, QRect, QRectF
from PyQt5.QtGui import QPainter, QColor, QPainterPath, QPen
from PyQt5.QtWidgets import QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout
from . import helpers

def _steps(win):
    if win.current_step() == 1:
        return [
            (win.step_lbls[0], "أهلًا بيك", "البرنامج كله ٣ خطوات: افتح فيديو، اسمع واكتب، صدّر."),
            (win.home_open, "١ افتح فيديو", "دوس هنا، أو اسحب فيديو وسيبه في أي مكان في النافذة. "
             "تقدر تسحب فيديو وترجمة مع بعض، أو مجلد كامل."),
            (win.home_sample, "جرّب بمثال", "مش جاهز بفيديو؟ دوس «جرّب بمثال» وتدرّب على مثال جاهز من غير نت."),
            (win.more_btn, "أدوات أكثر", "كل الأدوات المتقدمة هنا: قص، موجة صوتية، توقيت، إعدادات. "
             "مش هتحتاجها في الشغل العادي."),
            (win.step_lbls[2], "٣ صدّر", "في الآخر صدّر الترجمة SRT جنب الفيديو بضغطة واحدة. "
             "البرنامج بيشتغل من غير نت."),
        ]
    return [
        (win.primary_btn, "الزر الكبير", "الزر الأخضر الكبير دايمًا هو الخطوة الجاية: "
         "اسمع واكتب، وبعدين صدّر."),
        (win.table, "سطور الترجمة", "دوس على أي سطر والفيديو هيروح له، وعدّل نصه تحت. "
         "السطر الحالي مظلّل بالأصفر."),
        (win.text_edit, "تعديل سريع", "اكتب التعديل ودوس Enter. وزر «تراجع» فوق دايمًا موجود."),
        (win.more_btn, "أدوات أكثر", "قص، موجة صوتية، تحسين توقيت، جودة الترجمة، "
         "و«جهّز للنشر» — كلها هنا."),
        (win.help_btn, "مساعدة", "من هنا تقدر تعيد الجولة دي أي وقت، وتشوف اختصارات لوحة المفاتيح."),
        (win.step_lbls[2], "٣ صدّر", "لما تخلّص، الزر الكبير هيبقى «صدّر الترجمة». بالتوفيق!"),
    ]

class TourOverlay(QWidget):
    def __init__(self, win):
        super(TourOverlay, self).__init__(win)
        self.win = win; self.steps = _steps(win); self.index = 0
        self.setGeometry(win.rect()); self.raise_(); self.show()
        self.card = QWidget(self)
        self.card.setStyleSheet(
            "background:#1F2436; color:#EEF0F8; border:2px solid #8B7CF6; border-radius:14px;")
        lay = QVBoxLayout(self.card)
        self.title = QLabel(); self.title.setStyleSheet(
            "font-size:20px; font-weight:bold; border:none;")
        self.body = QLabel(); self.body.setWordWrap(True)
        self.body.setStyleSheet("font-size:16px; border:none;")
        lay.addWidget(self.title); lay.addWidget(self.body)
        row = QHBoxLayout()
        self.skip_btn = QPushButton("تخطّي الجولة"); self.skip_btn.clicked.connect(self.finish)
        self.next_btn = QPushButton("التالي"); self.next_btn.clicked.connect(self.next_step)
        self.next_btn.setStyleSheet("background:#8B7CF6; color:white; font-weight:bold;"
                                    "font-size:17px; padding:10px 22px; border-radius:10px;")
        row.addWidget(self.skip_btn); row.addStretch(1); row.addWidget(self.next_btn)
        lay.addLayout(row)
        self.card.show()
        self._show_step()
    def _target_rect(self):
        widget = self.steps[self.index][0]
        if widget is None or not widget.isVisible():
            return QRect(self.width() // 2 - 90, 60, 180, 60)
        top_left = widget.mapTo(self.win, widget.rect().topLeft())
        return QRect(top_left, widget.size()).adjusted(-6, -6, 6, 6)
    def _show_step(self):
        _w, title, body = self.steps[self.index]
        self.title.setText("%s  (%s من %s)" % (title, helpers.arabic_digits(self.index + 1),
                                               helpers.arabic_digits(len(self.steps))))
        self.body.setText(body)
        self.next_btn.setText("تمام، فهمت" if self.index == len(self.steps) - 1 else "التالي")
        rect = self._target_rect()
        card_w, card_h = 420, 210
        x = max(12, min(self.width() - card_w - 12, rect.center().x() - card_w // 2))
        y = rect.bottom() + 16
        if y + card_h > self.height() - 8:
            y = max(8, rect.top() - card_h - 16)
        self.card.setGeometry(x, y, card_w, card_h); self.card.raise_(); self.update()
    def next_step(self):
        if self.index + 1 >= len(self.steps):
            self.finish(); return
        self.index += 1; self._show_step()
    def finish(self):
        self.win.settings.set("tour_seen", True)
        self.hide(); self.deleteLater()
        if getattr(self.win, "_tour", None) is self:
            self.win._tour = None
    def paintEvent(self, _e):
        painter = QPainter(self)
        path = QPainterPath(); path.addRect(QRectF(self.rect()))
        hole = QPainterPath(); hole.addRoundedRect(QRectF(self._target_rect()), 12, 12)
        painter.fillPath(path.subtracted(hole), QColor(10, 12, 20, 165))
        painter.setPen(QPen(QColor("#E8A33D"), 3)); painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(self._target_rect(), 12, 12)
        painter.end()
    def mousePressEvent(self, e):
        if not self.card.geometry().contains(e.pos()):
            self.finish()
    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.finish()
    def resizeEvent(self, _e):
        if hasattr(self, "title"):
            self._show_step()

def start(win):
    old = getattr(win, "_tour", None)
    if old is not None:
        try: old.finish()
        except Exception: pass
    win._tour = TourOverlay(win)
    return win._tour
