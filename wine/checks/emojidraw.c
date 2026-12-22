/* Direct2D text with emoji that only exist as PNG pictures (Noto Color Emoji), and keycaps inside ordinary text: both must be drawn
 * in colour and the digit before a keycap must stay a digit. */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <stdio.h>
#include <d3d11.h>
#include <d2d1_3.h>
#include <dwrite_3.h>
#define MUST(x) do { HRESULT h_ = (x); if (FAILED(h_)) { printf("FAIL %s %#lx\n", #x, h_); exit(1); } } while (0)
enum { W = 200, H = 60 };
static ID3D11Device *d; static ID3D11DeviceContext *c; static ID2D1DeviceContext *dc; static ID3D11Texture2D *t, *st;
static IDWriteFactory *dw; static ID2D1SolidColorBrush *br; static int bad;

static void check(const char *what, const WCHAR *font, const WCHAR *text, float size, int min_color, float min_width, float max_width)
{
    D3D11_MAPPED_SUBRESOURCE map; D2D1_COLOR_F white = {1, 1, 1, 1}; D2D1_POINT_2F o = {5, 5}; int x, y, color = 0, dark = 0;
    IDWriteTextFormat *tf; IDWriteTextLayout *tl; DWRITE_TEXT_METRICS m;
    MUST(IDWriteFactory_CreateTextFormat(dw, font, NULL, 400, 0, 5, size, L"en-us", &tf));
    MUST(IDWriteFactory_CreateTextLayout(dw, text, lstrlenW(text), tf, W, H, &tl)); MUST(IDWriteTextLayout_GetMetrics(tl, &m));
    ID2D1DeviceContext_BeginDraw(dc); ID2D1DeviceContext_Clear(dc, &white);
    ID2D1DeviceContext_DrawTextLayout(dc, o, tl, (ID2D1Brush *)br, D2D1_DRAW_TEXT_OPTIONS_ENABLE_COLOR_FONT);
    MUST(ID2D1DeviceContext_EndDraw(dc, NULL, NULL));
    ID3D11DeviceContext_CopyResource(c, (ID3D11Resource *)st, (ID3D11Resource *)t);
    MUST(ID3D11DeviceContext_Map(c, (ID3D11Resource *)st, 0, D3D11_MAP_READ, 0, &map));
    for (y = 0; y < H; y++) for (x = 0; x < W; x++)
    {
        BYTE *p = (BYTE *)map.pData + y * map.RowPitch + x * 4; int hi = max(p[0], max(p[1], p[2])), lo = min(p[0], min(p[1], p[2]));
        if (hi - lo > 60) color++; else if (hi < 100) dark++;
    }
    ID3D11DeviceContext_Unmap(c, (ID3D11Resource *)st, 0);
    printf("%s: %d coloured, %d dark pixels, width %.1f\n", what, color, dark, m.widthIncludingTrailingWhitespace);
    if (color < min_color || (!min_color && color) || m.widthIncludingTrailingWhitespace < min_width || m.widthIncludingTrailingWhitespace > max_width) { bad++; printf("FAIL %s\n", what); }
}
static int played, in_place;
static HRESULT WINAPI nothing(void) { return S_OK; }
static HRESULT WINAPI sink_bitmap(ID2D1CommandSink *iface, ID2D1Bitmap *b, const D2D1_RECT_F *r, float o, D2D1_INTERPOLATION_MODE m, const D2D1_RECT_F *s, const D2D1_MATRIX_4X4_F *p)
{ in_place += r->left == played && r->right == played + 2 && r->top == 10 && r->bottom == 20; played++; return S_OK; }
int main(void)
{
    ID2D1Factory1 *f; IDXGIDevice *xd; ID2D1Device *dd; IDXGISurface *sf; ID2D1Bitmap1 *target; D2D1_COLOR_F black = {0, 0, 0, 1};
    D3D11_TEXTURE2D_DESC td = {W, H, 1, 1, DXGI_FORMAT_B8G8R8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE};
    D2D1_BITMAP_PROPERTIES1 bp = {{DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED}, 96, 96, D2D1_BITMAP_OPTIONS_TARGET | D2D1_BITMAP_OPTIONS_CANNOT_DRAW};
    MUST(D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, D3D11_CREATE_DEVICE_BGRA_SUPPORT, NULL, 0, D3D11_SDK_VERSION, &d, NULL, &c));
    MUST(ID3D11Device_QueryInterface(d, &IID_IDXGIDevice, (void **)&xd)); MUST(D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED, &IID_ID2D1Factory1, NULL, (void **)&f));
    MUST(ID2D1Factory1_CreateDevice(f, xd, &dd)); MUST(ID2D1Device_CreateDeviceContext(dd, 0, &dc));
    MUST(ID3D11Device_CreateTexture2D(d, &td, NULL, &t)); td.Usage = D3D11_USAGE_STAGING; td.BindFlags = 0; td.CPUAccessFlags = D3D11_CPU_ACCESS_READ; MUST(ID3D11Device_CreateTexture2D(d, &td, NULL, &st));
    MUST(ID3D11Texture2D_QueryInterface(t, &IID_IDXGISurface, (void **)&sf)); MUST(ID2D1DeviceContext_CreateBitmapFromDxgiSurface(dc, sf, &bp, &target));
    ID2D1DeviceContext_SetTarget(dc, (ID2D1Image *)target); MUST(ID2D1DeviceContext_CreateSolidColorBrush(dc, &black, NULL, &br));
    MUST(DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED, &IID_IDWriteFactory, (IUnknown **)&dw));

    check("plain text", L"Noto Sans", L"12 abc", 32, 0, 80, 120);
    check("picture font", L"Noto Color Emoji", L"\xd83d\xde00", 32, 400, 30, 45);
    check("picture font, small", L"Noto Color Emoji", L"\xd83d\xde00", 14, 60, 12, 20);
    check("keycap", L"Noto Sans", L"1\xfe0f\x20e3", 32, 300, 30, 45);
    check("keycap in text", L"Noto Sans", L"12 1\xfe0f\x20e3 3", 32, 300, 105, 118);
    check("sequence in text", L"Noto Sans", L"abcdef \xd83d\xdc69\x200d\xd83d\xdcbb", 24, 200, 100, 130);
    {   /* XAML plays its recordings with Stream(): every picture of a long one must arrive at its place */
        ID2D1CommandList *cl; D2D1_RECT_F r; ID2D1Bitmap1 *red; int k; static void *table[64]; static struct { void **v; } sink = { table };
        static DWORD px[4]; D2D1_SIZE_U two = {2, 2}; D2D1_BITMAP_PROPERTIES1 rp = {{DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED}, 96, 96, 0};
        for (k = 0; k < 64; k++) table[k] = nothing;
        ((ID2D1CommandSinkVtbl *)table)->DrawBitmap = sink_bitmap;
        MUST(ID2D1DeviceContext_CreateBitmap(dc, two, px, 8, &rp, &red)); MUST(ID2D1DeviceContext_CreateCommandList(dc, &cl)); ID2D1DeviceContext_SetTarget(dc, (ID2D1Image *)cl);
        ID2D1DeviceContext_BeginDraw(dc);
        for (k = 0; k < 500; k++) { r.left = k; r.right = k + 2; r.top = 10; r.bottom = 20; ID2D1RenderTarget_DrawBitmap((ID2D1RenderTarget *)dc, (ID2D1Bitmap *)red, &r, 1, D2D1_BITMAP_INTERPOLATION_MODE_LINEAR, NULL); }
        ID2D1DeviceContext_SetTarget(dc, (ID2D1Image *)target); MUST(ID2D1DeviceContext_EndDraw(dc, NULL, NULL)); MUST(ID2D1CommandList_Close(cl));
        MUST(ID2D1CommandList_Stream(cl, (ID2D1CommandSink *)&sink)); printf("recorded pictures in place: %d of %d\n", in_place, played);
        if (played != 500 || in_place != 500) { bad++; puts("FAIL long recording"); }
    }
    check("lone digit", L"Noto Sans", L"1", 32, 0, 10, 25);
    {   /* XAML records the picture in a command list and asks for its size */
        ID2D1CommandList *cl; ID2D1DeviceContext4 *dc4; IDWriteFontCollection *co; IDWriteFontFamily *fa; IDWriteFont *fo; IDWriteFontFace *ff; BOOL ex; UINT32 ix, ch = 0x1f600; UINT16 g;
        DWRITE_GLYPH_RUN run = {0}; D2D1_POINT_2F o = {0, 0}; D2D1_RECT_F r = {0}; D2D1_MATRIX_3X2_F twice = {{{2, 0, 0, 2, 10, 0}}}, one = {{{1, 0, 0, 1, 0, 0}}};
        MUST(IDWriteFactory_GetSystemFontCollection(dw, &co, FALSE)); MUST(IDWriteFontCollection_FindFamilyName(co, L"Noto Color Emoji", &ix, &ex)); MUST(IDWriteFontCollection_GetFontFamily(co, ix, &fa));
        MUST(IDWriteFontFamily_GetFirstMatchingFont(fa, 400, 5, 0, &fo)); MUST(IDWriteFont_CreateFontFace(fo, &ff)); MUST(IDWriteFontFace_GetGlyphIndices(ff, &ch, 1, &g));
        run.fontFace = ff; run.fontEmSize = 20; run.glyphCount = 1; run.glyphIndices = &g;
        MUST(ID2D1DeviceContext_QueryInterface(dc, &IID_ID2D1DeviceContext4, (void **)&dc4)); MUST(ID2D1DeviceContext_CreateCommandList(dc, &cl)); ID2D1DeviceContext_SetTarget(dc, (ID2D1Image *)cl);
        ID2D1DeviceContext_BeginDraw(dc); ID2D1DeviceContext_SetTransform(dc, &twice);
        ID2D1DeviceContext4_DrawColorBitmapGlyphRun(dc4, DWRITE_GLYPH_IMAGE_FORMATS_PNG, o, &run, DWRITE_MEASURING_MODE_NATURAL, D2D1_COLOR_BITMAP_GLYPH_SNAP_OPTION_DEFAULT);
        ID2D1DeviceContext_SetTransform(dc, &one); ID2D1DeviceContext_SetTarget(dc, (ID2D1Image *)target); MUST(ID2D1DeviceContext_EndDraw(dc, NULL, NULL)); MUST(ID2D1CommandList_Close(cl));
        MUST(ID2D1DeviceContext_GetImageLocalBounds(dc, (ID2D1Image *)cl, &r));
        printf("recorded picture: %.1f,%.1f - %.1f,%.1f\n", r.left, r.top, r.right, r.bottom);
        if (r.left < 9 || r.left > 12 || r.right < 55 || r.right > 62 || r.top > -30 || r.bottom < 5) { bad++; puts("FAIL recorded picture"); }
    }
    printf("done, %d bad\n", bad); return bad;
}
