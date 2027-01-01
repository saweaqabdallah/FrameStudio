/* FrameStudio.exe - tiny native launcher (portable App/Data layout) embedding Python 3.8.10.
   Loads python38.dll beside the exe and runs main.py via Py_Main.
   No CRT of its own, but imports ucrtbase so the UCRT initializes its
   stdio fd table at process start exactly like pythonw.exe does
   (without it, GUI-subsystem std handles are invalid and Python dies
   in init_sys_streams with WinError 6 - proven under Wine).
   Imports: kernel32 + user32 + shell32 + ucrtbase, subsystem 6.0. */
typedef unsigned short WCHAR;
typedef unsigned long DWORD;
typedef void *HANDLE;
typedef void *HMODULE;
typedef int BOOL;
#define NULL ((void *)0)
#define MAX_PATH_W 1024

__declspec(dllimport) DWORD __stdcall GetModuleFileNameW(HMODULE, WCHAR *, DWORD);
__declspec(dllimport) WCHAR *__stdcall GetCommandLineW(void);
__declspec(dllimport) HMODULE __stdcall LoadLibraryW(const WCHAR *);
__declspec(dllimport) void *__stdcall GetProcAddress(HMODULE, const char *);
__declspec(dllimport) DWORD __stdcall GetLastError(void);
__declspec(dllimport) BOOL __stdcall SetEnvironmentVariableW(const WCHAR *, const WCHAR *);
__declspec(dllimport) DWORD __stdcall GetEnvironmentVariableW(const WCHAR *, WCHAR *, DWORD);
__declspec(dllimport) BOOL __stdcall SetCurrentDirectoryW(const WCHAR *);
__declspec(dllimport) HANDLE __stdcall GetProcessHeap(void);
__declspec(dllimport) void *__stdcall HeapAlloc(HANDLE, DWORD, unsigned long long);
__declspec(dllimport) void __stdcall ExitProcess(unsigned);
__declspec(dllimport) int __stdcall MessageBoxW(HANDLE, const WCHAR *, const WCHAR *, unsigned);
__declspec(dllimport) WCHAR **__stdcall CommandLineToArgvW(const WCHAR *, int *);
__declspec(dllimport) long long __cdecl _get_osfhandle(int);

typedef int (__cdecl *PyMainFn)(int, WCHAR **);

static unsigned wlen(const WCHAR *s) { unsigned n = 0; while (s[n]) n++; return n; }
static void wcopy(WCHAR *d, const WCHAR *s) { while (*s) *d++ = *s++; *d = 0; }
static void wcat(WCHAR *d, const WCHAR *s) { wcopy(d + wlen(d), s); }

static void fail(const WCHAR *what, DWORD err) {
    WCHAR msg[512];
    wcopy(msg, L"Frame Studio could not start.\n");
    wcat(msg, what);
    wcat(msg, L"\nWindows error: ");
    WCHAR num[16]; int i = 0;
    if (err == 0) num[i++] = L'0';
    WCHAR rev[16]; int r = 0;
    while (err) { rev[r++] = (WCHAR)(L'0' + (err % 10)); err /= 10; }
    while (r) num[i++] = rev[--r];
    num[i] = 0;
    wcat(msg, num);
    wcat(msg, L"\nKeep all files in this folder together and try again.");
    MessageBoxW(NULL, msg, L"Frame Studio", 0x10 /*MB_ICONERROR*/);
    ExitProcess(1);
}

int __stdcall mainCRTStartup(void) {
    static WCHAR exe[MAX_PATH_W], dir[MAX_PATH_W], path[MAX_PATH_W];
    /* Force UCRT stdio init (see header comment). */
    (void)_get_osfhandle(0);
    (void)_get_osfhandle(1);
    (void)_get_osfhandle(2);

    DWORD n = GetModuleFileNameW(NULL, exe, MAX_PATH_W);
    if (!n) fail(L"Cannot find the program folder.", GetLastError());
    wcopy(dir, exe);
    unsigned i = wlen(dir);
    while (i && dir[i - 1] != L'\\' && dir[i - 1] != L'/') i--;
    dir[i ? i - 1 : 0] = 0;

    SetCurrentDirectoryW(dir);

    /* Qt plugin + DLL discovery for the bundled PyQt5. */
    wcopy(path, dir); wcat(path, L"\\App\\runtime\\Lib\\site-packages\\PyQt5\\Qt5\\plugins");
    SetEnvironmentVariableW(L"QT_PLUGIN_PATH", path);
    wcat(path, L"\\platforms");
    SetEnvironmentVariableW(L"QT_QPA_PLATFORM_PLUGIN_PATH", path);
    static WCHAR oldpath[8192], newpath[9216];
    wcopy(newpath, dir); wcat(newpath, L"\\App\\runtime\\Lib\\site-packages\\PyQt5\\Qt5\\bin;");
    wcat(newpath, dir); wcat(newpath, L"\\App\\runtime;");
    wcat(newpath, dir); wcat(newpath, L"\\App\\tools;");
    wcat(newpath, dir); wcat(newpath, L";");
    if (GetEnvironmentVariableW(L"PATH", oldpath, 8192)) wcat(newpath, oldpath);
    SetEnvironmentVariableW(L"PATH", newpath);

    SetEnvironmentVariableW(L"FRAME_STUDIO_ROOT", dir);
    SetEnvironmentVariableW(L"PYTHONDONTWRITEBYTECODE", L"1");
    wcopy(path, dir); wcat(path, L"\\App\\runtime\\python38.dll");
    HMODULE py = LoadLibraryW(path);
    if (!py) fail(L"python38.dll is missing or blocked.", GetLastError());
    PyMainFn pymain = (PyMainFn)GetProcAddress(py, "Py_Main");
    if (!pymain) fail(L"Py_Main not found in python38.dll.", GetLastError());

    int argc = 0;
    WCHAR **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    static WCHAR mainpy[MAX_PATH_W];
    wcopy(mainpy, dir); wcat(mainpy, L"\\App\\main.py");

    int nargc = argc + 1;
    WCHAR **nargv = (WCHAR **)HeapAlloc(GetProcessHeap(), 0,
                                         sizeof(WCHAR *) * (nargc + 1));
    if (!nargv) fail(L"Out of memory.", GetLastError());
    nargv[0] = exe;
    nargv[1] = mainpy;
    for (int k = 1; k < argc; k++) nargv[k + 1] = argv[k];
    nargv[nargc] = NULL;

    int rc = pymain(nargc, nargv);
    ExitProcess((unsigned)rc);
    return rc;
}
