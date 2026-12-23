/* A long wait for the GPU must not keep a processor core busy: processor time of the waiting thread against the time that passes.
 * x86_64-w64-mingw32-gcc -O2 cswait.c -o cswait.exe -ld3d11 -ldxguid */
#define COBJMACROS
#include <windows.h>
#include <d3d11.h>
#include <stdio.h>

static double thread_ms(void)
{
    FILETIME c, e, k, u;
    GetThreadTimes(GetCurrentThread(), &c, &e, &k, &u);
    return ((((ULONGLONG)k.dwHighDateTime + u.dwHighDateTime) << 32) + (ULONGLONG)k.dwLowDateTime + u.dwLowDateTime) / 1e4;
}

int main(void)
{
    D3D11_TEXTURE2D_DESC desc = {4096, 4096, 1, 1, DXGI_FORMAT_B8G8R8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET};
    ID3D11Texture2D *a, *b, *staging;
    D3D11_MAPPED_SUBRESOURCE map;
    ID3D11DeviceContext *ctx;
    double cpu = 0, wall = 0;
    ID3D11Device *dev;
    HRESULT hr;
    int i, j;

    hr = D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, D3D11_CREATE_DEVICE_BGRA_SUPPORT, NULL, 0, D3D11_SDK_VERSION, &dev, NULL, &ctx);
    if (FAILED(hr)) return printf("no device %#lx\n", hr), 2;
    ID3D11Device_CreateTexture2D(dev, &desc, NULL, &a);
    ID3D11Device_CreateTexture2D(dev, &desc, NULL, &b);
    desc.Usage = D3D11_USAGE_STAGING; desc.BindFlags = 0; desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    ID3D11Device_CreateTexture2D(dev, &desc, NULL, &staging);
    for (i = 0; i < 20; ++i)
    {
        DWORD start;
        double t;
        for (j = 0; j < 40; ++j)
        {
            ID3D11DeviceContext_CopyResource(ctx, (ID3D11Resource *)a, (ID3D11Resource *)b);
            ID3D11DeviceContext_CopyResource(ctx, (ID3D11Resource *)b, (ID3D11Resource *)a);
        }
        ID3D11DeviceContext_CopyResource(ctx, (ID3D11Resource *)staging, (ID3D11Resource *)a);
        start = GetTickCount(); t = thread_ms();
        hr = ID3D11DeviceContext_Map(ctx, (ID3D11Resource *)staging, 0, D3D11_MAP_READ, 0, &map);
        cpu += thread_ms() - t; wall += GetTickCount() - start;
        if (SUCCEEDED(hr)) ID3D11DeviceContext_Unmap(ctx, (ID3D11Resource *)staging, 0);
    }
    printf("waited %.0f ms, processor time %.0f ms: %s\n", wall, cpu, wall < 100 ? "SKIPPED (too short)" : cpu < wall / 3 ? "ok" : "FAILED");
    return cpu >= wall / 3;
}
