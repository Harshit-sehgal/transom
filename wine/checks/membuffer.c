/* Windows.Foundation.MemoryBuffer: make, write, copy to and from an IBuffer, close. Dia aborts when the class is missing. */
#define COBJMACROS
#include <stdio.h>
#include <windows.h>
#include <roapi.h>
#include <winstring.h>
#ifndef RO_E_CLOSED
#define RO_E_CLOSED ((HRESULT)0x80000013)
#endif
static int bad, fired;
#define OK(c) do { if (!(c)) { bad++; printf( "FAIL line %d: %s\n", __LINE__, #c ); } } while (0)
#define V(o,n,...) ((HRESULT (WINAPI *)(void *, ##__VA_ARGS__))(*(void ***)(o))[n])
static const GUID fac = {0xfbc4dd2b,0x245b,0x11e4,{0xaf,0x98,0x68,0x94,0x23,0x26,0x0c,0xf8}};   /* IMemoryBufferFactory */
static const GUID clo = {0x30d5a829,0x7fa4,0x4026,{0x83,0xbb,0xd7,0x5b,0xae,0x4e,0xa9,0x9e}};   /* IClosable */
static const GUID acc = {0x5b0d3235,0x4dba,0x4d44,{0x86,0x5e,0x8f,0x1d,0x0e,0x4f,0xd0,0x4d}};   /* IMemoryBufferByteAccess */
static const GUID sta = {0xe901e65b,0xd716,0x475a,{0xa9,0x0a,0xaf,0x72,0x29,0xb1,0xe7,0x41}};   /* IBufferStatics */
static const GUID bac = {0x905a0fef,0xbc53,0x11df,{0x8c,0x49,0x00,0x1e,0x4f,0xc6,0x86,0xda}};   /* IBufferByteAccess */
static const GUID sbs = {0xdf0385db,0x672f,0x4a9d,{0x80,0x6e,0xc2,0x44,0x2f,0x34,0x3e,0x86}};   /* ISoftwareBitmapStatics */
static HRESULT WINAPI h_qi( void *i, REFIID r, void **o ) { *o = i; return S_OK; }
static ULONG WINAPI h_ref( void *i ) { return 2; }
static HRESULT WINAPI h_invoke( void *i, void *sender, void *args ) { if (sender && !args) fired++; return S_OK; }
static void *h_vtbl[] = { h_qi, h_ref, h_ref, h_invoke }, *handler = h_vtbl;
static void *get( const WCHAR *name, const GUID *iid )
{ HSTRING s; void *f = NULL; WindowsCreateString( name, wcslen( name ), &s ); HRESULT hr = RoGetActivationFactory( s, iid, &f ); if (hr) printf( "%ls %#lx\n", name, hr ); return f; }
static BYTE *bytes( void *mem, UINT32 *size, void **ref )
{ void *a; BYTE *p = NULL; OK( !V(mem,6,void**)( mem, ref ) ); OK( !IUnknown_QueryInterface( (IUnknown *)*ref, &acc, &a ) ); OK( !V(a,3,BYTE**,UINT32*)( a, &p, size ) ); IUnknown_Release( (IUnknown *)a ); return p; }
static void shut( void *o ) { void *c; OK( !IUnknown_QueryInterface( (IUnknown *)o, &clo, &c ) ); OK( !V(c,6)( c ) ); IUnknown_Release( (IUnknown *)c ); }
int main(void)
{
    void *f, *s, *m = NULL, *r, *r2, *b = NULL, *a, *over = NULL, *t, *pic = NULL; UINT32 n = 0, i; BYTE *p, *q; INT64 token = 0, token2 = 0; INT32 trust = 9; HSTRING name;
    RoInitialize( RO_INIT_MULTITHREADED );
    if (!(f = get( L"Windows.Foundation.MemoryBuffer", &fac ))) return 99;
    if (!(s = get( L"Windows.Storage.Streams.Buffer", &sta ))) return 98;
    OK( !V(f,6,UINT32,void**)( f, 100, &m ) ); if (!m) return 97;
    OK( !V(m,4,HSTRING*)( m, &name ) && !wcscmp( WindowsGetStringRawBuffer( name, NULL ), L"Windows.Foundation.MemoryBuffer" ) ); OK( !V(m,5,INT32*)( m, &trust ) && !trust );
    p = bytes( m, &n, &r ); OK( p && n == 100 ); for (i = 0; i < n; i++) OK( !p[i] ); for (i = 0; i < n; i++) p[i] = i;
    OK( !V(r,6,UINT32*)( r, &n ) && n == 100 );
    OK( !V(s,6,void*,void**)( s, m, &b ) ); OK( !V(b,7,UINT32*)( b, &n ) && n == 100 );                /* a copy */
    OK( !IUnknown_QueryInterface( (IUnknown *)b, &bac, &a ) ); OK( !V(a,3,BYTE**)( a, &q ) ); OK( q != p && !memcmp( p, q, 100 ) );
    OK( !V(b,4,HSTRING*)( b, &name ) && !wcscmp( WindowsGetStringRawBuffer( name, NULL ), L"Windows.Storage.Streams.Buffer" ) ); trust = 9; OK( !V(b,5,INT32*)( b, &trust ) && !trust );
    if ((t = get( L"Windows.Graphics.Imaging.SoftwareBitmap", &sbs )))                                  /* and on to a picture, 5 x 5 BGRA */
    {   OK( !V(t,9,void*,int,INT32,INT32,void**)( t, b, 87, 5, 5, &pic ) ); if (pic) { OK( !V(pic,8,INT32*)( pic, &trust ) && trust == 5 ); IUnknown_Release( (IUnknown *)pic ); } } else bad++;
    OK( !V(s,7,void*,void**)( s, b, &over ) ); OK( bytes( over, &n, &r2 ) == q && n == 100 );           /* the same memory */
    OK( !V(r,7,void*,INT64*)( r, &handler, &token ) && token ); OK( !V(r,7,void*,INT64*)( r, &handler, &token2 ) && token2 != token ); OK( !V(r,8,INT64)( r, token2 ) );
    shut( m ); OK( V(m,6,void**)( m, &a ) == RO_E_CLOSED ); OK( p[5] == 5 && !fired );                  /* an open reference keeps the memory */
    shut( r ); shut( r ); OK( fired == 1 ); OK( !V(r,6,UINT32*)( r, &n ) && !n );
    OK( V(f,6,UINT32,void**)( f, 0x80000000, &a ) == E_INVALIDARG );
    IUnknown_Release( (IUnknown *)b ); IUnknown_Release( (IUnknown *)over ); OK( q[7] == 7 ); IUnknown_Release( (IUnknown *)r2 );
    OK( !IUnknown_Release( (IUnknown *)r ) ); OK( !IUnknown_Release( (IUnknown *)m ) );
    printf( bad ? "CHECK FAILED\n" : "CHECK OK\n" ); return bad;
}
