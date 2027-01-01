#!/usr/bin/env python3
"""Assemble the fully portable Frame Studio package (Phase 1).

Layout (PortableApps App/Data separation, OBS/VS Code marker pre-shipped):
  FrameStudio/FrameStudio.exe   only double-click target (own C launcher)
  FrameStudio/App/              code + sample + runtime/ + tools/ + licenses/
  FrameStudio/Data/             all writes (settings/cache/logs/tmp/autosave)
  FrameStudio/portable.txt      marker
  FrameStudio/README-AR.txt README-EN.txt LICENSE THIRD_PARTY_NOTICES.md
  FrameStudio/SHA256SUMS.txt

Cross-assembled from Linux: embeddable Python 3.8.10 + PyQt5 5.15.9/
Qt 5.15.2 trimmed + UCRT forwarders + Gyan FFmpeg 9.1 essentials
(Win7-clean PE imports, see App/tools/BUILD-INFO.txt).
Deterministic zip: sorted entries, fixed timestamp.
"""
import hashlib, os, shutil, subprocess, sys, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
WORK = os.path.join(REPO, "..", "exe-build")
DL = os.path.join(WORK, "downloads")
OUT_ROOT = os.path.join(WORK, "portable")
OUT = os.path.join(OUT_ROOT, "FrameStudio")
APP = os.path.join(OUT, "App")
RUNTIME = os.path.join(APP, "runtime")
LLD = "/usr/lib/llvm-23/bin/lld-link"
RC = "/usr/lib/llvm-23/bin/llvm-rc"
ZIP_DATE = (2027, 1, 1, 0, 0, 0)

QT_DLLS = ["Qt5Core.dll", "Qt5Gui.dll", "Qt5Widgets.dll", "Qt5Network.dll",
           "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
           "vcruntime140.dll", "vcruntime140_1.dll"]  # no Svg/ANGLE; Network=single-instance
QT_PLUGINS = ["platforms/qwindows.dll", "styles/qwindowsvistastyle.dll",
              "imageformats/qjpeg.dll", "imageformats/qpng.dll",
              "imageformats/qico.dll", "imageformats/qgif.dll",
              "imageformats/qsvg.dll", "iconengines/qsvgicon.dll"]
PYQT_PYD = ["QtCore.pyd", "QtGui.pyd", "QtWidgets.pyd", "QtNetwork.pyd",
            "Qt.pyd", "sip.pyd"]


def _trim_stdlib(zpath):
    """Drop stdlib parts the app never imports (test/idle/tk/...)."""
    drop = ("test/", "idlelib/", "tkinter/", "turtle.py", "turtledemo/",
            "ensurepip/", "lib2to3/", "pydoc_data/", "distutils/",
            "unittest/", "doctest.py", "pdb.py", "profile.py", "cProfile.py")
    tmp = zpath + ".tmp"
    with zipfile.ZipFile(zpath) as zin, zipfile.ZipFile(
            tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zout:
        for item in zin.infolist():
            if item.filename.startswith(drop):
                continue
            zout.writestr(item, zin.read(item.filename))
    os.replace(tmp, zpath)
    print("stdlib trimmed:", os.path.getsize(zpath))


def extract(zpath, dest, want, rename=None):
    n = 0
    with zipfile.ZipFile(zpath) as z:
        for info in z.infolist():
            if info.is_dir() or not want(info.filename):
                continue
            rel = rename(info.filename) if rename else info.filename
            target = os.path.join(dest, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            n += 1
    return n


def build_launcher():
    build = os.path.join(WORK, "build-portable")
    os.makedirs(build, exist_ok=True)
    defs = {
        "kernel32": ["GetModuleFileNameW", "GetCommandLineW", "LoadLibraryW",
                     "GetProcAddress", "GetLastError",
                     "SetEnvironmentVariableW", "GetEnvironmentVariableW",
                     "SetCurrentDirectoryW", "GetProcessHeap", "HeapAlloc",
                     "ExitProcess"],
        "user32": ["MessageBoxW"],
        "ucrtbase": ["_get_osfhandle"],
        "shell32": ["CommandLineToArgvW"],
    }
    libs = []
    for dll, syms in defs.items():
        deff = os.path.join(build, dll + ".def")
        with open(deff, "w") as f:
            f.write("LIBRARY %s\nEXPORTS\n%s\n" % (dll, "\n".join(syms)))
        lib = os.path.join(build, dll + ".lib")
        subprocess.run([LLD, "-lib", "-def:" + deff, "-out:" + lib,
                        "-machine:x64"], check=True)
        libs.append(lib)
    obj = os.path.join(build, "launcher_embed.obj")
    subprocess.run(["clang", "--target=x86_64-pc-windows-msvc", "-O2",
                    "-nostdlib", "-fno-builtin", "-fno-stack-protector",
                    "-mno-stack-arg-probe", "-c",
                    os.path.join(HERE, "launcher_embed.c"), "-o", obj],
                   check=True)
    # icon + version metadata (own launcher, never renamed pythonw)
    shutil.copy(os.path.join(REPO, "icons", "FrameStudio.ico"), build)
    shutil.copy(os.path.join(REPO, "icons", "FrameStudio.rc"), build)
    res = os.path.join(build, "FrameStudio.res")
    subprocess.run([RC, "/fo", res, os.path.join(build, "FrameStudio.rc")],
                   check=True)
    exe = os.path.join(OUT, "FrameStudio.exe")
    subprocess.run([LLD, "-subsystem:windows,6.0", "-entry:mainCRTStartup",
                    obj, res] + libs + ["-out:" + exe], check=True)
    return exe


def main():
    if os.path.isdir(OUT_ROOT):
        shutil.rmtree(OUT_ROOT)
    os.makedirs(RUNTIME)
    site = os.path.join(RUNTIME, "Lib", "site-packages")
    os.makedirs(site)

    n = extract(os.path.join(DL, "python-3.8.10-embed-amd64.zip"), RUNTIME,
                lambda p: p not in ("python.exe", "pythonw.exe",
                                    "python38._pth"))
    print("python embed files:", n)
    _trim_stdlib(os.path.join(RUNTIME, "python38.zip"))
    with open(os.path.join(RUNTIME, "python38._pth"), "w") as f:
        f.write("python38.zip\n.\n..\nLib\\site-packages\n")

    qtbin = "PyQt5/Qt5/bin/"
    n = extract(os.path.join(DL, "PyQt5_Qt5-5.15.2-py3-none-win_amd64.whl"),
                site,
                lambda p: (p.startswith(qtbin) and
                           os.path.basename(p) in QT_DLLS) or
                          p in ("PyQt5/Qt5/plugins/" + q for q in QT_PLUGINS))
    print("Qt files:", n)
    n = extract(os.path.join(DL, "PyQt5-5.15.9-cp37-abi3-win_amd64.whl"),
                site,
                lambda p: p in ("PyQt5/__init__.py",) or
                          (p.startswith("PyQt5/") and
                           os.path.basename(p) in PYQT_PYD))
    print("PyQt5 files:", n)
    n = extract(os.path.join(DL, "PyQt5_sip-12.12.2-cp38-cp38-win_amd64.whl"),
                site, lambda p: p.startswith("PyQt5/sip"))
    print("sip files:", n)

    # UCRT forwarders + ucrtbase (Win7 without KB2999226): runtime root
    # (found via PATH/app-dir) AND tools/ (ffmpeg runs standalone too).
    import tarfile
    tools = os.path.join(APP, "tools")
    os.makedirs(tools)
    with tarfile.open(os.path.join(DL, "vs2015_runtime.tar.bz2")) as t:
        members = [m for m in t.getmembers()
                   if "/" not in m.name and
                   (m.name.startswith("api-ms-win-") or
                    m.name == "ucrtbase.dll")]
        for m in members:
            data = t.extractfile(m).read()
            for dest in (RUNTIME, tools):
                with open(os.path.join(dest, m.name), "wb") as dst:
                    dst.write(data)
    print("UCRT files x2:", len(members))

    # FFmpeg 9.1 essentials static (Gyan): ffmpeg/ffplay/ffprobe + license
    ffzip = os.path.join(DL, "ffexp", "gyan-essentials.zip")
    n = extract(ffzip, tools,
                lambda p: "/bin/" in p and p.endswith(".exe")
                and "ffprobe" not in p,  # duration via ffmpeg banner
                rename=lambda p: os.path.basename(p))
    extract(ffzip, tools,
            lambda p: p.endswith("/LICENSE") or p.endswith("/README.txt"),
            rename=lambda p: "LICENSE-ffmpeg.txt" if p.endswith("LICENSE")
            else "README-ffmpeg.txt")
    print("ffmpeg tools:", n)
    # Vosk lib (Apache-2.0) into tools/vosk: subsystem 5.2, msvcrt only
    vosk_dir = os.path.join(tools, "vosk")
    os.makedirs(vosk_dir)
    n = extract(os.path.join(DL, "vosk-0.3.45-py3-none-win_amd64.whl"),
                vosk_dir,
                lambda p: p.startswith("vosk/") and p.endswith(".dll"),
                rename=lambda p: os.path.basename(p))
    print("vosk dlls:", n)
    # whisper.cpp self-built no-AVX2 SSE4.2, subsystem 6.0, UCRT fwd
    shutil.copyfile(os.path.join(DL, "whisper-cli-win7-x64.exe"),
                    os.path.join(tools, "whisper-cli.exe"))
    print("whisper-cli bundled")
    with open(os.path.join(tools, "BUILD-INFO.txt"), "w") as f:
        f.write(
            "FFmpeg 9.1-essentials_build-www.gyan.dev (GPL v3, static)\n"
            "Builder: Gyan (gyan.dev), one of the two Windows builders\n"
            "  linked from ffmpeg.org\n"
            "Source archive: https://www.gyan.dev/ffmpeg/builds/"
            "ffmpeg-release-essentials.zip\n"
            "Archive SHA-256: b9bbbb3acece000cbeec994f856649354e52c7738078"
            "41e78908374b24d658fd (matches publisher .sha256)\n"
            "Downloaded: 2027-01-01\n"
            "Win7 evidence: PE subsystem 5.2 on all three exes; imported\n"
            "  DLLs are Win7-era + api-ms-win-crt-* (UCRT forwarders +\n"
            "  ucrtbase.dll bundled beside them, so no KB2999226 needed);\n"
            "  no Win8+ functions imported (no WaitOnAddress,\n"
            "  GetSystemTimePreciseAsFileTime, SetThreadDescription,\n"
            "  ProcessPrng/bcryptprimitives). BtbN master shared was\n"
            "  tested and REJECTED for importing those Win8/10 functions.\n"
            "  Gyan 4.4.1 shared was rejected as too old (decoder CVEs).\n"
            "Verified: ffmpeg/ffprobe -version run under Wine 9.0.\n"
            "Real Windows 7 run is the release gate on the owner's PC.\n"
            "License: LICENSE-ffmpeg.txt; corresponding source:\n"
            "  https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz and\n"
            "  https://www.gyan.dev/ffmpeg/builds/\n")

    # App code + sample + docs
    shutil.copy(os.path.join(REPO, "main.py"), APP)
    shutil.copytree(os.path.join(REPO, "native_studio"),
                    os.path.join(APP, "native_studio"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(os.path.join(REPO, "sample"), os.path.join(APP, "sample"))
    os.makedirs(os.path.join(APP, "models"), exist_ok=True)
    lic = os.path.join(APP, "licenses")
    os.makedirs(lic)
    for doc, dest in (("LICENSE", OUT), ("THIRD_PARTY_NOTICES.md", OUT),
                      ("README.ar.md", OUT), ("README.md", APP),
                      ("CHANGELOG.md", APP)):
        p = os.path.join(REPO, doc)
        if os.path.isfile(p):
            shutil.copy(p, dest)
    # Python/Qt license texts from wheels/embed if present
    extract(os.path.join(DL, "python-3.8.10-embed-amd64.zip"), lic,
            lambda p: p == "LICENSE.txt",
            rename=lambda p: "LICENSE-python.txt")

    # Data skeleton + marker + readmes
    for sub in ("cache", "logs", "tmp", "autosave", "models"):
        os.makedirs(os.path.join(OUT, "Data", sub))
        open(os.path.join(OUT, "Data", sub, ".keep"), "w").close()
    with open(os.path.join(OUT, "portable.txt"), "w") as f:
        f.write("Frame Studio portable marker. Data/ holds all settings.\n"
                "Delete this whole folder to uninstall.\n")
    for name in ("README-AR.txt", "README-EN.txt"):
        shutil.copy(os.path.join(HERE, name), OUT)

    exe = build_launcher()
    print("exe:", exe, os.path.getsize(exe), "bytes")

    # SHA256SUMS inside package (all files except itself)
    lines = []
    for root, _dirs, files in os.walk(OUT):
        for fn in sorted(files):
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, OUT).replace(os.sep, "/")
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            lines.append("%s  %s" % (h.hexdigest(), rel))
    with open(os.path.join(OUT, "SHA256SUMS.txt"), "w") as f:
        f.write("\n".join(sorted(lines)) + "\n")

    total = sum(os.path.getsize(os.path.join(r, fn))
                for r, _d, fs in os.walk(OUT) for fn in fs)
    print("folder total MB: %.1f, files: %d" % (total / 1048576.0, len(lines) + 1))

    # Deterministic zip, single top folder, ASCII paths
    zip_path = os.path.join(REPO, "..",
                            "FrameStudio-v1.3.7-win7-x64-portable.zip")
    entries = []
    for root, _dirs, files in os.walk(OUT_ROOT):
        for fn in files:
            p = os.path.join(root, fn)
            entries.append((os.path.relpath(p, OUT_ROOT).replace(os.sep, "/"), p))
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=9) as z:
        for arc, p in sorted(entries):
            info = zipfile.ZipInfo(arc, ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(p, "rb") as fh:
                z.writestr(info, fh.read())
    h = hashlib.sha256(open(zip_path, "rb").read()).hexdigest()
    print("zip:", zip_path, os.path.getsize(zip_path), "sha256", h)


if __name__ == "__main__":
    main()
