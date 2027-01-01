/* Build with -ld3d11 -ldxguid -luser32. Run with WineD3D's OpenGL renderer.
 * The context used for resource sharing must survive its temporary window.
 * A top-level window on a command stream thread blocks session shutdown.
 */
#define COBJMACROS
#include <windows.h>
#include <d3d11.h>
#include <stdio.h>

#define CHECK(c) do { if (!(c)) { fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #c); ExitProcess(1); } } while (0)
#define HR(call) do { HRESULT hr_ = (call); if (FAILED(hr_)) { fprintf(stderr, "FAIL line %d: %s (%08lx)\n", \
        __LINE__, #call, (unsigned long)hr_); ExitProcess(1); } } while (0)

enum { TEX_SIZE = 32 };
struct device
{
    ID3D11Device *d;
    ID3D11DeviceContext *ctx;
    ID3D11Texture2D *texture;
};

static unsigned int stalled, reads;

static BOOL CALLBACK check_window(HWND hwnd, LPARAM param)
{
    DWORD pid = 0;
    char cls[80];

    (void)param;
    GetWindowThreadProcessId(hwnd, &pid);
    if (pid == GetCurrentProcessId() && GetClassNameA(hwnd, cls, sizeof(cls))
            && !lstrcmpA(cls, "WineD3D_OpenGL")
            && !SendMessageTimeoutW(hwnd, WM_NULL, 0, 0, SMTO_BLOCK | SMTO_ABORTIFHUNG, 500, NULL)
            && IsWindow(hwnd))
        ++stalled;
    return TRUE;
}

static void create_device(struct device *dev)
{
    HR(D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, 0, NULL, 0,
            D3D11_SDK_VERSION, &dev->d, NULL, &dev->ctx));
}

static void release_device(struct device *dev)
{
    ID3D11Texture2D_Release(dev->texture);
    ID3D11DeviceContext_Release(dev->ctx);
    ID3D11Device_Release(dev->d);
}

static void transfer(struct device *src, struct device *dst, unsigned int rgb)
{
    const FLOAT color[] = {!!(rgb & 1), !!(rgb & 2), !!(rgb & 4), 1.0f};
    D3D11_QUERY_DESC query_desc = {D3D11_QUERY_EVENT, 0};
    D3D11_TEXTURE2D_DESC desc;
    D3D11_MAPPED_SUBRESOURCE map;
    ID3D11RenderTargetView *view;
    ID3D11Texture2D *staging;
    ID3D11Query *done;
    unsigned int x, y, c;
    DWORD start;
    HRESULT hr;

    HR(ID3D11Device_CreateRenderTargetView(src->d, (ID3D11Resource *)src->texture, NULL, &view));
    HR(ID3D11Device_CreateQuery(src->d, &query_desc, &done));
    ID3D11DeviceContext_ClearRenderTargetView(src->ctx, view, color);
    ID3D11DeviceContext_End(src->ctx, (ID3D11Asynchronous *)done);
    ID3D11DeviceContext_Flush(src->ctx);
    start = GetTickCount();
    while ((hr = ID3D11DeviceContext_GetData(src->ctx, (ID3D11Asynchronous *)done, NULL, 0, 0)) == S_FALSE)
    {
        CHECK(GetTickCount() - start < 5000);
        Sleep(1);
    }
    CHECK(hr == S_OK);
    ID3D11Query_Release(done);
    ID3D11RenderTargetView_Release(view);

    ID3D11Texture2D_GetDesc(dst->texture, &desc);
    CHECK(desc.Width == TEX_SIZE && desc.Height == TEX_SIZE && desc.Format == DXGI_FORMAT_R8G8B8A8_UNORM);
    desc.Usage = D3D11_USAGE_STAGING;
    desc.BindFlags = desc.MiscFlags = 0;
    desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    HR(ID3D11Device_CreateTexture2D(dst->d, &desc, NULL, &staging));
    ID3D11DeviceContext_CopyResource(dst->ctx, (ID3D11Resource *)staging, (ID3D11Resource *)dst->texture);
    HR(ID3D11DeviceContext_Map(dst->ctx, (ID3D11Resource *)staging, 0, D3D11_MAP_READ, 0, &map));
    for (y = 0; y < TEX_SIZE; ++y)
    {
        const BYTE *p = (const BYTE *)map.pData + y * map.RowPitch;
        for (x = 0; x < TEX_SIZE; ++x)
            for (c = 0; c < 4; ++c)
                CHECK(p[4 * x + c] == (color[c] ? 255 : 0));
    }
    ID3D11DeviceContext_Unmap(dst->ctx, (ID3D11Resource *)staging, 0);
    ID3D11Texture2D_Release(staging);
    ++reads;
}

static void test_pair(void)
{
    D3D11_TEXTURE2D_DESC desc = {TEX_SIZE, TEX_SIZE, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0},
        D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE, 0, D3D11_RESOURCE_MISC_SHARED};
    struct device a, b;
    IDXGIResource *resource;
    HANDLE shared = NULL;

    create_device(&a);
    HR(ID3D11Device_CreateTexture2D(a.d, &desc, NULL, &a.texture));
    HR(ID3D11Texture2D_QueryInterface(a.texture, &IID_IDXGIResource, (void **)&resource));
    HR(IDXGIResource_GetSharedHandle(resource, &shared));
    CHECK(shared != NULL);
    IDXGIResource_Release(resource);
    create_device(&b);
    HR(ID3D11Device_OpenSharedResource(b.d, shared, &IID_ID3D11Texture2D, (void **)&b.texture));
    transfer(&a, &b, 1);
    transfer(&b, &a, 2);
    transfer(&a, &b, 4);
    transfer(&b, &a, 7);
    CHECK(EnumWindows(check_window, 0));
    release_device(&b);
    release_device(&a);
}

int main(void)
{
    test_pair();
    test_pair();
    printf("driver wayland=%d x11=%d\n", !!GetModuleHandleA("winewayland.drv"), !!GetModuleHandleA("winex11.drv"));
    printf("readbacks=%u pixels=%u stalled=%u\n", reads, reads * TEX_SIZE * TEX_SIZE, stalled);
    CHECK(reads == 8 && !stalled);
    puts("OK");
    return 0;
}
