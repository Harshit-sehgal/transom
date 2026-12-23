/* Direct2D layers: geometric mask, opacity, bounds, transforms, nesting, and a change of target while a layer is open, as
 * XAML's compositor does it to cut the inside out of a menu's shadow (without layers that was an opaque black frame). */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <stdio.h>
#include <math.h>
#include <float.h>
#include <stdlib.h>
#include <d3d11.h>
#include <d2d1_1.h>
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
/* pixel x,y is argb, give or take 2 */
static void expect(const char *what, int x, int y, DWORD argb)
{
    BYTE *p = px + (y * N + x) * 4; int i;
    for (i = 0; i < 4; i++) if (abs(p[i] - (int)(argb >> i * 8 & 255)) > 2) break;
    if (i < 4) { bad++; printf("FAIL %s at %d,%d: %08lx, want %08lx\n", what, x, y, *(DWORD *)p, argb); }
}
static ID2D1SolidColorBrush *brush(float r, float g, float b, float a)
{
    D2D1_COLOR_F c = {r, g, b, a}; ID2D1SolidColorBrush *ret;
    MUST(ID2D1DeviceContext_CreateSolidColorBrush(dc, &c, NULL, &ret)); return ret;
}
static void begin(void)
{
    D2D1_COLOR_F blue = {0, 0, 1, 1}; D2D1_MATRIX_3X2_F id = {{{1, 0, 0, 1, 0, 0}}};
    ID2D1DeviceContext_BeginDraw(dc); ID2D1DeviceContext_SetTransform(dc, &id); ID2D1DeviceContext_Clear(dc, &blue);
}
static void end(void) { MUST(ID2D1DeviceContext_EndDraw(dc, NULL, NULL)); grab(); }

int main(void)
{
    ID2D1Factory1 *f; IDXGIDevice *xd; ID2D1Device *dd; IDXGISurface *sf; ID2D1Bitmap1 *target, *other; ID2D1RectangleGeometry *inner; ID2D1PathGeometry *ring;
    ID2D1GeometrySink *sink; ID2D1SolidColorBrush *red, *green; ID2D1RectangleGeometry *outer;
    D3D11_TEXTURE2D_DESC td = {N, N, 1, 1, DXGI_FORMAT_B8G8R8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE};
    D2D1_BITMAP_PROPERTIES1 bp = {{DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED}, 96, 96, D2D1_BITMAP_OPTIONS_TARGET};
    D2D1_RECT_F all = {0, 0, N, N}, ri = {30, 30, 70, 70}, left = {0, 0, 50, N}, small = {0, 0, 10, 10}; D2D1_SIZE_U os = {N, N};
    D2D1_LAYER_PARAMETERS1 lp = {{-FLT_MAX, -FLT_MAX, FLT_MAX, FLT_MAX}, NULL, D2D1_ANTIALIAS_MODE_ALIASED, {{{1, 0, 0, 1, 0, 0}}}, 1.0f, NULL, 0}, p;
    D2D1_MATRIX_3X2_F move = {{{1, 0, 0, 1, 20, 0}}}, twice = {{{2, 0, 0, 2, 0, 0}}}, id = {{{1, 0, 0, 1, 0, 0}}};

    MUST(D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, D3D11_CREATE_DEVICE_BGRA_SUPPORT, NULL, 0, D3D11_SDK_VERSION, &d, NULL, &c));
    MUST(ID3D11Device_QueryInterface(d, &IID_IDXGIDevice, (void **)&xd)); MUST(D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED, &IID_ID2D1Factory1, NULL, (void **)&f));
    MUST(ID2D1Factory1_CreateDevice(f, xd, &dd)); MUST(ID2D1Device_CreateDeviceContext(dd, 0, &dc));
    MUST(ID3D11Device_CreateTexture2D(d, &td, NULL, &t)); td.Usage = D3D11_USAGE_STAGING; td.BindFlags = 0; td.CPUAccessFlags = D3D11_CPU_ACCESS_READ; MUST(ID3D11Device_CreateTexture2D(d, &td, NULL, &st));
    MUST(ID3D11Texture2D_QueryInterface(t, &IID_IDXGISurface, (void **)&sf)); MUST(ID2D1DeviceContext_CreateBitmapFromDxgiSurface(dc, sf, &bp, &target));
    ID2D1DeviceContext_SetTarget(dc, (ID2D1Image *)target);
    MUST(ID2D1DeviceContext_CreateBitmap(dc, os, NULL, 0, &bp, &other));
    red = brush(1, 0, 0, 1); green = brush(0, 1, 0, 1);

    MUST(ID2D1Factory1_CreateRectangleGeometry(f, &all, &outer)); MUST(ID2D1Factory1_CreateRectangleGeometry(f, &ri, &inner));
    MUST(ID2D1Factory1_CreatePathGeometry(f, (ID2D1PathGeometry1 **)&ring)); MUST(ID2D1PathGeometry_Open(ring, &sink));
    MUST(ID2D1RectangleGeometry_CombineWithGeometry(outer, (ID2D1Geometry *)inner, D2D1_COMBINE_MODE_EXCLUDE, NULL, 0.25f, (ID2D1SimplifiedGeometrySink *)sink)); MUST(ID2D1GeometrySink_Close(sink));

    /* XAML's shadow: everything but the inside, and another target in the middle of it */
    begin(); p = lp; p.geometricMask = (ID2D1Geometry *)ring; ID2D1DeviceContext_PushLayer(dc, &p, NULL);
    ID2D1DeviceContext_SetTarget(dc, (ID2D1Image *)other); ID2D1DeviceContext_FillRectangle(dc, &all, (ID2D1Brush *)green);
    ID2D1DeviceContext_SetTarget(dc, (ID2D1Image *)target); ID2D1DeviceContext_FillRectangle(dc, &all, (ID2D1Brush *)red);
    ID2D1DeviceContext_PopLayer(dc); end();
    expect("ring, outside", 10, 10, 0xffff0000); expect("ring, outside", 75, 50, 0xffff0000); expect("ring, inside", 50, 50, 0xff0000ff);

    /* half transparent; two shapes over each other count as one */
    begin(); p = lp; p.opacity = 0.5f; ID2D1DeviceContext_PushLayer(dc, &p, NULL);
    ID2D1DeviceContext_FillRectangle(dc, &all, (ID2D1Brush *)red); ID2D1DeviceContext_FillRectangle(dc, &left, (ID2D1Brush *)green);
    ID2D1DeviceContext_PopLayer(dc); end();
    expect("opacity", 20, 50, 0xff008080); expect("opacity", 80, 50, 0xff800080);

    /* bounds, mask transform and world transform; the world transform changes before the pop */
    begin(); ID2D1DeviceContext_SetTransform(dc, &twice); p = lp; p.geometricMask = (ID2D1Geometry *)inner; p.maskTransform = move; p.maskTransform._11 = p.maskTransform._22 = 0.5f;
    p.contentBounds.bottom = 25; ID2D1DeviceContext_PushLayer(dc, &p, NULL); ID2D1DeviceContext_SetTransform(dc, &id);
    ID2D1DeviceContext_FillRectangle(dc, &all, (ID2D1Brush *)red); ID2D1DeviceContext_PopLayer(dc); end();
    expect("transform, inside", 90, 40, 0xffff0000); expect("transform, left of the mask", 60, 40, 0xff0000ff); expect("transform, below the bounds", 90, 60, 0xff0000ff);

    /* one in another, with a clip and Clear(), which ends at the layer */
    begin(); p = lp; p.geometricMask = (ID2D1Geometry *)inner; ID2D1DeviceContext_PushLayer(dc, &p, NULL); p = lp; p.opacity = 0.5f; ID2D1DeviceContext_PushLayer(dc, &p, NULL);
    ID2D1DeviceContext_PushAxisAlignedClip(dc, &left, D2D1_ANTIALIAS_MODE_ALIASED); { D2D1_COLOR_F w = {1, 1, 1, 1}; ID2D1DeviceContext_Clear(dc, &w); } ID2D1DeviceContext_PopAxisAlignedClip(dc);
    ID2D1DeviceContext_PopLayer(dc); ID2D1DeviceContext_PopLayer(dc); ID2D1DeviceContext_FillRectangle(dc, &small, (ID2D1Brush *)green); end();
    expect("nested, inside", 40, 50, 0xff8080ff); expect("nested, right of the clip", 60, 50, 0xff0000ff); expect("nested, outside", 20, 50, 0xff0000ff); expect("after the layers", 5, 5, 0xff00ff00);

    /* the brush says how much shows */
    begin(); { ID2D1SolidColorBrush *half = brush(0, 0, 0, 0.5f); p = lp; p.opacityBrush = (ID2D1Brush *)half; ID2D1DeviceContext_PushLayer(dc, &p, NULL);
    ID2D1DeviceContext_FillRectangle(dc, &all, (ID2D1Brush *)red); ID2D1DeviceContext_PopLayer(dc); } end();
    expect("opacity brush", 50, 50, 0xff800080);

    /* a target without alpha takes layers too */
    { D2D1_BITMAP_PROPERTIES1 xp = bp; ID2D1Bitmap1 *x8; HRESULT hr; xp.pixelFormat.format = DXGI_FORMAT_B8G8R8X8_UNORM; xp.pixelFormat.alphaMode = D2D1_ALPHA_MODE_IGNORE;
    MUST(ID2D1DeviceContext_CreateBitmap(dc, os, NULL, 0, &xp, &x8)); ID2D1DeviceContext_SetTarget(dc, (ID2D1Image *)x8);
    ID2D1DeviceContext_BeginDraw(dc); ID2D1DeviceContext_PushLayer(dc, &lp, NULL); ID2D1DeviceContext_PopLayer(dc);
    if (FAILED(hr = ID2D1DeviceContext_EndDraw(dc, NULL, NULL))) { bad++; printf("FAIL layer on a B8G8R8X8 target %#lx\n", hr); }
    ID2D1DeviceContext_SetTarget(dc, (ID2D1Image *)target); }

    /* a pop too many is an error, and the next frame works again */
    ID2D1DeviceContext_BeginDraw(dc); ID2D1DeviceContext_PopLayer(dc);
    if (ID2D1DeviceContext_EndDraw(dc, NULL, NULL) != D2DERR_POP_CALL_DID_NOT_MATCH_PUSH) { bad++; printf("FAIL extra PopLayer accepted\n"); }
    begin(); end(); expect("afterwards", 50, 50, 0xff0000ff);
    printf(bad ? "%d failed\n" : "layers ok\n", bad); return !!bad;
}
