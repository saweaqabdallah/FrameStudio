# Performance — video opening / سرعة فتح الفيديو

Measured 2027-01-01 in the Linux VM (headless Qt, generated videos).
Win7/2GB numbers will differ; relative gains hold. "Responsive" = time
until `open_video_path` returns and the UI can take input again.
"Duration" = timeline/duration known. "Thumb" = first frame visible.
Waveform is lazy since 1.2.1 (computed only when the strip is shown),
so it no longer counts against opening.

## Before (1.2.0) → After (1.2.1), fresh open

| Video | Responsive | Duration | First frame | Waveform (auto, hidden) |
|---|---|---|---|---|
| small 1MB 480p 9s | 10ms → 12ms | 1111ms → **498ms** | 1111ms → **614ms** | 1795ms → lazy |
| big 118MB 1080p 20s | 8ms → 6ms | 3300ms → **407ms** | 3300ms → **911ms** | 3883ms → lazy |
| 4K 60MB 12s | 13ms → 6ms | 2305ms → **190ms** | 2305ms → **403ms** | 2992ms → lazy |
| long 97MB 30min | 10ms → 6ms | 1016ms → **115ms** | 1016ms → **146ms** | 21524ms → lazy |

## Cached reopen (same file again)

Duration + thumbnail come from the on-disk cache (path+size+mtime key):
**14–82ms** total, no ffprobe/ffmpeg process at all (was 287–601ms).

## Bottlenecks found and fixed

1. **Duration waited for the thumbnail** — probe and frame extraction ran
   sequentially in one worker; the timeline only updated after both.
   Now parallel workers; duration lands first.
2. **PNG thumbnail at 640px** — full frame decode + PNG encode
   (1080p: ~1100ms, 192KB). Now keyframe-only decode
   (`-skip_frame nokey`) + JPEG at 480px (~600ms worst case, ~13KB),
   accurate decode as fallback.
3. **Hidden waveform auto-decoded the whole audio** on every open
   (30min video: 21.5s of CPU, all PCM samples held in RAM twice).
   Now lazy: computed only when the waveform strip is shown, streamed
   in chunks keeping only per-bucket peaks (30min: 6.8s, ~13MB RSS),
   then cached.
4. **No duration cache** — every reopen paid an ffprobe process
   (~200–300ms). Duration is cached beside peaks/thumbnail.
5. **Autosave on every refresh** — JSON write per UI refresh; now
   debounced 800ms.
6. **Folder scan unbounded** — capped entries/subfolders scanned.
7. Tk fallback opened synchronously (probe blocked the window);
   now background probe + streaming peaks, same as Qt.

Cancel («وقّف» beside the progress bar) ignores in-flight
probe/thumbnail/waveform results via a generation token; dropping a
new video supersedes the old one the same way.
