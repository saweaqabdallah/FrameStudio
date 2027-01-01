#!/usr/bin/env python3
"""Manual cross-assembly: real Win7 x64 exe folder built from Linux.

Embeddable Python 3.8.10 (python.org) + win_amd64 cp38 PyQt5 wheels,
trimmed to QtCore/Gui/Widgets, plus a tiny native C launcher exe that
loads python38.dll and runs main.py via Py_Main. No Wine, no Windows.
"""
import os, shutil, subprocess, sys, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
DL = os.path.join(HERE, "downloads")
APP_SRC = os.path.join(HERE, "..") if os.path.isfile(os.path.join(HERE, "..", "main.py")) else os.path.join(HERE, "..", "frame-studio-native")
OUT = os.path.join(HERE, "FrameStudioNative")
LLD = "/usr/lib/llvm-23/bin/lld-link"
RC = "/usr/lib/llvm-23/bin/llvm-rc"
ICON_DIR = os.path.join(APP_SRC, "icons") if os.path.isdir(os.path.join(APP_SRC, "icons")) else os.path.join(HERE, "..", "packaging-win7", "icons")

QT_DLLS = ["Qt5Core.dll", "Qt5Gui.dll", "Qt5Widgets.dll",
           "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
           "vcruntime140.dll", "vcruntime140_1.dll",
           "libEGL.dll", "libGLESv2.dll", "d3dcompiler_47.dll"]
QT_PLUGINS = ["platforms/qwindows.dll", "styles/qwindowsvistastyle.dll",
              "imageformats/qjpeg.dll", "imageformats/qpng.dll",
              "imageformats/qico.dll", "imageformats/qgif.dll",
              "imageformats/qsvg.dll", "iconengines/qsvgicon.dll"]
PYQT_PYD = ["QtCore.pyd", "QtGui.pyd", "QtWidgets.pyd", "Qt.pyd", "sip.pyd"]


def extract(zpath, dest, want):
    """want(relpath)->bool; extract matching entries."""
    n = 0
    with zipfile.ZipFile(zpath) as z:
        for info in z.infolist():
            if info.is_dir() or not want(info.filename):
                continue
            target = os.path.join(dest, info.filename)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            n += 1
    return n


def build_launcher():
    build = os.path.join(HERE, "build")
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
    res = os.path.join(build, "FrameStudio.res")
    subprocess.run([RC, "/fo", res,
                    os.path.join(ICON_DIR, "FrameStudio.rc")], check=True)
    exe = os.path.join(OUT, "FrameStudioNative.exe")
    subprocess.run([LLD, "-subsystem:windows,6.0", "-entry:mainCRTStartup",
                    obj, res] + libs + ["-out:" + exe], check=True)
    return exe


def main():
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    site = os.path.join(OUT, "Lib", "site-packages")
    os.makedirs(site)

    # 1. Embeddable Python 3.8.10 (skip python.exe/pythonw.exe: our exe
    #    is the process; keep LICENSE + catalog).
    n = extract(os.path.join(DL, "python-3.8.10-embed-amd64.zip"), OUT,
                lambda p: p not in ("python.exe", "pythonw.exe",
                                    "python38._pth"))
    print("python embed files:", n)
    with open(os.path.join(OUT, "python38._pth"), "w") as f:
        f.write("python38.zip\n.\nLib\\site-packages\n")

    # 2. PyQt5 wheels, trimmed.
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
    # QtSvg DLL needed by qsvg plugins; keep if present in wheel extract
    # (added below from wheel if missing).
    svg = os.path.join(site, "PyQt5", "Qt5", "bin", "Qt5Svg.dll")
    if not os.path.isfile(svg):
        extract(os.path.join(DL, "PyQt5_Qt5-5.15.2-py3-none-win_amd64.whl"),
                site, lambda p: p == qtbin + "Qt5Svg.dll")

    # 2b. UCRT forwarders + ucrtbase (Win7 without KB2999226): root copies
    #     are found via application-directory search for every DLL.
    import tarfile
    with tarfile.open(os.path.join(DL, "vs2015_runtime.tar.bz2")) as t:
        members = [m for m in t.getmembers()
                   if "/" not in m.name and
                   (m.name.startswith("api-ms-win-") or
                    m.name == "ucrtbase.dll")]
        for m in members:
            src = t.extractfile(m)
            with open(os.path.join(OUT, m.name), "wb") as dst:
                shutil.copyfileobj(src, dst)
    print("UCRT files:", len(members))

    # 3. App code + tools/models placeholders + docs.
    shutil.copy(os.path.join(APP_SRC, "main.py"), OUT)
    shutil.copytree(os.path.join(APP_SRC, "native_studio"),
                    os.path.join(OUT, "native_studio"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    for d in ("tools", "models", "sample"):
        src = os.path.join(APP_SRC, d)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(OUT, d))
        else:
            os.makedirs(os.path.join(OUT, d), exist_ok=True)
    shutil.copy(os.path.join(HERE, "README-EXE.txt"), OUT)
    for doc in ("README.md", "UI-UX-SIMPLE.md", "LICENSE", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md"):
        p = os.path.join(APP_SRC, doc)
        if os.path.isfile(p):
            shutil.copy(p, OUT)

    # 4. Native launcher exe with icon.
    exe = build_launcher()
    print("exe:", exe, os.path.getsize(exe), "bytes")

    total = sum(os.path.getsize(os.path.join(r, f))
                for r, _, fs in os.walk(OUT) for f in fs)
    print("folder total MB: %.1f" % (total / 1048576.0))


if __name__ == "__main__":
    main()
