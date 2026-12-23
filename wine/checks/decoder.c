/* BitmapDecoder and BitmapTransform: sizes, pixels, scaling, flipping, rotating, cutting out, the orientation in a file, damaged files.
 * Build with: -lole32 -lshcore -lruntimeobject */
#define COBJMACROS
#include <stdio.h>
#include <windows.h>
#include <roapi.h>
#include <winstring.h>
static int bad;
#define OK(c) do { if (!(c)) { bad++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)
#define V(o,n,...) ((HRESULT (WINAPI *)(void *, ##__VA_ARGS__))(*(void ***)(o))[n])
static const GUID decoders = {0x438ccb26,0xbcef,0x4e95,{0xba,0xd6,0x23,0xa8,0x22,0xe5,0x8d,0x01}};
static const GUID transforms = {0xae755344,0xe268,0x4d35,{0xad,0xcf,0xe9,0x95,0xd3,0x1a,0x8d,0x34}};
static const GUID frames = {0x72a49a1c,0x8081,0x438d,{0x91,0xbc,0x94,0xec,0xfc,0x81,0x85,0xc6}};
static const GUID bitmaps = {0xfe287c9a,0x420c,0x4963,{0x87,0xad,0x69,0x14,0x36,0xe0,0x83,0x83}};
static const GUID streams = {0x905a0fe1,0xbc53,0x11df,{0x8c,0x49,0x00,0x1e,0x4f,0xc6,0x86,0xda}};
static const GUID activations = {0x00000035,0x0000,0x0000,{0xc0,0x00,0x00,0x00,0x00,0x00,0x00,0x46}};
static const GUID infos = {0x00000036,0x0000,0x0000,{0xc0,0x00,0x00,0x00,0x00,0x00,0x00,0x46}};
HRESULT WINAPI CreateStreamOverRandomAccessStream(IUnknown *, REFIID, void **);
static const GUID istream = {0x0000000c,0x0000,0x0000,{0xc0,0x00,0x00,0x00,0x00,0x00,0x00,0x46}};

/* 3 x 2 pixels, blue of the top line 1 2 3, of the bottom line 4 5 6 */
static BYTE bmp[] = { 'B','M',78,0,0,0,0,0,0,0,54,0,0,0, 40,0,0,0,3,0,0,0,2,0,0,0,1,0,24,0,0,0,0,0,24,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    4,0,0,5,0,0,6,0,0,0,0,0, 1,0,0,2,0,0,3,0,0,0,0,0 };
/* the same in grey, in a TIFF that says: turn me by 90 degrees */
#define TAG(n,t,v) n&255,n>>8,t,0,1,0,0,0,v,0,0,0
static BYTE tiff[] = { 'I','I',42,0,8,0,0,0, 10,0, TAG(256,3,3),TAG(257,3,2),TAG(258,3,8),TAG(259,3,1),TAG(262,3,1),TAG(273,4,134),
    TAG(274,3,6),TAG(277,3,1),TAG(278,3,2),TAG(279,4,6), 0,0,0,0, 1,2,3,4,5,6 };

static void *result(void *op, HRESULT want)
{
    void *info, *res = 0; int status = -1; HRESULT hr;
    OK(op != 0); if (!op) return 0;
    OK(!IUnknown_QueryInterface((IUnknown *)op, &infos, &info)); OK(!V(info,7,int *)(info, &status) && status == (want ? 3 : 1));
    IUnknown_Release((IUnknown *)info);
    hr = V(op,8,void **)(op, &res); OK(want ? FAILED(hr) && !res : !hr && res);
    IUnknown_Release((IUnknown *)op); return res;
}
static void *open_picture(void *statics, void *data, UINT size, HRESULT want)
{
    IStream *file = 0; IInspectable *memory = 0; void *stream = 0, *op = 0; HSTRING s; LARGE_INTEGER start = {{0}};
    WindowsCreateString(L"Windows.Storage.Streams.InMemoryRandomAccessStream", 50, &s); OK(!RoActivateInstance(s, &memory)); if (!memory) return 0;
    OK(!IUnknown_QueryInterface((IUnknown *)memory, &streams, &stream)); IUnknown_Release((IUnknown *)memory);
    OK(!CreateStreamOverRandomAccessStream(stream, &istream, (void **)&file)); if (!file) return 0;
    OK(!IStream_Write(file, data, size, 0)); OK(!IStream_Seek(file, start, 0, 0)); IStream_Release(file);
    OK(!V(statics,14,void *,void **)(statics, stream, &op)); IUnknown_Release((IUnknown *)stream); return result(op, want);
}
/* the blue of the pixels, as text */
static const char *pixels(void *frame, void *transform, int exif)
{
    static char text[100]; void *op = 0, *data; UINT32 size = 0, i; BYTE *p = 0, *again = 0; int n = 0; HRESULT hr;
    hr = V(frame,17,int,int,void *,int,int,void **)(frame, 87, 1, transform, exif, 0, &op); OK(!hr); text[0] = 0;
    if (hr || !(data = result(op, 0))) return text;
    OK(!V(data,6,UINT32 *,BYTE **)(data, &size, &p)); OK(FAILED(V(data,6,UINT32 *,BYTE **)(data, &i, &again)) && !again);
    IUnknown_Release((IUnknown *)data); if (!p) { return text; }
    for (i = 0; i < size && n < 90; i += 4) n += sprintf(text + n, "%d", p[i]);
    return text;
}
#define SAME(a,b) do { const char *r_ = a; if (strcmp(r_, b)) { bad++; printf("FAIL line %d: %s, not %s\n", __LINE__, r_, b); } } while (0)

int main(void)
{
    HSTRING s; void *statics = 0, *factory = 0, *transform, *decoder, *frame, *soft, *bitmap, *op = 0; UINT32 n = 0; int v; double dpi;
    struct { UINT32 x, y, w, h; } bounds = {1,0,2,1}, none = {0,0,0,0}, large = {2,0,2,1};
    RoInitialize(RO_INIT_MULTITHREADED);
    WindowsCreateString(L"Windows.Graphics.Imaging.BitmapDecoder", 38, &s); OK(!RoGetActivationFactory(s, &decoders, &statics));
    WindowsCreateString(L"Windows.Graphics.Imaging.BitmapTransform", 40, &s); OK(!RoGetActivationFactory(s, &activations, &factory));
    if (!statics || !factory) { printf("CHECK FAILED\n"); return 99; }
    OK(!V(factory,6,void **)(factory, &op)); OK(!IUnknown_QueryInterface((IUnknown *)op, &transforms, &transform));

    decoder = open_picture(statics, bmp, sizeof(bmp), 0); if (!decoder) { printf("CHECK FAILED\n"); return 98; }
    OK(!V(decoder,8,UINT32 *)(decoder, &n) && n == 1);
    OK(!IUnknown_QueryInterface((IUnknown *)decoder, &frames, &frame));
    OK(!V(frame,8,int *)(frame, &v) && v == 87); OK(!V(frame,9,int *)(frame, &v) && v == 2); OK(!V(frame,10,double *)(frame, &dpi));
    OK(!V(frame,12,UINT32 *)(frame, &n) && n == 3); OK(!V(frame,13,UINT32 *)(frame, &n) && n == 2);
    SAME(pixels(frame, 0, 0), "123456");
    V(transform,13,int)(transform, 1); SAME(pixels(frame, transform, 0), "321654");
    V(transform,13,int)(transform, 2); SAME(pixels(frame, transform, 0), "456123");
    V(transform,13,int)(transform, 0);
    V(transform,15,int)(transform, 1); SAME(pixels(frame, transform, 0), "415263");
    V(transform,15,int)(transform, 3); SAME(pixels(frame, transform, 0), "362514");
    V(transform,15,int)(transform, 0);
    V(transform,17,__typeof__(bounds))(transform, bounds); SAME(pixels(frame, transform, 0), "23");
    V(transform,17,__typeof__(bounds))(transform, *(__typeof__(bounds) *)&large);
    OK(!V(frame,17,int,int,void *,int,int,void **)(frame, 87, 1, transform, 0, 0, &op)); result(op, E_INVALIDARG);
    V(transform,17,__typeof__(bounds))(transform, *(__typeof__(bounds) *)&none);
    V(transform,7,UINT32)(transform, 6); V(transform,9,UINT32)(transform, 2); SAME(pixels(frame, transform, 0), "112233445566");
    OK(!IUnknown_QueryInterface((IUnknown *)frame, &bitmaps, &soft));
    OK(!V(soft,8,int,int,void *,int,int,void **)(soft, 87, 0, transform, 0, 0, &op)); bitmap = result(op, 0);
    if (bitmap) { OK(!V(bitmap,8,INT32 *)(bitmap, &v) && v == 6); IUnknown_Release((IUnknown *)bitmap); }
    OK(!V(soft,6,void **)(soft, &op)); bitmap = result(op, 0);
    if (bitmap) { OK(!V(bitmap,8,INT32 *)(bitmap, &v) && v == 3); IUnknown_Release((IUnknown *)bitmap); }
    IUnknown_Release((IUnknown *)soft); IUnknown_Release((IUnknown *)frame);
    OK(!V(decoder,10,UINT32,void **)(decoder, 0, &op)); if ((frame = result(op, 0))) { SAME(pixels(frame, 0, 0), "123456"); IUnknown_Release((IUnknown *)frame); }
    OK(!V(decoder,10,UINT32,void **)(decoder, 7, &op)); result(op, E_FAIL);
    IUnknown_Release((IUnknown *)decoder);

    if ((decoder = open_picture(statics, tiff, sizeof(tiff), 0)))
    {
        OK(!IUnknown_QueryInterface((IUnknown *)decoder, &frames, &frame));
        OK(!V(frame,8,int *)(frame, &v) && v == 62);
        OK(!V(frame,12,UINT32 *)(frame, &n) && n == 3); OK(!V(frame,14,UINT32 *)(frame, &n) && n == 2); OK(!V(frame,15,UINT32 *)(frame, &n) && n == 3);
        SAME(pixels(frame, 0, 0), "123456"); SAME(pixels(frame, 0, 1), "415263");
        IUnknown_Release((IUnknown *)frame); IUnknown_Release((IUnknown *)decoder);
    }
    open_picture(statics, "no picture at all", 17, E_FAIL); bmp[18] = 0xff; bmp[21] = 0x7f; decoder = open_picture(statics, bmp, sizeof(bmp), 0);
    if (decoder) { OK(!V(decoder,8,UINT32 *)(decoder, &n)); OK(!IUnknown_QueryInterface((IUnknown *)decoder, &frames, &frame));
        OK(!V(frame,17,int,int,void *,int,int,void **)(frame, 87, 1, 0, 0, 0, &op)); result(op, E_FAIL); }
    printf(bad ? "CHECK FAILED\n" : "CHECK OK\n"); return bad;
}
