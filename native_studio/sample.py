# -*- coding: utf-8 -*-
"""«جرّب بمثال»: tiny offline sample project. Uses bundled sample/ files if
present; otherwise generates a small tone video with ffmpeg, else falls back
to a subtitle-only sample. Never needs network."""
import os, shutil, subprocess, sys
from . import core, media

SAMPLE_SRT = (
    "1\n00:00:00,500 --> 00:00:02,800\nأهلًا بيك في استوديو الترجمة\n\n"
    "2\n00:00:03,200 --> 00:00:05,800\nده مثال جاهز عشان تجرّب براحتك\n\n"
    "3\n00:00:06,200 --> 00:00:08,800\nدوس على أي سطر والفيديو هيروح له\n\n"
    "4\n00:00:09,200 --> 00:00:11,800\nعدّل النص، وبعدين صدّر الترجمة\n")

def bundled_sample():
    folder = os.path.join(media.APP_DIR, "sample")
    video = os.path.join(folder, "sample.mp4")
    sub = os.path.join(folder, "sample.srt")
    return (video if os.path.isfile(video) else None,
            sub if os.path.isfile(sub) else None)

def _generate_video(path):
    ff = media.ffmpeg()
    if not ff:
        return False
    cmd = [ff, "-y", "-v", "error",
           "-f", "lavfi", "-i", "gradients=s=320x180:r=10:d=12:"
           "c0=0x0E7C66:c1=0xE8A33D:c2=0x14161F:c3=0xF7F3EC",
           "-f", "lavfi", "-i", "sine=frequency=440:d=12",
           "-filter_complex", "[1:a]volume='if(lt(mod(t,3),2),0.25,0)':eval=frame[a]",
           "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "34", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "48k",
           "-shortest", path]
    kw = {}
    if sys.platform.startswith("win"):
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=120, **kw)
        return r.returncode == 0 and os.path.isfile(path)
    except Exception:
        return False

def ensure_sample(data_dir):
    """Return (video_path_or_None, srt_path). Copies bundled sample into the
    data dir so exporting beside it never touches the install folder."""
    folder = os.path.join(data_dir, "sample")
    try:
        if not os.path.isdir(folder):
            os.makedirs(folder)
    except Exception:
        folder = data_dir
    video = os.path.join(folder, "sample.mp4")
    sub = os.path.join(folder, "sample.srt")
    bundled_video, bundled_sub = bundled_sample()
    if not os.path.isfile(sub):
        if bundled_sub:
            try: shutil.copyfile(bundled_sub, sub)
            except Exception: pass
        if not os.path.isfile(sub):
            with open(sub, "w", encoding="utf-8") as f:
                f.write(SAMPLE_SRT)
    if not os.path.isfile(video):
        if bundled_video:
            try: shutil.copyfile(bundled_video, video)
            except Exception: pass
        if not os.path.isfile(video):
            _generate_video(video)
    return (video if os.path.isfile(video) else None, sub)
