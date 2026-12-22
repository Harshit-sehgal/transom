/* Direct2D Shadow and Gaussian blur effects drawn with DrawImage, alone and in the chain XAML's compositor builds for a
 * dialog shadow (affine transform -> shadow -> affine transform). A shadow is the source's alpha, blurred, in the shadow
 * colour: drawing the source itself instead shows as a hard opaque block. */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <stdio.h>
#include <math.h>
#include <d3d11.h>
#include <d2d1_1.h>
#include <d2d1effects.h>
#define MUST(x) do { HRESULT h_ = (x); if (FAILED(h_)) { printf("FAIL %s %#lx\n", #x, h_); exit(1); } } while (0)
enum { N = 100 };
static ID3D11Device *d; static ID3D11DeviceContext *c; static ID2D1DeviceContext *dc; static ID3D11Texture2D *t, *st; static int bad;
static BYTE px[N * N * 4];

static void grab(void)
{
    D3D11_MAPPED_SUBRESOURCE map; int y;
    ID3D11DeviceContext_CopyResource(c, (ID3D11Resource *)st, (ID3D11Resource *)t);
    MUST(ID3D11DeviceContext_Map(c, (ID3D11Resource *)st, 0, D3D11_MAP_READ, 0, &map));
    for (y = 0; y < N; y++) memcpy(px + y * N * 4, (BYTE *)map.pData + y * map.RowPitch, N * 4);
    ID3D11DeviceContext_Unmap(c, (ID3D11Resource *)st, 0);
}
/* pixel x,y as B G R A */
static void expect(const char *what, int x, int y, int lo_a, int hi_a, int max_rgb)
{
    BYTE *p = px + (y * N + x) * 4;
    if (p[3] < lo_a || p[3] > hi_a || p[0] > max_rgb || p[1] > max_rgb || p[2] > max_rgb)
    { bad++; printf("FAIL %s at %d,%d: BGRA %d %d %d %d, want alpha %d..%d, colour <= %d\n", what, x, y, p[0], p[1], p[2], p[3], lo_a, hi_a, max_rgb); }
}
static void draw(ID2D1Image *img, float ox, float oy)
{
    D2D1_COLOR_F clear = {0}; D2D1_POINT_2F off = {ox, oy};
    ID2D1DeviceContext_BeginDraw(dc); ID2D1DeviceContext_Clear(dc, &clear);
    ID2D1DeviceContext_DrawImage(dc, img, &off, NULL, D2D1_INTERPOLATION_MODE_LINEAR, D2D1_COMPOSITE_MODE_SOURCE_OVER);
    MUST(ID2D1DeviceContext_EndDraw(dc, NULL, NULL)); grab();
}
int main(void)
{
    ID2D1Factory1 *f; IDXGIDevice *xd; ID2D1Device *dd; IDXGISurface *sf; ID2D1Bitmap1 *target, *src; ID2D1Effect *sh, *bl, *a1, *a2; ID2D1Image *out;
    D3D11_TEXTURE2D_DESC td = {N, N, 1, 1, DXGI_FORMAT_B8G8R8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE};
    D2D1_BITMAP_PROPERTIES1 bp = {{DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED}, 96, 96, D2D1_BITMAP_OPTIONS_TARGET};
    D2D1_BITMAP_PROPERTIES1 sp = {{DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED}, 96, 96, 0};
    static DWORD white[20 * 20]; D2D1_SIZE_U ss = {20, 20}; D2D1_VECTOR_4F black = {0, 0, 0, 1}; float sigma = 4.0f; int i;
    D2D1_MATRIX_3X2_F half = {{{0.5f, 0, 0, 0.5f, 0, 0}}}, twice = {{{2, 0, 0, 2, 0, 0}}};
    for (i = 0; i < 400; i++) white[i] = 0xffffffff;
    MUST(D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, D3D11_CREATE_DEVICE_BGRA_SUPPORT, NULL, 0, D3D11_SDK_VERSION, &d, NULL, &c));
    MUST(ID3D11Device_QueryInterface(d, &IID_IDXGIDevice, (void **)&xd)); MUST(D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED, &IID_ID2D1Factory1, NULL, (void **)&f));
    MUST(ID2D1Factory1_CreateDevice(f, xd, &dd)); MUST(ID2D1Device_CreateDeviceContext(dd, 0, &dc));
    MUST(ID3D11Device_CreateTexture2D(d, &td, NULL, &t)); td.Usage = D3D11_USAGE_STAGING; td.BindFlags = 0; td.CPUAccessFlags = D3D11_CPU_ACCESS_READ; MUST(ID3D11Device_CreateTexture2D(d, &td, NULL, &st));
    MUST(ID3D11Texture2D_QueryInterface(t, &IID_IDXGISurface, (void **)&sf)); MUST(ID2D1DeviceContext_CreateBitmapFromDxgiSurface(dc, sf, &bp, &target));
    ID2D1DeviceContext_SetTarget(dc, (ID2D1Image *)target);
    MUST(ID2D1DeviceContext_CreateBitmap(dc, ss, white, 80, &sp, &src));

    /* shadow of a white 20x20 square at 40,40 */
    MUST(ID2D1DeviceContext_CreateEffect(dc, &CLSID_D2D1Shadow, &sh));
    ID2D1Effect_SetInput(sh, 0, (ID2D1Image *)src, TRUE);
    MUST(ID2D1Effect_SetValue(sh, D2D1_SHADOW_PROP_BLUR_STANDARD_DEVIATION, D2D1_PROPERTY_TYPE_FLOAT, (BYTE *)&sigma, sizeof(sigma)));
    MUST(ID2D1Effect_SetValue(sh, D2D1_SHADOW_PROP_COLOR, D2D1_PROPERTY_TYPE_VECTOR4, (BYTE *)&black, sizeof(black)));
    ID2D1Effect_GetOutput(sh, &out); draw(out, 40, 40); ID2D1Image_Release(out);
    expect("shadow centre", 50, 50, 230, 255, 10);
    expect("shadow edge", 40, 50, 90, 165, 10);
    expect("shadow 6 px out", 34, 50, 3, 60, 10);
    expect("shadow far out", 20, 50, 0, 0, 0);

    /* Gaussian blur keeps the colour */
    MUST(ID2D1DeviceContext_CreateEffect(dc, &CLSID_D2D1GaussianBlur, &bl));
    ID2D1Effect_SetInput(bl, 0, (ID2D1Image *)src, TRUE);
    MUST(ID2D1Effect_SetValue(bl, D2D1_GAUSSIANBLUR_PROP_STANDARD_DEVIATION, D2D1_PROPERTY_TYPE_FLOAT, (BYTE *)&sigma, sizeof(sigma)));
    ID2D1Effect_GetOutput(bl, &out); draw(out, 40, 40); ID2D1Image_Release(out);
    expect("blur centre", 50, 50, 230, 255, 255);
    expect("blur edge", 40, 50, 90, 165, 255);
    expect("blur 6 px out", 34, 50, 3, 60, 255);
    if (px[(50 * N + 50) * 4] < 230) { bad++; puts("FAIL blur lost the white colour"); }

    /* XAML's chain: shrink, shadow, grow back */
    MUST(ID2D1DeviceContext_CreateEffect(dc, &CLSID_D2D12DAffineTransform, &a1)); MUST(ID2D1DeviceContext_CreateEffect(dc, &CLSID_D2D12DAffineTransform, &a2));
    ID2D1Effect_SetInput(a1, 0, (ID2D1Image *)src, TRUE);
    MUST(ID2D1Effect_SetValue(a1, D2D1_2DAFFINETRANSFORM_PROP_TRANSFORM_MATRIX, D2D1_PROPERTY_TYPE_MATRIX_3X2, (BYTE *)&half, sizeof(half)));
    sigma = 2.0f; MUST(ID2D1Effect_SetValue(sh, D2D1_SHADOW_PROP_BLUR_STANDARD_DEVIATION, D2D1_PROPERTY_TYPE_FLOAT, (BYTE *)&sigma, sizeof(sigma)));
    ID2D1Effect_GetOutput(a1, &out); ID2D1Effect_SetInput(sh, 0, out, TRUE); ID2D1Image_Release(out);
    ID2D1Effect_GetOutput(sh, &out); ID2D1Effect_SetInput(a2, 0, out, TRUE); ID2D1Image_Release(out);
    MUST(ID2D1Effect_SetValue(a2, D2D1_2DAFFINETRANSFORM_PROP_TRANSFORM_MATRIX, D2D1_PROPERTY_TYPE_MATRIX_3X2, (BYTE *)&twice, sizeof(twice)));
    ID2D1Effect_GetOutput(a2, &out); draw(out, 40, 40); ID2D1Image_Release(out);
    expect("chain centre", 50, 50, 220, 255, 10);
    expect("chain edge", 40, 50, 80, 175, 10);
    expect("chain 6 px out", 34, 50, 3, 70, 10);
    expect("chain far out", 20, 50, 0, 0, 0);

    printf("done, %d bad\n", bad); return bad;
}
