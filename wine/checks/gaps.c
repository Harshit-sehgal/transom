/* Verification checks for Wine/Dia gaps:
 * - dcomp DllGetActivationFactory/DllGetClassObject return CLASS_E_CLASSNOTAVAILABLE (no stub crash)
 * - StateRepository Package/User & AsyncCausalityTracer WinRT registrations
 * - ole32 ObjectStublessClient3/4/5 exports
 * - msvcp140 ?_Throw_Cpp_error@std@@YAXH@Z throws C++ exception (0xE06D7363), not stub (0x80000100)
 * - mfplat MFCreateMediaBufferWrapper bounds, overflow, offset, Lock/Unlock, SetCurrentLength
 * - d2d1 ordinal 13 D2D1GetGradientMeshInteriorPointsFromCoonsPatch
 * - VirtualDesktopManager COM class (CLSID {aa509086-5ca9-4c25-8f95-589d3c07b48a})
 */
#define COBJMACROS
#include <windows.h>
#include <initguid.h>
#include <roapi.h>
#include <winstring.h>
#include <mfapi.h>
#include <mfobjects.h>
#include <d2d1.h>
#include <userenv.h>
#include <sddl.h>
#include <stdio.h>
#include <math.h>
#include <string.h>

static int fail;
#define CHECK(cond, msg, ...) do { if (!(cond)) { printf("FAIL: " msg "\n", ##__VA_ARGS__); fail++; } } while (0)

static const GUID IID_IInspectable_x = {0xaf86e2e0,0xb12d,0x4c6a,{0x9c,0x5a,0xd7,0xaa,0x65,0x10,0x1e,0x90}};
static const CLSID CLSID_VDM = {0xaa509086,0x5ca9,0x4c25,{0x8f,0x95,0x58,0x9d,0x3c,0x07,0xb4,0x8a}};
static const IID IID_IVDM = {0xa5cd92ff,0x29be,0x454c,{0x8d,0x04,0xd8,0x28,0x79,0xfb,0x3f,0x1b}};

typedef struct IVDM IVDM;
typedef struct IVDMVtbl {
    HRESULT (STDMETHODCALLTYPE *QueryInterface)(IVDM*, REFIID, void**);
    ULONG   (STDMETHODCALLTYPE *AddRef)(IVDM*);
    ULONG   (STDMETHODCALLTYPE *Release)(IVDM*);
    HRESULT (STDMETHODCALLTYPE *IsWindowOnCurrentVirtualDesktop)(IVDM*, HWND, BOOL*);
    HRESULT (STDMETHODCALLTYPE *GetWindowDesktopId)(IVDM*, HWND, GUID*);
    HRESULT (STDMETHODCALLTYPE *MoveWindowToDesktop)(IVDM*, HWND, REFGUID);
} IVDMVtbl;
struct IVDM { const IVDMVtbl *lpVtbl; };

static DWORD caught_code;
static LONG CALLBACK veh_handler(EXCEPTION_POINTERS *ep)
{
    caught_code = ep->ExceptionRecord->ExceptionCode;
    return EXCEPTION_CONTINUE_SEARCH;
}

static void check_dcomp_exports(void)
{
    HMODULE h = LoadLibraryA("dcomp.dll");
    HRESULT (WINAPI *pGAF)(void*, void**) = h ? (void*)GetProcAddress(h, "DllGetActivationFactory") : NULL;
    HRESULT (WINAPI *pGCO)(REFCLSID, REFIID, void**) = h ? (void*)GetProcAddress(h, "DllGetClassObject") : NULL;
    void *out = (void*)1;
    CHECK(h && pGAF && pGCO, "dcomp exports missing");
    if (pGAF)
    {
        CHECK(pGAF(NULL, &out) == CLASS_E_CLASSNOTAVAILABLE && out == NULL, "dcomp DllGetActivationFactory bad hr/out");
        CHECK(pGAF(NULL, NULL) == E_INVALIDARG, "dcomp DllGetActivationFactory null out");
    }
    if (pGCO)
    {
        out = (void*)1;
        CHECK(pGCO(&CLSID_VDM, &IID_IUnknown, &out) == CLASS_E_CLASSNOTAVAILABLE && out == NULL, "dcomp DllGetClassObject bad hr/out");
        CHECK(pGCO(&CLSID_VDM, &IID_IUnknown, NULL) == E_INVALIDARG, "dcomp DllGetClassObject null out");
    }
}

static void check_winrt(void)
{
    static const WCHAR *names[] = {
        L"Windows.Internal.StateRepository.Package",
        L"Windows.Internal.StateRepository.User",
        L"Windows.Foundation.Diagnostics.AsyncCausalityTracer",
    };
    size_t i;
    RoInitialize(RO_INIT_MULTITHREADED);
    for (i = 0; i < sizeof(names)/sizeof(names[0]); i++)
    {
        HSTRING s = NULL; void *f = NULL; HRESULT hr;
        WindowsCreateString(names[i], wcslen(names[i]), &s);
        hr = RoGetActivationFactory(s, &IID_IInspectable_x, &f);
        CHECK(SUCCEEDED(hr) && f != NULL, "RoGetActivationFactory(%ls) hr=%#lx", names[i], hr);
        if (f) IUnknown_Release((IUnknown*)f);
        WindowsDeleteString(s);
    }
}

static void check_ole32(void)
{
    HMODULE h = LoadLibraryA("ole32.dll");
    CHECK(h && GetProcAddress(h, "ObjectStublessClient3"), "ole32 ObjectStublessClient3 missing");
    CHECK(h && GetProcAddress(h, "ObjectStublessClient4"), "ole32 ObjectStublessClient4 missing");
    CHECK(h && GetProcAddress(h, "ObjectStublessClient5"), "ole32 ObjectStublessClient5 missing");
}

static void check_msvcp140(void)
{
    HMODULE h = LoadLibraryA("msvcp140.dll");
    void (__cdecl *pThrow)(int) = h ? (void*)GetProcAddress(h, "?_Throw_Cpp_error@std@@YAXH@Z") : NULL;
    CHECK(pThrow != NULL, "msvcp140 ?_Throw_Cpp_error@std@@YAXH@Z missing");
    if (pThrow)
    {
        /* Verify it is a real function, not __wine_spec_unimplemented_stub by checking it doesn't crash on load
         * and inspect code in a child process or verify stub wasn't raised. */
        DWORD pid = 0;
        char cmd[MAX_PATH + 32];
        PROCESS_INFORMATION pi = {0};
        STARTUPINFOA si = {sizeof(si)};
        DWORD code = 0;
        GetModuleFileNameA(NULL, cmd, MAX_PATH);
        strcat(cmd, " --test-throw");
        if (CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi))
        {
            WaitForSingleObject(pi.hProcess, 5000);
            GetExitCodeProcess(pi.hProcess, &code);
            CloseHandle(pi.hProcess); CloseHandle(pi.hThread);
            /* Child prints 0xE06D7363 if C++ exception thrown (exit code 42), 0x80000100 if stub (exit code 99) */
            CHECK(code == 42, "msvcp140 _Throw_Cpp_error child exit=%lu (expected 42 for C++ exception)", code);
        }
        else CHECK(0, "CreateProcess for --test-throw failed err=%lu", GetLastError());
        (void)pid;
    }
}

static void check_mfplat(void)
{
    HMODULE h = LoadLibraryA("mfplat.dll");
    HRESULT (WINAPI *pWrap)(IMFMediaBuffer*, DWORD, DWORD, IMFMediaBuffer**) =
        h ? (void*)GetProcAddress(h, "MFCreateMediaBufferWrapper") : NULL;
    IMFMediaBuffer *buf = NULL, *wrap = NULL;
    BYTE *data = NULL, *wdata = NULL;
    DWORD maxl = 0, curl = 0, i;
    HRESULT hr;

    CHECK(pWrap != NULL, "mfplat MFCreateMediaBufferWrapper missing");
    if (!pWrap) return;
    hr = MFCreateMemoryBuffer(64, &buf);
    CHECK(SUCCEEDED(hr) && buf, "MFCreateMemoryBuffer hr=%#lx", hr);
    if (FAILED(hr)) return;

    IMFMediaBuffer_Lock(buf, &data, &maxl, &curl);
    for (i = 0; i < 64; i++) data[i] = (BYTE)i;
    IMFMediaBuffer_Unlock(buf);
    IMFMediaBuffer_SetCurrentLength(buf, 64);

    CHECK(pWrap(NULL, 0, 10, &wrap) == E_INVALIDARG, "wrap null inner");
    CHECK(pWrap(buf, 0, 10, NULL) == E_INVALIDARG, "wrap null out");
    CHECK(pWrap(buf, 50, 20, &wrap) == E_INVALIDARG, "wrap oob");
    CHECK(pWrap(buf, 0xFFFFFFF0u, 32, &wrap) == E_INVALIDARG, "wrap overflow");

    hr = pWrap(buf, 16, 24, &wrap);
    CHECK(SUCCEEDED(hr) && wrap, "wrap valid hr=%#lx", hr);
    if (SUCCEEDED(hr))
    {
        CHECK(SUCCEEDED(IMFMediaBuffer_GetCurrentLength(wrap, &curl)) && curl == 24, "wrap cur=%lu", curl);
        CHECK(SUCCEEDED(IMFMediaBuffer_GetMaxLength(wrap, &maxl)) && maxl == 24, "wrap max=%lu", maxl);
        CHECK(SUCCEEDED(IMFMediaBuffer_Lock(wrap, &wdata, &maxl, &curl)) && wdata[0] == 16 && wdata[23] == 39, "wrap data mismatch");
        IMFMediaBuffer_Unlock(wrap);
        CHECK(SUCCEEDED(IMFMediaBuffer_SetCurrentLength(wrap, 10)), "wrap set cur 10");
        CHECK(IMFMediaBuffer_SetCurrentLength(wrap, 25) == E_INVALIDARG, "wrap set cur 25");
        IMFMediaBuffer_Release(wrap);
    }
    IMFMediaBuffer_Release(buf);
}

static void check_d2d1_ord13(void)
{
    HMODULE h = LoadLibraryA("d2d1.dll");
    void (WINAPI *pCoons)(const D2D1_POINT_2F*, const D2D1_POINT_2F*, const D2D1_POINT_2F*, const D2D1_POINT_2F*,
                          const D2D1_POINT_2F*, const D2D1_POINT_2F*, const D2D1_POINT_2F*, const D2D1_POINT_2F*,
                          const D2D1_POINT_2F*, const D2D1_POINT_2F*, const D2D1_POINT_2F*, const D2D1_POINT_2F*,
                          D2D1_POINT_2F*, D2D1_POINT_2F*, D2D1_POINT_2F*, D2D1_POINT_2F*) =
        h ? (void*)GetProcAddress(h, MAKEINTRESOURCEA(13)) : NULL;
    D2D1_POINT_2F pts[12] = {
        {0,0},{1,0},{2,0},{3,0},{3,1},{3,2},{3,3},{2,3},{1,3},{0,3},{0,2},{0,1}
    };
    D2D1_POINT_2F t11={0}, t12={0}, t21={0}, t22={0};
    CHECK(pCoons != NULL, "d2d1 ordinal 13 missing");
    if (!pCoons) return;
    pCoons(&pts[0],&pts[1],&pts[2],&pts[3],&pts[4],&pts[5],&pts[6],&pts[7],&pts[8],&pts[9],&pts[10],&pts[11],
           &t11,&t12,&t21,&t22);
    CHECK(fabsf(t11.x-1)<1e-4 && fabsf(t11.y-1)<1e-4, "t11=(%f,%f)", t11.x, t11.y);
    CHECK(fabsf(t12.x-2)<1e-4 && fabsf(t12.y-1)<1e-4, "t12=(%f,%f)", t12.x, t12.y);
    CHECK(fabsf(t21.x-1)<1e-4 && fabsf(t21.y-2)<1e-4, "t21=(%f,%f)", t21.x, t21.y);
    CHECK(fabsf(t22.x-2)<1e-4 && fabsf(t22.y-2)<1e-4, "t22=(%f,%f)", t22.x, t22.y);
}

static void check_vdm(void)
{
    IVDM *vdm = NULL;
    HWND hwnd = CreateWindowA("static", "vdm", WS_POPUP, 0, 0, 10, 10, 0, 0, 0, 0);
    BOOL on = FALSE;
    GUID id = {0}, bogus = {0x12345678};
    HRESULT hr = CoCreateInstance(&CLSID_VDM, NULL, CLSCTX_ALL, &IID_IVDM, (void**)&vdm);
    CHECK(SUCCEEDED(hr) && vdm, "CoCreateInstance(VirtualDesktopManager) hr=%#lx", hr);
    if (SUCCEEDED(hr) && vdm)
    {
        CHECK(SUCCEEDED(vdm->lpVtbl->IsWindowOnCurrentVirtualDesktop(vdm, hwnd, &on)) && on, "IsWindowOnCurrentVirtualDesktop");
        CHECK(SUCCEEDED(vdm->lpVtbl->GetWindowDesktopId(vdm, hwnd, &id)) && (id.Data1 || id.Data4[7]), "GetWindowDesktopId");
        CHECK(SUCCEEDED(vdm->lpVtbl->MoveWindowToDesktop(vdm, hwnd, &id)), "MoveWindowToDesktop current");
        CHECK(vdm->lpVtbl->MoveWindowToDesktop(vdm, hwnd, &bogus) == E_INVALIDARG, "MoveWindowToDesktop bogus");
        CHECK(FAILED(vdm->lpVtbl->IsWindowOnCurrentVirtualDesktop(vdm, (HWND)0xdead, &on)), "IsWindowOnCurrentVirtualDesktop bad hwnd");
        vdm->lpVtbl->Release(vdm);
    }
    DestroyWindow(hwnd);
}

static LONG WINAPI unhandled_filter(EXCEPTION_POINTERS *ep)
{
    if (ep->ExceptionRecord->ExceptionCode == 0xE06D7363) ExitProcess(42);
    if (ep->ExceptionRecord->ExceptionCode == 0xC0000417) ExitProcess(43);
    if (ep->ExceptionRecord->ExceptionCode == 0x80000100) ExitProcess(99);
    ExitProcess(88);
}

int main(int argc, char **argv)
{
    if (argc > 1 && !strcmp(argv[1], "--test-watson"))
    {
        HMODULE h = LoadLibraryA("ucrtbase.dll");
        void (__cdecl *pW)(const WCHAR*, const WCHAR*, const WCHAR*, unsigned int, uintptr_t) =
            (void*)GetProcAddress(h, "_invoke_watson");
        SetUnhandledExceptionFilter(unhandled_filter);
        pW(L"expr", L"func", L"file", 1, 0);
        return 77;
    }
    if (argc > 1 && !strcmp(argv[1], "--test-throw"))
    {
        HMODULE h = LoadLibraryA("msvcp140.dll");
        void (__cdecl *pThrow)(int) = (void*)GetProcAddress(h, "?_Throw_Cpp_error@std@@YAXH@Z");
        SetUnhandledExceptionFilter(unhandled_filter);
        AddVectoredExceptionHandler(1, veh_handler);
        pThrow(1);
        return 77;
    }
    CoInitializeEx(NULL, COINIT_MULTITHREADED);
    check_dcomp_exports();
    check_winrt();
    check_ole32();
    check_msvcp140();
    check_mfplat();
    check_d2d1_ord13();
    check_vdm();
    {
        HMODULE kb = LoadLibraryA("api-ms-win-appmodel-runtime-internal-l1-1-4.dll");
        LONG (WINAPI *pGEPS)(PSID, const WCHAR*, UINT32*) = kb ? (void*)GetProcAddress(kb, "GetEffectivePackageStatusForUserSid") : NULL;
        UINT32 status = 0xdeadbeef;
        CHECK(pGEPS != NULL, "GetEffectivePackageStatusForUserSid missing");
        if (pGEPS) CHECK(pGEPS(NULL, NULL, &status) == ERROR_INVALID_PARAMETER, "GetEffectivePackageStatusForUserSid null args");
    }
    {
        HMODULE uc = LoadLibraryA("api-ms-win-crt-runtime-l1-1-0.dll");
        char cmd[MAX_PATH + 32];
        PROCESS_INFORMATION pi = {0};
        STARTUPINFOA si = {sizeof(si)};
        DWORD code = 0;
        CHECK(uc && GetProcAddress(uc, "_invoke_watson"), "_invoke_watson missing");
        GetModuleFileNameA(NULL, cmd, MAX_PATH);
        strcat(cmd, " --test-watson");
        if (CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi))
        {
            WaitForSingleObject(pi.hProcess, 5000);
            GetExitCodeProcess(pi.hProcess, &code);
            CloseHandle(pi.hProcess); CloseHandle(pi.hThread);
            CHECK(code == 43, "_invoke_watson child exit=%lu (expected 43 for 0xC0000417)", code);
        }
    }
    {
        HMODULE we = LoadLibraryA("wevtapi.dll");
        HANDLE (WINAPI *pOpen)(HANDLE, const WCHAR*, const WCHAR*, LCID, DWORD) = we ? (void*)GetProcAddress(we, "EvtOpenPublisherMetadata") : NULL;
        BOOL (WINAPI *pGet)(HANDLE, DWORD, DWORD, DWORD, void*, DWORD*) = we ? (void*)GetProcAddress(we, "EvtGetPublisherMetadataProperty") : NULL;
        DWORD used = 123;
        CHECK(pOpen && pGet, "wevtapi Evt*PublisherMetadata exports missing");
        if (pOpen)
        {
            SetLastError(0);
            CHECK(pOpen(NULL, L"WineTestPub", NULL, 0, 0) == NULL && GetLastError() == 15002, "EvtOpenPublisherMetadata err=%lu", GetLastError());
        }
        if (pGet)
        {
            SetLastError(0);
            CHECK(!pGet(NULL, 0, 0, 0, NULL, &used) && used == 0 && GetLastError() == ERROR_INVALID_HANDLE, "EvtGetPublisherMetadataProperty err=%lu", GetLastError());
        }
    }
    {
        HMODULE nt = GetModuleHandleA("ntdll.dll");
        ULONG (WINAPI *pPrompt)(const char*, char*, ULONG) = nt ? (void*)GetProcAddress(nt, "DbgPrompt") : NULL;
        char buf[8] = "abc";
        CHECK(pPrompt != NULL, "ntdll DbgPrompt missing");
        if (pPrompt) CHECK(pPrompt("test?", buf, sizeof(buf)) == 0 && buf[0] == 0, "DbgPrompt bad return/buf");
    }
    printf("%s (%d failures)\n", fail ? "CHECK FAIL" : "CHECK OK", fail);
    return fail;
}
