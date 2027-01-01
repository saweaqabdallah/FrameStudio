# Frame Studio Native — Simple UI/UX Spec (UI-UX-SIMPLE)

Halwa's direction: **"make it look simpler"**. This spec is the design the native
standalone offline app (`frame-studio-native/`) should follow. Mockups live in
`ui-mockups/` (PNG at 1024×600 + 1280×800, plus `mockups.html`). Arabic RTL
first, Egyptian dialect labels, English only as a small secondary label.
Grandpa-grade clarity, still pleasant for halwa. Lightweight: flat colors, no
blur/glass/shadows/animation, Win7-safe rendering, works at 1024×600.

---

## 1. The whole app in three steps

The surface shows **only three big steps**, always visible as a step bar:

```
١ افتح فيديو  →  ٢ اسمع واكتب  →  ٣ صدّر
```

- Step bar sits under the title bar on every screen. Current step = filled
  green; done step = pale mint; future step = warm grey. In RTL step ١ is on
  the **right**, steps flow right→left.
- Each step has exactly **one** big primary button on screen (the next action).
  Never two competing primary buttons.
- Everything else — قص (cuts), تحسين التوقيت, الموجة الصوتية, صمت, أنماط,
  بحث/استبدال, إعدادات المفتاح, صيغ التصدير — lives behind **«أدوات أكثر ▾»**
  (top bar) or inside the export sheet. Hidden ≠ removed; one tap away, never
  shouting.
- Undo («تراجع») is the one exception: always visible in the top bar, plus
  Ctrl+Z. It is the safety net that makes big simple buttons feel safe.

### Screen flow
1. **Home (empty)** — mockup A. One dashed drop zone, one huge
   «افتح فيديو» button, one quiet secondary «افتح ترجمة جاهزة». Nothing else.
   Drag-and-drop onto the window works everywhere, not only the zone.
2. **Video open** — mockup B. Video + current-cue overlay, big play, seek bar,
   cue list, inline edit, one big «اسمع واكتب الترجمة» button (step ٢). When
   cues exist and look done, the primary button becomes «صدّر الترجمة»
   (step ٣) and «اسمع واكتب» demotes to secondary — the primary button always
   means "the next step".
3. **Listening** — mockups C1/C2. Modal sheet: progress, plain-language
   status, big red-outline «وقّف». Then preview sheet: cue count, first cues,
   «استبدل الترجمة الحالية» (primary) / «ضيفها عليها» (secondary) / tap
   outside or Esc = cancel, nothing changes.
4. **Export done** — mockup D. Big green ✓, file name, where it went,
   «افتح مكان الملف» + «ارجع للتحرير». Celebration is one line, not confetti.

---

## 2. Layout (one screen, no tabs)

Window: default 1180×720, **minimum 1024×600**, resizable. At minimum size
everything below must fit with no horizontal scroll and no clipped buttons.

```
┌ Title bar (54px): استوديو الترجمة · Frame Studio      [أدوات أكثر ▾] [تراجع] [يشتغل من غير نت] ┐
├ Step bar (52px):            [٣ صدّر] [٢ اسمع واكتب] [١ افتح فيديو]   (RTL: ١ rightmost)        ┤
├──────────────────────────────┬──────────────────────────────────────────────────────────────────┤
│ Cue column (~44%, left)      │ Video column (~56%, right = RTL start)                           │
│  الترجمة: ٤٨ سطر             │  video area 16:9, dark, current cue as overlay caption           │
│  cue rows (48px each)        │  [▶ شغّل 76×56]            00:08 / 00:42                          │
│  inline edit box (56px)      │  seek bar (LTR, amber knob)                                      │
│  [سطر جديد][احذف][تراجع]     │  [ اسمع واكتب الترجمة — full-width primary, 58px ]               │
├──────────────────────────────┴──────────────────────────────────────────────────────────────────┤
│ Hint/status line (one line, plain Arabic, never a log dump)                                     │
└─────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Video on the right in Arabic** (reading start), cue list on the left.
  English UI mirrors the whole layout (video left, cues right).
- Cue row = start time (LTR, small, green) + text (RTL, 17px). Current cue
  row: pale amber fill `#FFF3D6`, 2px amber border, bold text. Click a row =
  seek video there **and** load it into the inline edit box. Double-click is
  never required for anything.
- Inline edit box edits the selected cue's text; timing fields (من/إلى) and
  ±0.1 nudges move into «أدوات أكثر» → «توقيت السطر» popover, not the surface.
- The list auto-scrolls to keep the current cue visible during playback;
  scrolling manually pauses auto-scroll until the next play press.
- At 1280×800 the video grows taller and more cue rows show (≈8 vs 5);
  type sizes stay the same — extra space buys content, not bigger chrome.
- Narrower than ~900px (if allowed): stack video top, cues bottom; step bar
  stays. (Minimum 1024×600 makes this optional.)

## 3. Type, color, size tokens

Fonts (Win7 system, no downloads): **Tahoma** first (best Arabic on Win7),
fallback "Segoe UI", then Arial. Numbers/timestamps in the same font, always
LTR. **Do not rely on emoji** — Win7 has no color emoji; use words + simple
glyphs (▶ ✓ ▾) or drawn shapes. If an icon is used, an Arabic word sits with
it, never icon-only.

| Token | Value | Use |
|---|---|---|
| bg | `#F7F3EC` warm cream | window background |
| surface | `#FFFFFF` | cards, cue rows, sheets |
| ink | `#1F2430` | main text (contrast >12:1 on bg) |
| muted | `#5A6272` | hints, secondary labels (≥4.5:1) |
| primary | `#0E7C66` | primary buttons, active step, seek fill |
| primary-dark | `#0A5F4E` | primary text on light, badge text |
| amber | `#E8A33D` | seek knob, current-cue border, drop-zone dashes |
| cue-highlight | `#FFF3D6` | current cue row fill |
| chip | `#E6F4EF` | offline badge, done steps |
| dim | `#E9E4D8` | future steps, seek/progress track |
| border | `#D8D2C4` | hairlines, ghost buttons |
| video | `#14161F` | video area |
| success | `#1B7A43` | done ✓, success text |
| danger | `#B3261E` | stop/delete outlines and text only |

Sizes (px at 96dpi; Tk points ≈ px×0.75, PyQt px as-is):
- Title 20 bold · step labels 19 bold · primary button 21–23 bold
- Body/cue text **17** (never below 15 for content) · hints 14 · timestamps 14
- Tap targets: primary ≥58 high, secondary ≥48, cue rows 48, play 76×56,
  top-bar buttons ≥40 high. Spacing: 18 page padding, 12–16 gaps, 8 row gap.
- Corner radius 10–16 (Tkinter: simulate with flat frames + 1px borders if
  rounded is costly; flat is fine, color/size carry the design).
- «خط كبير» toggle stays (in أدوات أكثر): scales content text 17→20, rows
  48→56. Default is already big; the toggle is for low vision, not a fix.

## 4. Honest states (never fake, never scary)

- **Offline badge** always in title bar: «يشتغل من غير نت». It is a promise:
  core editing/export/transcription-offline never needs network.
- **Online actions are labelled at the button**, not in fine print:
  «اسمع واكتب بـGemini (أونلاين — الصوت بيروح لجوجل)» vs offline
  «اسمع واكتب (من غير نت)». Choosing online asks consent once per session
  with the same plain sentence; the offline path never asks.
- **Progress**: bar + percent in words («خلّص ٤٥ من ١٠٠») + rough time left +
  cues written so far + big «وقّف». Cancel really cancels and keeps partial
  cues only if the user chooses «خد اللي اتكتب» on the cancel sheet.
- **Errors**: one plain Arabic sentence + one fix button. Examples:
  - No engine: «محرك السماع مش متثبت لسه» [ثبّته دلوقتي] [استخدم Gemini أونلاين]
  - No speech: «ما سمعتش كلام واضح في الفيديو ده» [جرّب تاني] [اقفل]
  - Key rejected: «المفتاح مرفوض من جوجل» [افتح إعدادات المفتاح]
  - Always end with the reassurance when true: «مش هيتغير حاجة في ترجمتك».
  - Technical detail (HTTP code, log path) behind a small «تفاصيل» expander.
- **Empty states** say the next action, warmly: home screen (A); cues empty
  after video opens: «لسه مفيش ترجمة — دوس اسمع واكتب وأنا أكتبها لك».
- **Status/hint line** at the bottom: one short sentence about what just
  happened or what to do next («دوس على أي سطر عشان الفيديو يروح له»).
  Never stack messages; latest wins.

## 5. «أدوات أكثر» menu (everything demoted, grouped)

One dropdown/sheet, grouped with plain headings, 48px rows, word-first:

- **الترجمة**: افتح ترجمة جاهزة · احفظ الترجمة · بحث واستبدال · توقيت السطر
  (من/إلى/±0.1) · اقسم السطر · ادمج مع اللي بعده · أنماط الترجمة
- **الفيديو والقص**: بداية قطع (I) · نهاية قطع (O) · أضف القطع · القطوع
  الحالية · الاحتفاظ بالمحدد فقط · صدّر الفيديو المقطوع · الموجة الصوتية ·
  اقترح صمت · تحسين التوقيت
- **السماع والذكاء**: محرك السماع (أوفلاين/أونلاين) · لغة السماع ·
  إعدادات مفتاح Gemini (حفظ + اختبار) · ترجمة بالذكاء
- **البرنامج**: خط كبير · اللغة عربي/English · اختصارات لوحة المفاتيح · عن

Export (step ٣) opens a small sheet, not a menu maze: format as three big
choices «SRT (الأشهر)» / «VTT» / «نص عادي», destination shown in words
(«جنب الفيديو»), one primary «صدّر». ASS + burn-in + cut-video export live
under «خيارات أكثر» inside that sheet.

## 6. Keyboard (listed in-app, simple)

| Key | Action | Key | Action |
|---|---|---|---|
| Space | شغّل / وقّف | Ctrl+Z | تراجع |
| ←/→ | ٥ ثواني ورا/قدام | Ctrl+O | افتح فيديو |
| ↑/↓ | السطر اللي قبله/بعده | Ctrl+S | احفظ الترجمة |
| Enter (in edit box) | طبّق التعديل | Esc | اقفل الورقة/إلغاء |
| I / O | بداية/نهاية قطع | Ctrl+E | صدّر |

Arrow keys follow time, not text direction: → is always forward in time.

## 7. RTL rules

- Whole layout mirrors for Arabic: step ١ rightmost, video right, cues left,
  primary action at the reading-start side of button pairs (right in RTL).
- **Timeline/seek/progress always LTR** (left = start, right = end, playhead
  moves right). Reason: every editor and player the user has seen works this
  way; mirroring time causes real mistakes. The seek knob and fill make the
  direction obvious.
- Timestamps, file names, percentages-as-digits: LTR runs inside RTL text;
  isolate them (in Tk, separate labels; in Qt, unicode isolates) so bidi
  never scrambles «00:08 / 00:42» or `geography-lesson.srt`.
- Arabic-Indic numerals (٤٨) for counts in sentences; Western digits for
  timestamps and file names. Percent in words («٤٥ من ١٠٠») avoids ٪ bidi
  and glyph problems on Win7 fonts.
- Cue text aligns right (RTL) / left (English cue auto-detect per cue is a
  nice-to-have; UI language decides by default).

## 8. What to REMOVE / hide from the current UI (ranked by impact)

Current native `app.py` shows ~18 buttons at once (6 top + 7 tools row +
5 edit row + play/stop + checkbox). Current web UI is similar. Ranked:

1. **Kill the 7-button tools row** under the video (موجة/صمت/توقيت/I/O/قطع/
   تصدير فيديو) → «أدوات أكثر». Biggest single simplification.
2. **Add the 3-step bar** and make the primary button follow the step.
   Users should never wonder "what now?".
3. **Top bar from 6 buttons → 2** (أدوات أكثر، تراجع) + offline badge.
   افتح فيديو/ترجمة/احفظ/بحث/اسمع واكتب move to their step or the menu.
4. **Cue table (Treeview 4 columns) → cue rows** (time + text only). The
   #/start/end columns are spreadsheet thinking; end time shows in the
   توقيت السطر popover. Rows are taller, text bigger.
5. **Edit row declutter**: من/إلى entries + ±0.1 + طبّق التعديل leave the
   surface. Editing text + Enter applies; timing lives in its popover.
   Keep only [سطر جديد] [احذف السطر] [تراجع] under the list.
6. **Waveform + timeline canvases hidden by default**; they appear inside
   أدوات أكثر → قص/توقيت mode, or as a slim strip under the seek bar only
   after «الموجة الصوتية» is requested. Default surface = video + seek only.
7. **Auto-subtitles dialog**: replace the text-dump engine picker with two
   big choice cards: «من غير نت (أوفلاين)» with ready/not-installed state,
   «بـGemini (أونلاين)» with the consent sentence. Language = 3 big radio
   pills (تلقائي/عربي-مصري/English). Setup instructions behind «إزاي أثبّته؟».
8. **Yes/No/Cancel messageboxes → sheets** with verb-labelled buttons
   («استبدل الترجمة الحالية» not «نعم»). No dialog asks a question whose
   buttons don't restate the answer.
9. **Status text**: replace technical strings («ffmpeg مش موجود…») with
   plain outcome + fix button (see §4). Paths/logs behind «تفاصيل».
10. **Emoji in labels**: keep at most one simple glyph per button and always
    with words; test on Win7 Tahoma — if it renders as a box, drop it.
    (Mockup PNGs already use words + drawn shapes only, for this reason.)

## 9. Toolkit notes (Tkinter now, PyQt5-safe later)

- Tkinter: build with flat `tk.Frame`/`tk.Label`/`tk.Button` and explicit
  bg/fg/font from §3; ttk themes fight the palette — use ttk only for
  scrollbar/progressbar, styled flat. Cue list = `Canvas` + row frames or
  `Listbox` with 48px rows via font/height; custom rows need Canvas.
  Sheets = `Toplevel` centered, dimmed parent via a translucent overlay
  frame (or simply modal + grab). Progress = Canvas bar (full control).
- PyQt5: same tokens map 1:1 to QSS; `QListWidget` custom item widgets for
  cue rows; `QDialog` sheets; set `layoutDirection` per language, but force
  `Qt.LeftToRight` on seek/progress/timestamp widgets.
- Either way: no animation except progress fill; redraw on state change
  only; all colors/fonts from one constants table so lite/Win7 stays cheap.

## 10. Acceptance checklist for the builder

- [ ] First screen: one obvious action, readable from 2 meters.
- [ ] 1024×600: no clipped/overlapping controls on all 4 screens.
- [ ] A new user can go فيديو → اسمع واكتب → صدّر touching only primary
      buttons, without opening أدوات أكثر.
- [ ] Every button ≥48px high (primary ≥58), content text ≥15px.
- [ ] Offline badge visible; online action labelled before consent.
- [ ] Cancel during listening works; preview before replace; undo visible.
- [ ] Errors: plain sentence + one fix; no raw exceptions/paths on surface.
- [ ] RTL: steps/video right, timeline LTR, timestamps unscrambled.
- [ ] Win7 Tahoma: no tofu boxes in any label.
