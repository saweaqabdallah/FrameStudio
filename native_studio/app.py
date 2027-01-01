# -*- coding: utf-8 -*-
"""Frame Studio Native - real offline desktop app (Tkinter, no browser).
Python 3.8+ stdlib only. ffmpeg/ffplay optional for video preview/export."""
import os, queue, sys, threading, time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from . import core, media, portable, transcribe

APP_DIR = media.APP_DIR
AUTOSAVE_LEGACY = os.path.join(APP_DIR, "autosave-project.json")


def autosave_path():
    """All writes in Data/ (portable rule), never beside the app."""
    return os.path.join(portable.data_dir(), "autosave", "project.json")

L = {
 "title": "Frame Studio Native — استوديو الترجمة",
 "open_video": "🎬 افتح فيديو", "open_subs": "📄 افتح ترجمة", "save_subs": "💾 احفظ الترجمة",
 "play": "▶ شغّل", "stop": "⏹ وقّف", "add": "➕ سطر", "delete": "🗑 احذف", "split": "✂ اقسم",
 "merge": "🔗 ادمج", "undo": "↩ تراجع", "search": "🔍 بحث/استبدال",
 "cut_in": "I بداية قطع", "cut_out": "O نهاية قطع", "add_cut": "➕ أضف القطع",
 "export_video": "🎞 صدّر الفيديو المقطوع", "wave": "🌊 الموجة الصوتية",
 "silence": "🤫 اقترح صمت", "timing": "🎯 تحسين التوقيت", "auto": "🎙️ اسمع واكتب",
 "big": "🔠 خط كبير", "ready": "جاهز — بيشتغل أوفلاين من غير متصفح",
}

class App(object):
    def __init__(self, root):
        self.root = root
        root.title(L["title"]); root.geometry("1180x720"); root.minsize(900, 560)
        self.video = ""; self.duration = 0.0; self.position = 0.0
        self.cues = []; self.cuts = []; self.keep_only = tk.BooleanVar(value=False)
        self.undo_stack = []; self.peaks = []; self.play_proc = None; self.play_started = 0.0
        self.mark_in = None; self._seek_guard = False; self._ui_queue = queue.Queue(); self.big_font = tk.BooleanVar(value=False)
        self._build(); self._load_autosave(); self.refresh_all()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._tick()

    # ---------- layout ----------
    def _build(self):
        top = ttk.Frame(self.root, padding=6); top.pack(fill="x")
        for text, cmd in [(L["open_video"], self.open_video), (L["open_subs"], self.open_subs),
                          (L["save_subs"], self.save_subs), (L["undo"], self.undo),
                          (L["search"], self.search_replace), (L["auto"], self.auto_subtitles)]:
            ttk.Button(top, text=text, command=cmd).pack(side="left", padx=2)
        ttk.Checkbutton(top, text=L["big"], variable=self.big_font,
                        command=self.apply_font).pack(side="right")
        self.status = ttk.Label(self.root, text=L["ready"], anchor="w")
        self.status.pack(side="bottom", fill="x", padx=6, pady=2)

        main = ttk.PanedWindow(self.root, orient="horizontal"); main.pack(fill="both", expand=True)
        left = ttk.Frame(main, padding=6); right = ttk.Frame(main, padding=6)
        main.add(left, weight=3); main.add(right, weight=2)

        self.preview = tk.Label(left, text="🎬\nافتح فيديو عشان يظهر هنا\nOpen a video",
                                bg="#1a1a2e", fg="#eeeeee", height=12)
        self.preview.pack(fill="both", expand=True)
        self.cue_now = tk.Label(left, text="", bg="#000000", fg="#ffffff",
                                font=("Arial", 14, "bold"), wraplength=520, pady=6)
        self.cue_now.pack(fill="x")
        ctl = ttk.Frame(left); ctl.pack(fill="x", pady=4)
        ttk.Button(ctl, text=L["play"], command=self.play).pack(side="left", padx=2)
        ttk.Button(ctl, text=L["stop"], command=self.stop_play).pack(side="left", padx=2)
        self.time_lbl = ttk.Label(ctl, text="00:00:00.0 / 00:00:00.0"); self.time_lbl.pack(side="left", padx=8)
        self.seek = ttk.Scale(left, from_=0, to=100, command=self.on_seek); self.seek.pack(fill="x")
        self.timeline = tk.Canvas(left, height=54, bg="#22223a", highlightthickness=0)
        self.timeline.pack(fill="x", pady=4)
        self.timeline.bind("<Button-1>", self.on_timeline_click)
        self.wave_canvas = tk.Canvas(left, height=64, bg="#14142a", highlightthickness=0)
        self.wave_canvas.pack(fill="x")
        tools = ttk.Frame(left); tools.pack(fill="x", pady=4)
        for text, cmd in [(L["wave"], self.compute_wave), (L["silence"], self.suggest_silence),
                          (L["timing"], self.improve_timing), (L["cut_in"], lambda: self.mark(True)),
                          (L["cut_out"], lambda: self.mark(False)), (L["add_cut"], self.add_cut),
                          (L["export_video"], self.export_video)]:
            ttk.Button(tools, text=text, command=cmd).pack(side="left", padx=2)
        ttk.Checkbutton(left, text="الاحتفاظ بالمحدد فقط / Keep only marked",
                        variable=self.keep_only).pack(anchor="w")
        self.cuts_lbl = ttk.Label(left, text="القطوع: لا شيء / Cuts: none", wraplength=560)
        self.cuts_lbl.pack(anchor="w")

        cols = ("n", "start", "end", "text")
        self.tree = ttk.Treeview(right, columns=cols, show="headings", height=18)
        for c, w, t in [("n", 36, "#"), ("start", 86, "البداية"), ("end", 86, "النهاية"), ("text", 330, "النص")]:
            self.tree.heading(c, text=t); self.tree.column(c, width=w)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Double-1>", lambda e: self.seek_to_selected())
        edit = ttk.Frame(right); edit.pack(fill="x", pady=4)
        ttk.Label(edit, text="من").grid(row=0, column=0)
        self.start_var = tk.StringVar(); ttk.Entry(edit, textvariable=self.start_var, width=12).grid(row=0, column=1)
        ttk.Label(edit, text="إلى").grid(row=0, column=2)
        self.end_var = tk.StringVar(); ttk.Entry(edit, textvariable=self.end_var, width=12).grid(row=0, column=3)
        for i, (t, d) in enumerate([("-0.1", -0.1), ("+0.1", 0.1)]):
            ttk.Button(edit, text=t, command=lambda d=d: self.nudge(d)).grid(row=0, column=4 + i)
        self.text_box = tk.Text(right, height=3, wrap="word", font=("Arial", 13))
        self.text_box.pack(fill="x")
        btns = ttk.Frame(right); btns.pack(fill="x", pady=4)
        for text, cmd in [("✔ طبّق التعديل", self.apply_edit), (L["add"], self.add_cue),
                          (L["delete"], self.delete_cue), (L["split"], self.split_cue),
                          (L["merge"], self.merge_cue)]:
            ttk.Button(btns, text=text, command=cmd).pack(side="left", padx=2)

    def apply_font(self):
        size = 14 if self.big_font.get() else 11
        style = ttk.Style()
        style.configure("Treeview", font=("Arial", size), rowheight=int(size * 2.1))
        self.text_box.configure(font=("Arial", size + 3))

    # ---------- helpers ----------
    def post_ui(self, fn): self._ui_queue.put(fn)
    def say(self, msg): self.status.configure(text=msg)
    def snapshot(self):
        self.undo_stack.append(([c.copy() for c in self.cues], list(self.cuts)))
        if len(self.undo_stack) > 50: self.undo_stack.pop(0)
    def undo(self):
        if not self.undo_stack: return
        self.cues, self.cuts = self.undo_stack.pop(); self.refresh_all(); self.say("↩ تم التراجع")
    def selected_index(self):
        sel = self.tree.selection()
        return self.tree.index(sel[0]) if sel else None
    def autosave(self):
        try:
            path = autosave_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(core.project_to_json(self.video, self.cues, self.cuts, self.keep_only.get()))
            self._autosave_warned = False
        except Exception:
            if not getattr(self, "_autosave_warned", False):
                self._autosave_warned = True
                self.say("⚠ ما قدرتش أحفظ نسخة احتياطية تلقائية — احفظ الترجمة بنفسك")
    def _load_autosave(self):
        try:
            cand = autosave_path()
            if not os.path.isfile(cand):
                cand = AUTOSAVE_LEGACY
            with open(cand, "r", encoding="utf-8") as f:
                self.video, self.cues, self.cuts, keep = core.project_from_json(f.read())
            self.keep_only.set(keep)
            if self.video and os.path.isfile(self.video):
                video = self.video
                def _probe():
                    dur = media.probe_duration(video)
                    self.post_ui(lambda: setattr(self, "duration", dur) or self.refresh_all())
                threading.Thread(target=_probe, daemon=True).start()
        except Exception:
            pass

    def refresh_all(self):
        for item in self.tree.get_children(): self.tree.delete(item)
        for i, c in enumerate(self.cues, 1):
            self.tree.insert("", "end", values=(i, core.fmt_time(c.start), core.fmt_time(c.end),
                                                c.text.replace("\n", " ⏎ ")))
        self.cuts_lbl.configure(text="القطوع / Cuts: " + (
            "، ".join("%s–%s" % (core.fmt_clock(a), core.fmt_clock(b)) for a, b in self.cuts) or "لا شيء"))
        self.draw_timeline(); self.draw_wave(); self.update_time(); self.autosave()

    def draw_timeline(self):
        cv = self.timeline; cv.delete("all")
        w = max(cv.winfo_width(), 200); dur = max(self.duration, 1.0)
        for a, b in core.kept_segments(self.cuts, dur, self.keep_only.get()) if self.cuts else []:
            cv.create_rectangle(a / dur * w, 34, b / dur * w, 48, fill="#2e7d32", outline="")
        for a, b in self.cuts:
            cv.create_rectangle(a / dur * w, 34, b / dur * w, 48, fill="#b71c1c", outline="")
        for c in self.cues:
            cv.create_rectangle(c.start / dur * w, 6, max(c.end / dur * w, c.start / dur * w + 2), 28,
                                fill="#5e35b1", outline="")
        x = self.position / dur * w
        cv.create_line(x, 0, x, 54, fill="#ffd54f", width=2)

    def draw_wave(self):
        cv = self.wave_canvas; cv.delete("all")
        if not self.peaks:
            cv.create_text(8, 30, anchor="w", fill="#8888aa",
                           text="🌊 دوس «الموجة الصوتية» بعد فتح فيديو (محتاج ffmpeg)")
            return
        w = max(cv.winfo_width(), 200); h = 64; step = w / float(len(self.peaks))
        for i, p in enumerate(self.peaks):
            y = p * (h / 2 - 2)
            cv.create_line(i * step, h / 2 - y, i * step, h / 2 + y, fill="#4fc3f7")
        if self.duration:
            x = self.position / self.duration * w
            cv.create_line(x, 0, x, h, fill="#ffd54f", width=2)

    def update_time(self):
        self.time_lbl.configure(text="%s / %s" % (core.fmt_clock(self.position),
                                                  core.fmt_clock(self.duration)))
        now = ""
        for c in self.cues:
            if c.start <= self.position <= c.end: now = c.text; break
        self.cue_now.configure(text=now)
        if self.duration and not self._seek_guard:
            self._seek_guard = True
            try: self.seek.set(self.position / self.duration * 100)
            finally: self._seek_guard = False

    # ---------- video ----------
    def open_video(self):
        path = filedialog.askopenfilename(
            title="افتح فيديو", filetypes=[("Video", "*.mp4 *.mkv *.webm *.avi *.mov *.mp3 *.wav *.m4a"),
                                           ("All", "*.*")])
        if not path: return
        self.video = path; self.position = 0.0; self.peaks = []; self.duration = 0.0
        self.say("بيفتح %s …" % os.path.basename(path))
        self.show_frame(); self.refresh_all()  # instant; probe in background
        def _probe():
            dur = media.probe_duration(path)
            def done():
                if self.video != path: return
                self.duration = dur
                self.say("🎬 " + os.path.basename(path) + (
                    " — المدة " + core.fmt_clock(dur) if dur
                    else " — ffmpeg مش موجود: التحرير شغال، المعاينة/التصدير محتاجين ffmpeg (شوف README)"))
                self.refresh_all()
            self.post_ui(done)
        threading.Thread(target=_probe, daemon=True).start()

    def show_frame(self):
        if not self.video: return
        def work():
            png = media.extract_frame(self.video, self.position, 480, fmt="png")
            if png:
                def show():
                    try:
                        img = tk.PhotoImage(data=png)
                        self.preview.configure(image=img, text=""); self.preview.image = img
                    except Exception:
                        pass
                self.post_ui(show)
        threading.Thread(target=work, daemon=True).start()

    def play(self):
        if not self.video:
            messagebox.showinfo("Frame Studio", "افتح فيديو الأول / Open a video first"); return
        self.stop_play()
        proc = media.play_video(self.video, self.position)
        if proc is None:
            messagebox.showwarning("ffplay", "ffplay مش موجود — نزّل ffmpeg وحطه في مجلد tools "
                                             "(التعليمات في README). تحرير الترجمة شغال أوفلاين عادي.")
            return
        self.play_proc = proc; self.play_started = time.time() - self.position
        self.say("▶ بيشغّل في نافذة ffplay — المؤشر هنا بيتحرك معاه")

    def stop_play(self):
        if self.play_proc and self.play_proc.poll() is None:
            try: self.play_proc.terminate()
            except Exception: pass
        self.play_proc = None

    def on_seek(self, value):
        if self._seek_guard: return
        if self.duration:
            self.position = float(value) / 100.0 * self.duration
            self.update_time(); self.draw_timeline(); self.draw_wave()

    def on_timeline_click(self, event):
        if self.duration:
            self.position = event.x / float(max(self.timeline.winfo_width(), 1)) * self.duration
            self.update_time(); self.draw_timeline(); self.draw_wave(); self.show_frame()

    def seek_to_selected(self):
        i = self.selected_index()
        if i is not None:
            self.position = self.cues[i].start
            self.update_time(); self.draw_timeline(); self.show_frame()

    def _tick(self):
        try:
            while True: self._ui_queue.get_nowait()()
        except queue.Empty:
            pass
        if self.play_proc:
            if self.play_proc.poll() is not None:
                self.play_proc = None; self.show_frame()
            else:
                self.position = min(time.time() - self.play_started, self.duration or 1e9)
                self.update_time(); self.draw_timeline(); self.draw_wave()
        self.root.after(200, self._tick)

    # ---------- subtitles ----------
    def open_subs(self):
        path = filedialog.askopenfilename(filetypes=[("Subtitles", "*.srt *.vtt *.ass *.ssa *.txt"),
                                                     ("All", "*.*")])
        if not path: return
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            cues = core.parse_subtitles(f.read(), path)
        self.snapshot(); self.cues = cues; self.refresh_all()
        self.say("📄 اتفتح %d سطر من %s" % (len(cues), os.path.basename(path)))

    def save_subs(self):
        if not self.cues:
            messagebox.showinfo("Frame Studio", "مفيش ترجمة لسه"); return
        path = filedialog.asksaveasfilename(defaultextension=".srt",
                    filetypes=[("SRT", "*.srt"), ("VTT", "*.vtt"), ("ASS", "*.ass"), ("TXT", "*.txt")])
        if not path: return
        fmt = path.lower().rsplit(".", 1)[-1]
        cues = self.cues
        if self.cuts and messagebox.askyesno("القطوع", "تظبط التوقيتات على الفيديو بعد القطع؟"):
            cues = core.shift_cues_through_cuts(
                cues, core.kept_segments(self.cuts, self.duration, self.keep_only.get()))
        with open(path, "w", encoding="utf-8") as f:
            f.write(core.export_subtitles(cues, fmt if fmt in ("srt", "vtt", "ass", "txt") else "srt"))
        self.say("💾 اتحفظت الترجمة: " + path)

    def on_select(self, _e=None):
        i = self.selected_index()
        if i is None: return
        c = self.cues[i]
        self.start_var.set(core.fmt_time(c.start)); self.end_var.set(core.fmt_time(c.end))
        self.text_box.delete("1.0", "end"); self.text_box.insert("1.0", c.text)

    def apply_edit(self):
        i = self.selected_index()
        if i is None: return
        self.snapshot()
        self.cues[i] = core.Cue(core.parse_time(self.start_var.get()),
                                core.parse_time(self.end_var.get()),
                                self.text_box.get("1.0", "end").strip())
        self.cues = core.sort_cues(self.cues); self.refresh_all()

    def add_cue(self):
        self.snapshot()
        self.cues = core.sort_cues(self.cues + [core.Cue(self.position, self.position + 2.5, "نص جديد")])
        self.refresh_all()

    def delete_cue(self):
        i = self.selected_index()
        if i is None: return
        self.snapshot(); del self.cues[i]; self.refresh_all()

    def split_cue(self):
        i = self.selected_index()
        if i is None: return
        self.snapshot()
        a, b = core.split_cue(self.cues[i], self.position if self.cues[i].start < self.position < self.cues[i].end else None)
        self.cues[i:i+1] = [a, b]; self.refresh_all()

    def merge_cue(self):
        i = self.selected_index()
        if i is None or i + 1 >= len(self.cues): return
        self.snapshot()
        self.cues[i:i+2] = [core.merge_cues(self.cues[i], self.cues[i+1])]; self.refresh_all()

    def nudge(self, delta):
        i = self.selected_index()
        if i is None: return
        self.snapshot()
        self.cues[i].start = max(0.0, self.cues[i].start + delta)
        self.cues[i].end = max(self.cues[i].start + 0.1, self.cues[i].end + delta)
        self.refresh_all(); self.on_select()

    def search_replace(self):
        find = simpledialog.askstring("بحث", "ابحث عن:")
        if not find: return
        repl = simpledialog.askstring("استبدال", "استبدل بـ:") or ""
        self.snapshot(); n = 0
        for c in self.cues:
            if find in c.text: c.text = c.text.replace(find, repl); n += 1
        self.refresh_all(); self.say("🔍 اتبدل في %d سطر" % n)

    # ---------- cuts / waveform / timing ----------
    def mark(self, is_in):
        if is_in: self.mark_in = self.position; self.say("I = " + core.fmt_clock(self.position))
        else: self.mark_out = self.position; self.say("O = " + core.fmt_clock(self.position))

    def add_cut(self):
        if getattr(self, "mark_in", None) is None or getattr(self, "mark_out", None) is None:
            messagebox.showinfo("القطع", "حدد I و O الأول من المؤشر"); return
        self.snapshot()
        self.cuts = core.normalize_ranges(self.cuts + [(self.mark_in, self.mark_out)], self.duration or None)
        self.refresh_all()

    def compute_wave(self, then=None):
        if not self.video:
            messagebox.showinfo("Frame Studio", "افتح فيديو الأول"); return
        if not media.ffmpeg():
            messagebox.showwarning("ffmpeg", "الموجة محتاجة ffmpeg في مجلد tools (شوف README)"); return
        self.say("🌊 بيحسب الموجة الصوتية…")
        def work():
            peaks = media.extract_peaks(self.video, self.duration, 900)
            def done():
                self.peaks = peaks; self.draw_wave()
                self.say("🌊 الموجة جاهزة" if peaks else "مفيش صوت في الفيديو ده")
                if then and peaks: then()
            self.post_ui(done)
        threading.Thread(target=work, daemon=True).start()

    def suggest_silence(self):
        if not self.peaks: self.compute_wave(then=self.suggest_silence); return
        ranges = core.silence_ranges(self.peaks, self.duration)
        if not ranges:
            messagebox.showinfo("الصمت", "مفيش صمت طويل واضح"); return
        txt = "\n".join("%s – %s" % (core.fmt_clock(a), core.fmt_clock(b)) for a, b in ranges[:20])
        if messagebox.askyesno("اقتراحات صمت", txt + "\n\nتضيفها كلها كقطوع؟ (تقدر تتراجع)"):
            self.snapshot()
            self.cuts = core.normalize_ranges(self.cuts + ranges, self.duration or None)
            self.refresh_all()

    def improve_timing(self):
        if not self.cues:
            messagebox.showinfo("التوقيت", "مفيش ترجمة لسه"); return
        if not self.peaks: self.compute_wave(then=self.improve_timing); return
        new, changed = core.improve_time_codes(self.cues, self.peaks, self.duration)
        if not changed:
            messagebox.showinfo("🎯 تحسين التوقيت", "التوقيتات كويسة أصلًا"); return
        if messagebox.askyesno("🎯 تحسين التوقيت",
                               "هيتظبط %d سطر على بداية/نهاية الكلام. النص مش هيتغير. تطبّق؟" % changed):
            self.snapshot(); self.cues = new; self.refresh_all()
            self.say("🎯 اتظبط %d سطر (Ctrl+Z للتراجع)" % changed)

    def export_video(self):
        if not self.video:
            messagebox.showinfo("Frame Studio", "افتح فيديو الأول"); return
        if not media.ffmpeg():
            messagebox.showwarning("ffmpeg", "تصدير الفيديو محتاج ffmpeg — نزّله وحطه في مجلد tools "
                                             "(التعليمات في README). الترجمة نفسها بتتحفظ أوفلاين من غيره.")
            return
        segments = core.kept_segments(self.cuts, self.duration, self.keep_only.get()) \
            if self.cuts else [(0.0, self.duration)]
        out = filedialog.asksaveasfilename(defaultextension=".mp4", filetypes=[("MP4", "*.mp4")])
        if not out: return
        burn = None
        if self.cues and messagebox.askyesno("حرق الترجمة", "تحرق الترجمة جوه الفيديو؟"):
            burn = os.path.join(APP_DIR, "burn-temp.srt")
            with open(burn, "w", encoding="utf-8") as f:
                f.write(core.to_srt(core.shift_cues_through_cuts(self.cues, segments)))
        self.say("🎞 بيصدّر… استنى شوية")
        def work():
            ok, msg = media.export_cut_video(self.video, segments, out, lite=True, burn_srt=burn)
            self.post_ui(lambda: (self.say("🎞 اتصدّر: " + out) if ok
                                        else messagebox.showerror("التصدير فشل", msg[-400:])))
        threading.Thread(target=work, daemon=True).start()

    # ---------- auto subtitles ----------
    def auto_subtitles(self):
        if not self.video:
            messagebox.showinfo("🎙️ اسمع واكتب", "افتح فيديو الأول"); return
        st = transcribe.offline_status()
        win = tk.Toplevel(self.root); win.title("🎙️ اسمع واكتب — ترجمة تلقائية"); win.geometry("560x420")
        txt = tk.Text(win, wrap="word", font=("Arial", 12)); txt.pack(fill="both", expand=True, padx=8, pady=8)
        lines = ["اختر محرك السماع:\n",
                 "1) أوفلاين whisper.cpp: " + ("جاهز ✓" if st["whisper"] and st["whisper_model"]
                    else "مش متثبت — حط whisper-cli.exe في tools\\ ونموذج ggml في models\\ (شوف README)"),
                 "2) أوفلاين Vosk: " + ("جاهز ✓" if st["vosk_model"] else "مش متثبت — حط مجلد نموذج vosk في models\\"),
                 "3) أونلاين Gemini بمفتاحك المحفوظ: " + ("المفتاح موجود ✓" if transcribe.saved_gemini_key()
                    else "مفيش مفتاح محفوظ") + " — الصوت بيروح لجوجل، بموافقتك بس.",
                 "\nالبرنامج نفسه بيشتغل أوفلاين بالكامل من غير أي محرك."]
        txt.insert("1.0", "\n".join(lines)); txt.configure(state="disabled")
        lang = tk.StringVar(value="auto")
        row = ttk.Frame(win); row.pack(fill="x", padx=8)
        for val, label in [("auto", "تلقائي"), ("ar", "عربي/مصري"), ("en", "English")]:
            ttk.Radiobutton(row, text=label, variable=lang, value=val).pack(side="left", padx=4)
        btns = ttk.Frame(win); btns.pack(fill="x", padx=8, pady=8)
        ttk.Button(btns, text="🎙️ أوفلاين whisper",
                   command=lambda: self._run_transcribe(win, "whisper", lang.get())).pack(side="left", padx=2)
        ttk.Button(btns, text="🎙️ أوفلاين Vosk",
                   command=lambda: self._run_transcribe(win, "vosk", lang.get())).pack(side="left", padx=2)
        ttk.Button(btns, text="☁️ Gemini أونلاين",
                   command=lambda: self._run_transcribe(win, "gemini", lang.get())).pack(side="left", padx=2)

    def _run_transcribe(self, win, engine, lang):
        if engine == "gemini" and not messagebox.askyesno(
                "موافقة", "الصوت هيتبعت لجوجل Gemini بمفتاحك عشان يتكتب. موافق؟"):
            return
        win.destroy(); self.say("🎙️ بيسمع الفيديو… ده ممكن ياخد وقت")
        def work():
            if engine == "whisper": cues, msg = transcribe.transcribe_whisper(self.video, lang)
            elif engine == "vosk": cues, msg = transcribe.transcribe_vosk(self.video)
            else: cues, msg = transcribe.transcribe_gemini(self.video, self.duration, lang)
            self.post_ui(lambda: self._transcribe_done(cues, msg))
        threading.Thread(target=work, daemon=True).start()

    def _transcribe_done(self, cues, msg):
        if not cues:
            messagebox.showwarning("🎙️ اسمع واكتب",
                "ما قدرش يكتب ترجمة (%s). شوف تعليمات المحركات في README." % msg)
            self.say("🎙️ فشل السماع: " + msg); return
        preview = "\n".join("%s  %s" % (core.fmt_clock(c.start), c.text.replace("\n", " "))
                            for c in cues[:12])
        choice = messagebox.askyesnocancel("🎙️ ترجمة جاهزة",
            "اتكتب %d سطر:\n\n%s\n\nنعم = استبدال الترجمة الحالية\nلا = إضافتها عليها\nإلغاء = سيبها" %
            (len(cues), preview))
        if choice is None: return
        self.snapshot()
        self.cues = cues if choice else core.sort_cues(self.cues + cues)
        self.refresh_all(); self.say("🎙️ اتكتبت %d سطر ترجمة (Ctrl+Z للتراجع)" % len(cues))

    def on_close(self):
        self.stop_play(); self.autosave(); self.root.destroy()

def main(argv=None):
    root = tk.Tk()
    app = App(root)
    argv = argv if argv is not None else sys.argv[1:]
    if argv and os.path.isfile(argv[0]):
        app.video = argv[0]; app.duration = media.probe_duration(argv[0])
        app.show_frame(); app.refresh_all()
    root.mainloop()
    return 0

if __name__ == "__main__":
    sys.exit(main())
