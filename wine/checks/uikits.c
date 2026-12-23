/* What newer user interface libraries need: FrameworkInputPane, a composition target made while the thread of the window waits, and
 * a virtual surface (Avalonia); RevokeDragDrop() for a window of another process (Tauri). Every line has to say ok.
 * x86_64-w64-mingw32-gcc -O2 uikits.c -o uikits.exe -ld3d11 -ldcomp -lole32 -luuid -ldxguid */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <d3d11.h>
HRESULT WINAPI DCompositionCreateDevice2(IUnknown *dev, REFIID iid, void **out);
#include <stdio.h>
#include <string.h>

DEFINE_GUID(clsid_pane, 0xd5120aa3,0x46ba,0x44c5,0x82,0x2d,0xca,0x80,0x92,0xc1,0xfc,0x72);
DEFINE_GUID(iid_pane, 0x5752238b,0x24f0,0x495a,0x82,0xf1,0x2f,0xd5,0x93,0x05,0x67,0x96);
DEFINE_GUID(iid_desktop, 0x5f4633fe,0x1e08,0x4cb8,0x8c,0x75,0xce,0x24,0x33,0x3f,0x56,0x02);
DEFINE_GUID(iid_tex, 0x6f15aaf2,0xd208,0x4e89,0x9a,0xb4,0x48,0x95,0x35,0xd3,0x4f,0x9c);

typedef HRESULT (WINAPI *slot)();
#define CALL(obj, n, ...) ((slot)(*(void ***)(obj))[n])(obj, __VA_ARGS__)

static HWND hwnd;
static int bad;
static void ok(const char *what, BOOL good, HRESULT hr) { printf("%s: %s (%#lx)\n", what, good ? "ok" : "FAILED", hr); fflush(stdout); bad |= !good; }

static DWORD WINAPI render(void *arg)
{
    void *device = NULL, *target = NULL, *surface = NULL, *texture = NULL;
    ID3D11Device *d3d;
    IDXGIDevice *dxgi;
    RECT part = {10, 10, 60, 60};
    POINT at;
    HRESULT hr;

    CoInitializeEx(NULL, COINIT_MULTITHREADED);
    D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, D3D11_CREATE_DEVICE_BGRA_SUPPORT, NULL, 0, D3D11_SDK_VERSION, &d3d, NULL, NULL);
    ID3D11Device_QueryInterface(d3d, &IID_IDXGIDevice, (void **)&dxgi);
    hr = DCompositionCreateDevice2((IUnknown *)dxgi, &iid_desktop, &device);
    ok("composition device", hr == S_OK, hr);
    if (hr) return 0;
    hr = CALL(device, 24, hwnd, TRUE, &target);         /* IDCompositionDesktopDevice::CreateTargetForHwnd */
    ok("target", hr == S_OK, hr);
    hr = CALL(device, 9, 200, 100, DXGI_FORMAT_B8G8R8A8_UNORM, 1 /* premultiplied */, &surface);     /* CreateVirtualSurface */
    ok("virtual surface", hr == S_OK, hr);
    if (hr) return 0;
    hr = CALL(surface, 8, 300, 200);                    /* Resize */
    ok("resize", hr == S_OK, hr);
    hr = CALL(surface, 3, &part, &iid_tex, &texture, &at);      /* BeginDraw of a part, before anything was drawn */
    ok("draw", hr == S_OK && texture, hr);
    if (!hr) hr = ((slot)(*(void ***)surface)[4])(surface);
    ok("end draw", hr == S_OK, hr);
    hr = CALL(surface, 9, &part, 1);                    /* Trim */
    ok("trim", hr == S_OK, hr);
    return 0;
}

int main(int argc, char **argv)
{
    char line[MAX_PATH + 40], self[MAX_PATH];
    PROCESS_INFORMATION pi;
    STARTUPINFOA si = {sizeof(si)};
    IUnknown *pane = NULL;
    HANDLE thread;
    DWORD code = 99;
    HRESULT hr;

    OleInitialize(NULL);
    if (argc > 1)       /* the other process */
        return RevokeDragDrop((HWND)(ULONG_PTR)strtoull(argv[1], NULL, 16)) == DRAGDROP_E_INVALIDHWND ? 0 : 1;

    hr = CoCreateInstance(&clsid_pane, NULL, CLSCTX_INPROC_SERVER, &iid_pane, (void **)&pane);
    ok("input pane", hr == S_OK && pane, hr);

    hwnd = CreateWindowExA(WS_EX_NOREDIRECTIONBITMAP, "static", "uikits", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 50, 50, 300, 200, NULL, NULL, NULL, NULL);
    thread = CreateThread(NULL, 0, render, NULL, 0, NULL);
    ok("the thread of the window may wait", WaitForSingleObject(thread, 10000) == WAIT_OBJECT_0, 0);

    SetPropA(hwnd, "OleDropTargetInterface", (HANDLE)0x1234560);       /* a pointer of this process, as RegisterDragDrop() leaves it */
    SetPropA(hwnd, "WineMarshalledDropTarget", (HANDLE)0x40);
    GetModuleFileNameA(NULL, self, sizeof(self));
    sprintf(line, "\"%s\" %llx", self, (ULONGLONG)(ULONG_PTR)hwnd);
    if (CreateProcessA(self, line, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi))
    {
        WaitForSingleObject(pi.hProcess, 10000);
        GetExitCodeProcess(pi.hProcess, &code);
    }
    ok("RevokeDragDrop of another process", code == 0, code);
    return bad;
}
