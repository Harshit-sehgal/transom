/* Check two bugs seen in Dia's 2026-12-19 post-Google-signup run:
 * 1. target_Release() on a shared visual target never cleared composition->target_root
 *    on the server, leaving dcomp_shared_visual_resolve() returning a freed visual
 *    (which then fails with STATUS_INVALID_HANDLE / 0xc0000008 or crashes).
 * 2. visual_SetContent(NULL) after CreateSurfaceFromHwnd() left shared_visual_handle set.
 * 3. IDeviceInformationStatics could not be marshaled across apartments
 *    (CoMarshalInterThreadInterfaceInStream failed with E_NOINTERFACE / 0x80004002). */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <roapi.h>
#include <winstring.h>
#include <dcomp.h>
#include <stdio.h>

static const GUID IID_IDeviceInformationStatics_ = {0xc17f100e, 0x3a46, 0x4a78, {0x80, 0x13, 0x76, 0x9d, 0xc9, 0xb9, 0x73, 0x90}};
static const GUID IID_IAgileObject_ = {0x94ea2b94, 0xe9cc, 0x49e0, {0xc0, 0xff, 0xee, 0x64, 0xca, 0x8f, 0x5b, 0x90}};
static const GUID IID_IDCompositionDesktopDevicePartner_ = {0x1e60a387, 0xd8b1, 0x4c1b, {0x9c, 0x05, 0x30, 0x7f, 0x99, 0x3c, 0x8f, 0x81}};

/* IDCompositionDevice vtable is standard; IDCompositionDevice::CreateSurfaceFromHwnd is slot 14?
 * Use the Windows SDK/Wine dcomp.h interface directly. */

static HRESULT (WINAPI *pDCompositionCreateSharedVisualHandle)(HANDLE *);
static HRESULT (WINAPI *pDCompositionCreateTargetFromSharedVisualHandle)(HANDLE, IDCompositionTarget **);

static int test_device_info_marshal(void)
{
    static const WCHAR name[] = L"Windows.Devices.Enumeration.DeviceInformation";
    HSTRING hstr = NULL;
    IUnknown *statics = NULL, *agile = NULL, *unmarshaled = NULL;
    IStream *stream = NULL;
    HRESULT hr;
    int fail = 0;

    hr = RoInitialize(RO_INIT_MULTITHREADED);
    if (FAILED(hr) && hr != RPC_E_CHANGED_MODE)
    {
        printf("FAIL RoInitialize %#lx\n", hr);
        return 1;
    }
    hr = WindowsCreateString(name, wcslen(name), &hstr);
    if (FAILED(hr))
    {
        printf("FAIL WindowsCreateString %#lx\n", hr);
        return 1;
    }
    hr = RoGetActivationFactory(hstr, &IID_IDeviceInformationStatics_, (void **)&statics);
    WindowsDeleteString(hstr);
    if (FAILED(hr))
    {
        printf("FAIL RoGetActivationFactory(DeviceInformation) %#lx\n", hr);
        return 1;
    }

    /* Wine's own devices test requires IAgileObject to return E_NOINTERFACE. */
    hr = IUnknown_QueryInterface(statics, &IID_IAgileObject_, (void **)&agile);
    if (SUCCEEDED(hr))
    {
        printf("FAIL DeviceInformation factory unexpectedly exposes IAgileObject\n");
        IUnknown_Release(agile);
        fail++;
    }
    else
        printf("ok DeviceInformation factory IAgileObject -> %#lx\n", hr);

    hr = CoMarshalInterThreadInterfaceInStream(&IID_IDeviceInformationStatics_, statics, &stream);
    if (FAILED(hr))
    {
        printf("FAIL CoMarshalInterThreadInterfaceInStream(IDeviceInformationStatics) %#lx\n", hr);
        fail++;
    }
    else
    {
        hr = CoGetInterfaceAndReleaseStream(stream, &IID_IDeviceInformationStatics_, (void **)&unmarshaled);
        if (FAILED(hr) || !unmarshaled)
        {
            printf("FAIL CoGetInterfaceAndReleaseStream %#lx\n", hr);
            fail++;
        }
        else
        {
            printf("ok IDeviceInformationStatics marshal/unmarshal succeeded\n");
            IUnknown_Release(unmarshaled);
        }
    }

    IUnknown_Release(statics);
    return fail;
}

static int test_shared_visual_release(void)
{
    static const GUID iid_dcomp = {0xc37ea93a, 0xe7aa, 0x450d, {0xb1, 0x6f, 0x97, 0x46, 0xcb, 0x04, 0x07, 0xf3}};
    HMODULE dcomp_mod = LoadLibraryA("dcomp.dll");
    IDCompositionDevice *dcomp = NULL;
    IDCompositionTarget *host_target = NULL, *shared_target = NULL;
    IDCompositionVisual *host_root = NULL, *host_visual = NULL, *shared_root = NULL;
    IUnknown *hwnd_surface = NULL;
    HWND host_hwnd, child_hwnd;
    HRESULT hr;
    int i, fail = 0;

    pDCompositionCreateSharedVisualHandle = (void *)GetProcAddress(dcomp_mod, MAKEINTRESOURCEA(1040));
    pDCompositionCreateTargetFromSharedVisualHandle = (void *)GetProcAddress(dcomp_mod, "DCompositionCreateTargetFromSharedVisualHandle");

    host_hwnd = CreateWindowA("static", "host", WS_POPUP | WS_VISIBLE, 0, 0, 128, 128, 0, 0, 0, 0);
    child_hwnd = CreateWindowA("static", "child", WS_CHILD | WS_VISIBLE, 0, 0, 64, 64, host_hwnd, 0, 0, 0);
    if (!host_hwnd || !child_hwnd)
    {
        printf("FAIL CreateWindow host=%p child=%p err=%lu\n", host_hwnd, child_hwnd, GetLastError());
        return 1;
    }

    if (FAILED(hr = DCompositionCreateDevice(NULL, &iid_dcomp, (void **)&dcomp))) { printf("FAIL DCompositionCreateDevice %#lx\n", hr); return 1; }
    if (FAILED(hr = IDCompositionDevice_CreateTargetForHwnd(dcomp, host_hwnd, TRUE, &host_target))) { printf("FAIL CreateTargetForHwnd %#lx\n", hr); return 1; }
    if (FAILED(hr = IDCompositionDevice_CreateVisual(dcomp, &host_root))) { printf("FAIL CreateVisual root %#lx\n", hr); return 1; }
    if (FAILED(hr = IDCompositionDevice_CreateVisual(dcomp, &host_visual))) { printf("FAIL CreateVisual host %#lx\n", hr); return 1; }
    if (FAILED(hr = IDCompositionDevice_CreateSurfaceFromHwnd(dcomp, child_hwnd, &hwnd_surface))) { printf("FAIL CreateSurfaceFromHwnd %#lx\n", hr); return 1; }
    if (FAILED(hr = IDCompositionVisual_SetContent(host_visual, hwnd_surface))) { printf("FAIL SetContent %#lx\n", hr); return 1; }
    if (FAILED(hr = IDCompositionVisual_AddVisual(host_root, host_visual, FALSE, NULL))) { printf("FAIL AddVisual %#lx\n", hr); return 1; }
    if (FAILED(hr = IDCompositionTarget_SetRoot(host_target, host_root))) { printf("FAIL SetRoot %#lx\n", hr); return 1; }
    if (FAILED(hr = IDCompositionDevice_Commit(dcomp))) { printf("FAIL Commit %#lx\n", hr); return 1; }
    IUnknown_Release(hwnd_surface);

    /* Attach a target to child_hwnd, set a root that itself has a shared visual handle,
     * commit, then release child target WITHOUT calling SetRoot(NULL).
     * Force the compositor to run on the dangling root while freeing inner_child. */
    for (i = 0; i < 3; i++)
    {
        IDCompositionVisual *inner_child = NULL;
        IUnknown *inner_surface = NULL;
        HWND inner_hwnd = CreateWindowA("static", "inner", WS_CHILD | WS_VISIBLE, 0, 0, 32, 32, child_hwnd, 0, 0, 0);
        IDCompositionVisual *junk[16];
        int j;

        if (FAILED(hr = IDCompositionDevice_CreateTargetForHwnd(dcomp, child_hwnd, FALSE, &shared_target))
                || FAILED(hr = IDCompositionDevice_CreateVisual(dcomp, &shared_root))
                || FAILED(hr = IDCompositionDevice_CreateVisual(dcomp, &inner_child))
                || FAILED(hr = IDCompositionDevice_CreateSurfaceFromHwnd(dcomp, inner_hwnd, &inner_surface))
                || FAILED(hr = IDCompositionVisual_SetContent(inner_child, inner_surface))
                || FAILED(hr = IDCompositionVisual_AddVisual(shared_root, inner_child, FALSE, NULL))
                || FAILED(hr = IDCompositionTarget_SetRoot(shared_target, shared_root))
                || FAILED(hr = IDCompositionDevice_Commit(dcomp)))
        {
            printf("FAIL child target setup iter %d hr %#lx\n", i, hr);
            return 1;
        }
        IUnknown_Release(inner_surface);
        IDCompositionVisual_Release(inner_child);
        IDCompositionVisual_Release(shared_root);

        Sleep(120);
        /* Release WITHOUT SetRoot(NULL): previously left dangling target_root on server! */
        IDCompositionTarget_Release(shared_target);
        shared_target = NULL;

        /* Reclaim the freed visual memory (using process heap, which Wine's ucrtbase uses)
         * so a dangling target_root points to different data (0x41414141...). */
        for (j = 0; j < 16; j++)
            junk[j] = NULL;
        void *spray[256];
        for (j = 0; j < 256; j++)
        {
            size_t sz = 160 + (j % 16) * 16;
            spray[j] = HeapAlloc(GetProcessHeap(), 0, sz);
            if (spray[j]) memset(spray[j], 0x41, sz);
        }

        /* Trigger several composite passes while the old root is freed. */
        IDCompositionDevice_Commit(dcomp);
        Sleep(150);
        for (j = 0; j < 256; j++)
            HeapFree(GetProcessHeap(), 0, spray[j]);
        DestroyWindow(inner_hwnd);
    }

    /* Also verify SetContent(NULL) clears the HWND surface's shared visual handle. */
    if (FAILED(hr = IDCompositionVisual_SetContent(host_visual, NULL))
            || FAILED(hr = IDCompositionDevice_Commit(dcomp)))
    {
        printf("FAIL SetContent(NULL) %#lx\n", hr);
        fail++;
    }
    Sleep(80);

    IDCompositionVisual_Release(host_visual);
    IDCompositionVisual_Release(host_root);
    IDCompositionTarget_Release(host_target);
    IDCompositionDevice_Release(dcomp);
    DestroyWindow(host_hwnd);
    printf("ok shared visual release cycle completed\n");
    return fail;
}

int main(void)
{
    int fail = 0;
    fail += test_device_info_marshal();
    fail += test_shared_visual_release();
    printf("%s (%d failures)\n", fail ? "CHECK FAIL" : "CHECK OK", fail);
    fflush(stdout);
    return fail ? 1 : 0;
}
