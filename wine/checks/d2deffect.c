/* A custom Direct2D effect whose factory returns an IUnknown that is a different pointer from its
 * ID2D1EffectImpl, with no inputs. Windows asks the returned object for ID2D1EffectImpl. */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <stdio.h>
#include <d3d11.h>
#include <d2d1_1.h>
#include <d2d1effectauthor.h>

DEFINE_GUID(CLSID_Mine, 0x11223344,0x5566,0x7788,0x99,0xaa,0xbb,0xcc,0xdd,0xee,0xff,0x01);
static int refs, inits, wrong, bad;
static struct obj { ID2D1EffectImpl impl; IUnknown unk; } obj;

static HRESULT WINAPI qi(void *i, REFIID iid, void **out)
{
    if (IsEqualGUID(iid, &IID_ID2D1EffectImpl)) *out = &obj.impl;
    else if (IsEqualGUID(iid, &IID_IUnknown)) *out = &obj.unk;
    else { *out = NULL; return E_NOINTERFACE; }
    refs++; return S_OK;
}
static ULONG WINAPI addref(void *i) { return ++refs; }
static ULONG WINAPI release(void *i) { return --refs; }
static HRESULT WINAPI init(ID2D1EffectImpl *i, ID2D1EffectContext *c, ID2D1TransformGraph *g) { inits++; return S_OK; }
static HRESULT WINAPI prepare(ID2D1EffectImpl *i, D2D1_CHANGE_TYPE t) { return S_OK; }
static HRESULT WINAPI setgraph(ID2D1EffectImpl *i, ID2D1TransformGraph *g) { return E_NOTIMPL; }
static HRESULT WINAPI notmine(void *i, void *a, void *b) { wrong++; return S_OK; }
static const ID2D1EffectImplVtbl implv = { (void *)qi, (void *)addref, (void *)release, init, prepare, setgraph };
static void *unkv[] = { qi, addref, release, notmine, notmine, notmine };
static HRESULT CALLBACK factory(IUnknown **out) { refs++; *out = &obj.unk; return S_OK; }

#define OK(c, ...) do { if (!(c)) { printf("FAIL " __VA_ARGS__); puts(""); bad = 1; } } while (0)
/* mingw has no C version of ID2D1Effect: 2 = Release, 17 = GetInputCount */
#define CALL(o, n) (*(ULONG (WINAPI ***)(void *))(o))[n](o)
#define MUST(x) do { HRESULT h = (x); if (FAILED(h)) { printf("FAIL %s %#lx\n", #x, h); return 1; } } while (0)

int main(void)
{
    static const WCHAR xml[] = L"<?xml version='1.0'?><Effect>"
        L"<Property name='DisplayName' type='string' value='Mine'/><Property name='Author' type='string' value=''/>"
        L"<Property name='Category' type='string' value=''/><Property name='Description' type='string' value=''/>"
        L"<Inputs/></Effect>";
    ID3D11Device *d3d; IDXGIDevice *dxgi; ID2D1Factory1 *f; ID2D1Device *dev; ID2D1DeviceContext *ctx; ID2D1Effect *e;
    ULONG left;

    setbuf(stdout, NULL);
    obj.impl.lpVtbl = (void *)&implv; obj.unk.lpVtbl = (void *)unkv;
    MUST(D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, D3D11_CREATE_DEVICE_BGRA_SUPPORT, NULL, 0, D3D11_SDK_VERSION, &d3d, NULL, NULL));
    MUST(ID3D11Device_QueryInterface(d3d, &IID_IDXGIDevice, (void **)&dxgi));
    MUST(D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED, &IID_ID2D1Factory1, NULL, (void **)&f));
    MUST(ID2D1Factory1_CreateDevice(f, dxgi, &dev));
    MUST(ID2D1Device_CreateDeviceContext(dev, D2D1_DEVICE_CONTEXT_OPTIONS_NONE, &ctx));
    MUST(ID2D1Factory1_RegisterEffectFromString(f, &CLSID_Mine, xml, NULL, 0, factory));
    MUST(ID2D1DeviceContext_CreateEffect(ctx, &CLSID_Mine, &e));
    OK(inits == 1, "Initialize calls %d, want 1", inits);
    OK(!wrong, "%d calls on the plain IUnknown", wrong);
    OK(CALL(e, 17) == 0, "inputs %u, want 0", CALL(e, 17));
    left = CALL(e, 2);
    OK(left == 0, "effect refs left %lu", left);
    OK(refs == 0, "impl refs left %d", refs);
    printf("%s\n", bad ? "FAIL" : "PASS");
    return bad;
}
