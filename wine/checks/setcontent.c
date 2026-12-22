/* Calling IDCompositionVisual::SetContent() with a swapchain used to create an unused
 * ID2D1Device + ID2D1DeviceContext + ID2D1GdiInteropRenderTarget while holding dcomp_cs
 * (recompiling all D2D shape shaders on every call and pinning an extra reference to the
 * DXGI device), and released the previous content while holding dcomp_cs. */
#define COBJMACROS
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_2.h>
#include <dcomp.h>
#include <d2d1_1.h>
#include <stdio.h>

static ULONG refcount_of(IUnknown *obj)
{
    IUnknown_AddRef(obj);
    return IUnknown_Release(obj);
}

int main(void)
{
    static const GUID iid_dcomp = {0xc37ea93a, 0xe7aa, 0x450d, {0xb1, 0x6f, 0x97, 0x46, 0xcb, 0x04, 0x07, 0xf3}};
    HWND hwnd;
    ID3D11Device *d3d = NULL;
    ID3D11DeviceContext *ctx = NULL;
    IDXGIDevice *dxgi = NULL;
    IDXGIAdapter *adapter = NULL;
    IDXGIFactory2 *factory = NULL;
    IDXGISwapChain1 *sc = NULL;
    IDCompositionDevice *dcomp = NULL;
    IDCompositionVisual *visual = NULL;
    ID2D1Device *d2d = NULL;
    DXGI_SWAP_CHAIN_DESC1 desc = {0};
    DWORD t0, sc_ms, d2d_ms;
    ULONG base_dxgi_refs, with_content_dxgi_refs, after_clear_dxgi_refs;
    HRESULT hr;
    int i, fail = 0;

    hwnd = CreateWindowA("static", "setcontent", WS_POPUP, 0, 0, 64, 64, 0, 0, 0, 0);
    hr = D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, D3D11_CREATE_DEVICE_BGRA_SUPPORT,
            NULL, 0, D3D11_SDK_VERSION, &d3d, NULL, &ctx);
    if (FAILED(hr))
        hr = D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_WARP, NULL, D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                NULL, 0, D3D11_SDK_VERSION, &d3d, NULL, &ctx);
    if (FAILED(hr)
            || FAILED(hr = ID3D11Device_QueryInterface(d3d, &IID_IDXGIDevice, (void **)&dxgi))
            || FAILED(hr = IDXGIDevice_GetAdapter(dxgi, &adapter))
            || FAILED(hr = IDXGIAdapter_GetParent(adapter, &IID_IDXGIFactory2, (void **)&factory)))
    {
        printf("FAIL d3d setup %#lx\n", hr);
        return 2;
    }

    desc.Width = 64;
    desc.Height = 64;
    desc.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
    desc.SampleDesc.Count = 1;
    desc.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    desc.BufferCount = 2;
    desc.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
    desc.AlphaMode = DXGI_ALPHA_MODE_PREMULTIPLIED;
    if (FAILED(hr = IDXGIFactory2_CreateSwapChainForComposition(factory, (IUnknown *)d3d, &desc, NULL, &sc)))
    {
        printf("FAIL swapchain %#lx\n", hr);
        return 2;
    }
    if (FAILED(hr = DCompositionCreateDevice(dxgi, &iid_dcomp, (void **)&dcomp))
            || FAILED(hr = IDCompositionDevice_CreateVisual(dcomp, &visual)))
    {
        printf("FAIL dcomp setup %#lx\n", hr);
        return 2;
    }

    /* Warm up once */
    if (FAILED(hr = IDCompositionVisual_SetContent(visual, (IUnknown *)sc)))
    {
        printf("FAIL warm SetContent %#lx\n", hr);
        return 2;
    }
    if (FAILED(hr = IDCompositionVisual_SetContent(visual, NULL)))
    {
        printf("FAIL warm SetContent(NULL) %#lx\n", hr);
        return 2;
    }

    base_dxgi_refs = refcount_of((IUnknown *)dxgi);
    if (FAILED(hr = IDCompositionVisual_SetContent(visual, (IUnknown *)sc)))
    {
        printf("FAIL SetContent %#lx\n", hr);
        return 2;
    }
    with_content_dxgi_refs = refcount_of((IUnknown *)dxgi);
    if (with_content_dxgi_refs != base_dxgi_refs)
    {
        printf("FAIL SetContent pinned extra dxgi_device refs: base=%lu with_content=%lu\n",
                base_dxgi_refs, with_content_dxgi_refs);
        fail++;
    }

    t0 = GetTickCount();
    for (i = 0; i < 20; i++)
    {
        if (FAILED(hr = IDCompositionVisual_SetContent(visual, (IUnknown *)sc)))
        {
            printf("FAIL SetContent iter %d hr %#lx\n", i, hr);
            return 2;
        }
    }
    sc_ms = GetTickCount() - t0;
    printf("SetContent x20: %lu ms\n", sc_ms);
    if (sc_ms > 200)
    {
        printf("FAIL SetContent x20 too slow (%lu ms > 200 ms)\n", sc_ms);
        fail++;
    }

    IDCompositionVisual_SetContent(visual, NULL);
    after_clear_dxgi_refs = refcount_of((IUnknown *)dxgi);
    if (after_clear_dxgi_refs != base_dxgi_refs)
    {
        printf("FAIL SetContent(NULL) leaked dxgi_device refs: base=%lu after=%lu\n",
                base_dxgi_refs, after_clear_dxgi_refs);
        fail++;
    }

    /* Check D2D1CreateDevice shader caching */
    if (SUCCEEDED(D2D1CreateDevice(dxgi, NULL, &d2d)))
        ID2D1Device_Release(d2d);
    t0 = GetTickCount();
    for (i = 0; i < 20; i++)
    {
        if (FAILED(hr = D2D1CreateDevice(dxgi, NULL, &d2d)))
        {
            printf("FAIL D2D1CreateDevice iter %d hr %#lx\n", i, hr);
            return 2;
        }
        ID2D1Device_Release(d2d);
    }
    d2d_ms = GetTickCount() - t0;
    printf("D2D1CreateDevice x20: %lu ms\n", d2d_ms);
    if (d2d_ms > 200)
    {
        printf("FAIL D2D1CreateDevice x20 too slow (%lu ms > 200 ms)\n", d2d_ms);
        fail++;
    }

    IDCompositionVisual_Release(visual);
    IDCompositionDevice_Release(dcomp);
    IDXGISwapChain1_Release(sc);
    IDXGIFactory2_Release(factory);
    IDXGIAdapter_Release(adapter);
    IDXGIDevice_Release(dxgi);
    ID3D11DeviceContext_Release(ctx);
    ID3D11Device_Release(d3d);
    DestroyWindow(hwnd);
    printf("%s (%d failures)\n", fail ? "CHECK FAIL" : "CHECK OK", fail);
    return fail;
}
