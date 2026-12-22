/* SystemMediaTransportControls: what plays is written to %WINAPP_MEDIA%, and WineMediaButton (rundll32) reaches ButtonPressed. */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <roapi.h>
#include <eventtoken.h>
#include <winstring.h>
#include <stdio.h>
#include <string.h>

DEFINE_GUID(IID_Interop, 0xddb0472d,0xc911,0x4a1f,0x86,0xd9,0xdc,0x3d,0x71,0xa9,0x5f,0x5a);
DEFINE_GUID(IID_Controls, 0x99fa3ff4,0x1742,0x42a6,0x90,0x2e,0x08,0x7d,0x41,0xf9,0x65,0xec);
#define M(o, n) ((HRESULT (WINAPI *)())(*(void ***)(o))[n])
#define MUST(x) do { HRESULT h = (x); if (FAILED(h)) { printf("FAIL %s %#lx\n", #x, h); return 1; } } while (0)
#define OK(c, ...) do { if (!(c)) { printf("FAIL " __VA_ARGS__); puts(""); return 1; } } while (0)

static HANDLE event; static int button = -1; static LONG refs = 1;
DEFINE_GUID(IID_Agile, 0x94ea2b94,0xe9cc,0x49e0,0xc0,0xff,0xee,0x64,0xca,0x8f,0x5b,0x90);
static BOOL agile = TRUE; static DWORD tid;
static HRESULT WINAPI qi(void *i, REFIID iid, void **out) { if (!agile && IsEqualGUID(iid, &IID_Agile)) { *out = NULL; return E_NOINTERFACE; } *out = i; InterlockedIncrement(&refs); return S_OK; }
static ULONG WINAPI addref(void *i) { return InterlockedIncrement(&refs); }
static ULONG WINAPI release(void *i) { return InterlockedDecrement(&refs); }
static HRESULT WINAPI invoke(void *i, void *sender, void *args) { tid = GetCurrentThreadId(); M(args, 6)(args, &button); SetEvent(event); return S_OK; }
static void *vtbl[] = { qi, addref, release, invoke }; static void *handler = vtbl;

static HSTRING str(const WCHAR *s) { HSTRING h; WindowsCreateString(s, lstrlenW(s), &h); return h; }
static const char *state(void)
{
    static char buf[512]; DWORD n = 0; char path[MAX_PATH];
    HANDLE f; GetEnvironmentVariableA("WINAPP_MEDIA", path, MAX_PATH);
    f = CreateFileA(path, GENERIC_READ, 7, NULL, OPEN_EXISTING, 0, 0);
    ReadFile(f, buf, sizeof(buf) - 1, &n, NULL); CloseHandle(f); buf[n] = 0; return buf;
}
static int press(int b)
{
    STARTUPINFOA si = {sizeof(si)}; PROCESS_INFORMATION pi; char cmd[100];
    button = -1; sprintf(cmd, "rundll32 windows.media.mediacontrol.dll,WineMediaButton %d", b);
    if (!CreateProcessA(NULL, cmd, NULL, NULL, 0, 0, NULL, NULL, &si, &pi)) return -2;
    for (;;)
    {
        DWORD r = MsgWaitForMultipleObjects(1, &event, FALSE, 5000, QS_ALLINPUT); MSG msg;
        if (r != WAIT_OBJECT_0 + 1) return button;
        while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) DispatchMessageW(&msg);
    }
}

/* A handler that is not agile is called on the single-threaded apartment that added it (Chromium needs that). */
static DWORD WINAPI sta(void *interop)
{
    void *c; EventRegistrationToken token; HWND w = CreateWindowW(L"static", L"", WS_OVERLAPPEDWINDOW, 0, 0, 100, 100, 0, 0, 0, 0);
    agile = FALSE;
    MUST(RoInitialize(RO_INIT_SINGLETHREADED));
    MUST(M(interop, 6)(interop, w, &IID_Controls, &c));
    MUST(M(c, 32)(c, &handler, &token)); MUST(M(c, 11)(c, 1));
    OK(press(7) == 7, "Previous arrived as %d", button);
    OK(tid == GetCurrentThreadId(), "called on thread %lx, want %lx", tid, GetCurrentThreadId());
    MUST(M(c, 33)(c, token)); return 0;
}

int main(void)
{
    void *interop, *c, *u, *m; EventRegistrationToken token; char path[MAX_PATH];
    HWND w = CreateWindowW(L"static", L"", WS_OVERLAPPEDWINDOW, 0, 0, 100, 100, 0, 0, 0, 0);

    GetTempPathA(sizeof(path), path); strcat(path, "media.txt"); DeleteFileA(path);
    SetEnvironmentVariableA("WINAPP_MEDIA", path);
    event = CreateEventW(NULL, FALSE, FALSE, NULL);
    MUST(RoInitialize(RO_INIT_MULTITHREADED));
    MUST(RoGetActivationFactory(str(L"Windows.Media.SystemMediaTransportControls"), &IID_Interop, &interop));
    MUST(M(interop, 6)(interop, w, &IID_Controls, &c));
    MUST(M(c, 32)(c, &handler, &token));
    MUST(M(c, 11)(c, 1));                               /* IsEnabled */
    MUST(M(c, 8)(c, &u)); MUST(M(u, 12)(u, &m));        /* DisplayUpdater, MusicProperties */
    MUST(M(m, 7)(m, str(L"Line\nbreak \x00e9"))); MUST(M(m, 11)(m, str(L"Someone")));
    MUST(M(u, 17)(u));                                  /* Update */
    MUST(M(c, 7)(c, 3));                                /* PlaybackStatus Playing */
    OK(!strcmp(state(), "3\nLine break \xc3\xa9\nSomeone\n\n"), "state is [%s]", state());
    OK(press(1) == 1, "Pause arrived as %d", button);
    OK(press(6) == 6, "Next arrived as %d", button);
    MUST(M(c, 33)(c, token));
    OK(press(1) == -1, "button %d after removing the handler", button);
    OK(refs == 1, "handler refs %ld", refs);
    MUST(M(c, 7)(c, 0)); OK(state()[0] == '0', "state after Closed is [%s]", state());
    { HANDLE t = CreateThread(NULL, 0, sta, interop, 0, NULL); DWORD bad; WaitForSingleObject(t, 20000); GetExitCodeThread(t, &bad); if (bad) return 1; }
    puts("PASS"); return 0;
}
