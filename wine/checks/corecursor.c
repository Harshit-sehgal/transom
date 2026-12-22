/* Windows.UI.Core.CoreCursor keeps the type and id it was made with */
#include <stdio.h>
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <roapi.h>
#include <winstring.h>
static const GUID iid = {0xf6359621,0xa79d,0x4ed3,{0x8c,0x32,0xa9,0xef,0x9d,0x6b,0x76,0xa4}};
typedef struct { void **v; } O; 
int main(void)
{
    HSTRING s; O *f = 0, *c = 0; UINT id = 0; int type = 0;
    RoInitialize( RO_INIT_MULTITHREADED );
    WindowsCreateString( L"Windows.UI.Core.CoreCursor", 26, &s );
    HRESULT hr = RoGetActivationFactory( s, &iid, (void **)&f );
    if (!hr) hr = ((HRESULT (WINAPI *)(O *,int,UINT,O **))f->v[6])( f, 3, 101, &c );
    if (hr) { printf( "FAILED hr %#lx\n", hr ); return 1; }
    ((HRESULT (WINAPI *)(O *,UINT *))c->v[6])( c, &id ); ((HRESULT (WINAPI *)(O *,int *))c->v[7])( c, &type );
    ULONG left = ((ULONG (WINAPI *)(O *))c->v[2])( c );
    int ok = id == 101 && type == 3 && !left;
    printf( ok ? "CHECK OK\n" : "FAILED id %u type %d left %lu\n", id, type, left );
    return !ok;
}
