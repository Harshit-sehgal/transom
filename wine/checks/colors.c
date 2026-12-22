/* Windows.UI.Colors: first, last and the CSS/X11 clash colours. */
#include <stdio.h>
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <roapi.h>
#include <winstring.h>
#define WIDL_using_Windows_UI
#include <windows.ui.h>
int main(void)
{
    HSTRING s; IColorsStatics *c; Color v; int bad = 0;
    RoInitialize( RO_INIT_MULTITHREADED );
    WindowsCreateString( L"Windows.UI.Colors", 17, &s );
    HRESULT hr = RoGetActivationFactory( s, &IID_IColorsStatics, (void **)&c );
    if (hr) { printf( "FAILED hr %#lx\n", hr ); return 1; }
#define T( n, a, r, g, b ) IColorsStatics_get_##n( c, &v ); \
    if (v.A != a || v.R != r || v.G != g || v.B != b) { printf( "FAILED " #n " %d %d %d %d\n", v.A, v.R, v.G, v.B ); bad = 1; }
    T( AliceBlue, 255, 240, 248, 255 ) T( Gray, 255, 128, 128, 128 ) T( Green, 255, 0, 128, 0 )
    T( Transparent, 0, 255, 255, 255 ) T( YellowGreen, 255, 154, 205, 50 )
    if (!bad) puts( "CHECK OK" );
    return bad;
}
