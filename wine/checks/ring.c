/* The border of a XAML element with round corners: a rounded shape minus a smaller one, filled into an alpha texture that
 * is then stretched as nine parts. A hole that is filled up shows as a thick black frame. */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <stdio.h>
#include <math.h>
#include <d3d11.h>
#include <d2d1_1.h>
#define MUST(x) do { HRESULT h_ = (x); if (FAILED(h_)) { printf("FAIL %s %#lx\n", #x, h_); return 1; } } while (0)
static ID2D1Factory1 *f; enum { N = 64 };
static ID2D1PathGeometry *rounded(float a, float b, float r)
{
    ID2D1PathGeometry *g; ID2D1GeometrySink *s; float m = b - r, n = a + r; D2D1_ARC_SEGMENT arc = {{0,0},{r,r},0,D2D1_SWEEP_DIRECTION_CLOCKWISE,D2D1_ARC_SIZE_SMALL};
    ID2D1Factory_CreatePathGeometry((ID2D1Factory*)f, &g); ID2D1PathGeometry_Open(g, &s);
    ID2D1GeometrySink_BeginFigure(s, ((D2D1_POINT_2F){m,a}), D2D1_FIGURE_BEGIN_FILLED);
    arc.point = (D2D1_POINT_2F){b,n}; ID2D1GeometrySink_AddArc(s,&arc); ID2D1GeometrySink_AddLine(s,((D2D1_POINT_2F){b,m}));
    arc.point = (D2D1_POINT_2F){m,b}; ID2D1GeometrySink_AddArc(s,&arc); ID2D1GeometrySink_AddLine(s,((D2D1_POINT_2F){n,b}));
    arc.point = (D2D1_POINT_2F){a,m}; ID2D1GeometrySink_AddArc(s,&arc); ID2D1GeometrySink_AddLine(s,((D2D1_POINT_2F){a,n}));
    arc.point = (D2D1_POINT_2F){n,a}; ID2D1GeometrySink_AddArc(s,&arc);
    ID2D1GeometrySink_EndFigure(s, D2D1_FIGURE_END_CLOSED); ID2D1GeometrySink_Close(s); ID2D1GeometrySink_Release(s); return g;
}
static float part(float x, float y, float a, float b, float r) /* is the point in the rounded square */
{
    float cx = x < a + r ? a + r : x > b - r ? b - r : x, cy = y < a + r ? a + r : y > b - r ? b - r : y;
    return x >= a && x <= b && y >= a && y <= b && hypotf(x - cx, y - cy) <= r;
}
int main(void)
{
    ID3D11Device *d; ID3D11DeviceContext *c; IDXGIDevice *xd; ID2D1Device *dd; ID2D1DeviceContext *dc; ID3D11Texture2D *t, *st; IDXGISurface *sf; ID2D1Bitmap1 *bm; ID2D1SolidColorBrush *br;
    D3D11_TEXTURE2D_DESC td = {N,N,1,1,DXGI_FORMAT_A8_UNORM,{1,0},D3D11_USAGE_DEFAULT,D3D11_BIND_RENDER_TARGET|D3D11_BIND_SHADER_RESOURCE}; D3D11_MAPPED_SUBRESOURCE map; float clear[4] = {0}; D2D1_COLOR_F black = {0,0,0,1};
    D2D1_BITMAP_PROPERTIES1 bp = {{DXGI_FORMAT_A8_UNORM,D2D1_ALPHA_MODE_PREMULTIPLIED},96,96,D2D1_BITMAP_OPTIONS_TARGET}; int bad = 0, rr, w, x, y, i, j;
    MUST(D3D11CreateDevice(NULL,D3D_DRIVER_TYPE_HARDWARE,NULL,D3D11_CREATE_DEVICE_BGRA_SUPPORT,NULL,0,D3D11_SDK_VERSION,&d,NULL,&c));
    MUST(ID3D11Device_QueryInterface(d,&IID_IDXGIDevice,(void**)&xd)); MUST(D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED,&IID_ID2D1Factory1,NULL,(void**)&f));
    MUST(ID2D1Factory1_CreateDevice(f,xd,&dd)); MUST(ID2D1Device_CreateDeviceContext(dd,0,&dc));
    MUST(ID3D11Device_CreateTexture2D(d,&td,NULL,&t)); td.Usage = D3D11_USAGE_STAGING; td.BindFlags = 0; td.CPUAccessFlags = D3D11_CPU_ACCESS_READ; MUST(ID3D11Device_CreateTexture2D(d,&td,NULL,&st));
    MUST(ID3D11Texture2D_QueryInterface(t,&IID_IDXGISurface,(void**)&sf)); MUST(ID2D1DeviceContext_CreateBitmapFromDxgiSurface(dc,sf,&bp,&bm)); ID2D1DeviceContext_SetTarget(dc,(void*)bm);
    MUST(ID2D1RenderTarget_CreateSolidColorBrush((ID2D1RenderTarget*)dc,&black,NULL,&br));
    for (w = 1; w <= 3; w++) for (rr = 4; rr <= 30; rr++)
    {
        float r = rr * .5f, size = ceilf(2 * (r + w)) + 1, worst = 0; ID2D1PathGeometry *o = rounded(0,size,r + w * .5f), *n = rounded(w,size - w,r - w * .5f > .5f ? r - w * .5f : .5f), *g; ID2D1GeometrySink *s; D2D1_MATRIX_3X2_F m = {{{1,0,0,1,0,0}}}; float ri = r - w * .5f > .5f ? r - w * .5f : .5f;
        ID2D1Factory_CreatePathGeometry((ID2D1Factory*)f,&g); ID2D1PathGeometry_Open(g,&s);
        MUST(((HRESULT (WINAPI *)(void*,void*,int,const void*,float,void*))o->lpVtbl->Base.CombineWithGeometry)(o,n,D2D1_COMBINE_MODE_EXCLUDE,&m,.25f,s)); MUST(ID2D1GeometrySink_Close(s));
        ID2D1RenderTarget_BeginDraw((ID2D1RenderTarget*)dc); ID2D1RenderTarget_Clear((ID2D1RenderTarget*)dc,(D2D1_COLOR_F*)clear); ID2D1RenderTarget_FillGeometry((ID2D1RenderTarget*)dc,(ID2D1Geometry*)g,(ID2D1Brush*)br,NULL);
        MUST(ID2D1RenderTarget_EndDraw((ID2D1RenderTarget*)dc,NULL,NULL));
        ID3D11DeviceContext_CopyResource(c,(ID3D11Resource*)st,(ID3D11Resource*)t); MUST(ID3D11DeviceContext_Map(c,(ID3D11Resource*)st,0,D3D11_MAP_READ,0,&map));
        for (y = 0; y < N; y++) for (x = 0; x < N; x++)
        {
            float want = 0, got = ((BYTE*)map.pData)[y * map.RowPitch + x] / 255.f;
            for (i = 0; i < 8; i++) for (j = 0; j < 8; j++) { float px = x + (i + .5f) / 8, py = y + (j + .5f) / 8; want += (part(px,py,0,size,r + w * .5f) && !part(px,py,w,size - w,ri)) / 64.f; }
            if (fabsf(want - got) > worst) worst = fabsf(want - got);
        }
        if (worst > .7f) { bad++; printf("FAIL radius %.1f border %d: worst pixel is off by %.2f\n",r,w,worst); if (bad == 1) for (y = 0; y < size; y++) { for (x = 0; x < size; x++) printf("%02x ",((BYTE*)map.pData)[y * map.RowPitch + x]); puts(""); } }
        ID3D11DeviceContext_Unmap(c,(ID3D11Resource*)st,0);
    }
    printf("done, %d bad of 81\n",bad); return bad;
}
