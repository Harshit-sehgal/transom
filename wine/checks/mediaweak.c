/* SystemMediaTransportControls must hand out weak references: C++/WinRT apps (Spotify) take one without a check. */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <roapi.h>
#include <eventtoken.h>
#include <winstring.h>
#include <stdio.h>

DEFINE_GUID(IID_Interop, 0xddb0472d,0xc911,0x4a1f,0x86,0xd9,0xdc,0x3d,0x71,0xa9,0x5f,0x5a);
DEFINE_GUID(IID_Controls, 0x99fa3ff4,0x1742,0x42a6,0x90,0x2e,0x08,0x7d,0x41,0xf9,0x65,0xec);
DEFINE_GUID(IID_WeakSource, 0x38,0,0,0xc0,0,0,0,0,0,0,0x46);
DEFINE_GUID(IID_Controls2, 0xea98d2f6,0x7f3c,0x4af2,0xa5,0x86,0x72,0x88,0x98,0x08,0xef,0xb1);
DEFINE_GUID(IID_Timeline, 0x5125316a,0xc3a2,0x475b,0x85,0x07,0x93,0x53,0x4d,0xc8,0x8f,0x15);
typedef HRESULT (WINAPI *putbool)(void *, boolean);
typedef HRESULT (WINAPI *putint)(void *, int);
typedef HRESULT (WINAPI *putdouble)(void *, double);
typedef HRESULT (WINAPI *put64)(void *, INT64);
typedef HRESULT (WINAPI *getptr)(void *, void *);
typedef HRESULT (WINAPI *addevent)(void *, void *, EventRegistrationToken *);
typedef HRESULT (WINAPI *getforwindow)(void *, HWND, REFIID, void **);
typedef HRESULT (WINAPI *getweak)(void *, void **);
typedef HRESULT (WINAPI *resolve)(void *, REFIID, void **);
#define M(o, n, t) ((t)(*(void ***)(o))[n])
#define MUST(x) do { HRESULT h = (x); if (FAILED(h)) { printf("FAIL %s %#lx\n", #x, h); return 1; } } while (0)

int main(void)
{
    static const WCHAR name[] = L"Windows.Media.SystemMediaTransportControls";
    HSTRING str; IUnknown *interop, *controls, *source; void *weak = NULL, *again = NULL;
    HWND w = CreateWindowW(L"static", L"", WS_OVERLAPPEDWINDOW, 0, 0, 100, 100, 0, 0, 0, 0);

    MUST(RoInitialize(RO_INIT_MULTITHREADED));
    MUST(WindowsCreateString(name, ARRAYSIZE(name) - 1, &str));
    MUST(RoGetActivationFactory(str, &IID_Interop, (void **)&interop));
    MUST(M(interop, 6, getforwindow)(interop, w, &IID_Controls, (void **)&controls));
    MUST(IUnknown_QueryInterface(controls, &IID_WeakSource, (void **)&source));
    MUST(M(source, 3, getweak)(source, &weak));
    IUnknown_Release(source);
    MUST(M(weak, 3, resolve)(weak, &IID_Controls, &again));
    if (again != controls) { printf("FAIL resolved %p, want %p\n", again, controls); return 1; }
    IUnknown_Release((IUnknown *)again); IUnknown_Release((IUnknown *)weak); 
    {
        static const WCHAR tl[] = L"Windows.Media.SystemMediaTransportControlsTimelineProperties";
        IUnknown *c2; IInspectable *insp; IUnknown *time; EventRegistrationToken token; boolean on = 0; double rate = 0; INT64 t = 0; int i, mode = 0;

        MUST(M(interop, 6, getforwindow)(interop, w, &IID_Controls2, (void **)&c2));
        MUST(M(c2, 7, putint)(c2, 2)); MUST(M(c2, 6, getptr)(c2, &mode));
        MUST(M(c2, 9, putbool)(c2, 1)); MUST(M(c2, 8, getptr)(c2, &on));
        MUST(M(c2, 10, getptr)(c2, &rate));
        if (mode != 2 || !on || rate != 1.0) { printf("FAIL repeat %d, shuffle %d, rate %g\n", mode, on, rate); return 1; }
        MUST(M(c2, 11, putdouble)(c2, 0.5)); MUST(M(c2, 10, getptr)(c2, &rate));
        if (rate != 0.5) { printf("FAIL rate %g\n", rate); return 1; }
        MUST(WindowsCreateString(tl, ARRAYSIZE(tl) - 1, &str));
        MUST(RoActivateInstance(str, &insp));
        MUST(IUnknown_QueryInterface((IUnknown *)insp, &IID_Timeline, (void **)&time));
        for (i = 0; i < 5; i++) MUST(M(time, 7 + 2 * i, put64)(time, 1000 + i));
        for (i = 0; i < 5; i++)
        {
            MUST(M(time, 6 + 2 * i, getptr)(time, &t));
            if (t != 1000 + i) { printf("FAIL time %d is %d\n", i, (int)t); return 1; }
        }
        MUST(M(c2, 12, getptr)(c2, time));
        for (i = 13; i < 21; i += 2) { MUST(M(c2, i, addevent)(c2, controls, &token)); MUST(M(c2, i + 1, put64)(c2, token.value)); }
        /* every Is...Enabled switch of the first interface */
        for (i = 10; i < 32; i += 2) { on = 0; MUST(M(controls, i + 1, putbool)(controls, 1)); MUST(M(controls, i, getptr)(controls, &on)); if (!on) { printf("FAIL switch %d\n", i); return 1; } }
        for (i = 32; i < 36; i += 2) { MUST(M(controls, i, addevent)(controls, c2, &token)); MUST(M(controls, i + 1, put64)(controls, token.value)); }
        IUnknown_Release(c2);
    }
    IUnknown_Release(controls);
    puts("PASS"); return 0;
}
