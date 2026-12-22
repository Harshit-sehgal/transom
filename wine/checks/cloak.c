/* a cloaked window is still "visible" but the mouse goes to what is behind it */
#include <stdio.h>
#include <windows.h>
#include <dwmapi.h>
int main(void)
{
    HWND p = CreateWindowExW( 0, L"Static", L"p", WS_POPUP|WS_VISIBLE, 100, 100, 200, 200, 0, 0, 0, 0 );
    HWND a = CreateWindowExW( 0, L"Button", L"a", WS_CHILD|WS_VISIBLE, 0, 0, 200, 200, p, 0, 0, 0 );
    HWND k = CreateWindowExW( 0, L"Button", L"k", WS_CHILD|WS_VISIBLE, 0, 0, 200, 200, a, 0, 0, 0 );
    HWND b = CreateWindowExW( 0, L"Button", L"b", WS_CHILD|WS_VISIBLE, 0, 0, 200, 200, p, 0, 0, 0 );
    POINT pt = { 150, 150 }; BOOL on = TRUE; DWORD c = 9; int bad = 0;
#define T( x ) if (!(x)) { printf( "FAILED line %d\n", __LINE__ ); bad++; }
    SetWindowPos( p, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE|SWP_NOSIZE );
    SetWindowPos( a, HWND_TOP, 0, 0, 0, 0, SWP_NOMOVE|SWP_NOSIZE );
    T( WindowFromPoint( pt ) == k );
    T( !DwmGetWindowAttribute( a, DWMWA_CLOAKED, &c, 4 ) && !c );
    T( !DwmSetWindowAttribute( a, DWMWA_CLOAK, &on, 4 ) );
    T( IsWindowVisible( a ) ); T( WindowFromPoint( pt ) == b );
    T( !DwmGetWindowAttribute( a, DWMWA_CLOAKED, &c, 4 ) && c == DWM_CLOAKED_APP );
    T( !DwmGetWindowAttribute( k, DWMWA_CLOAKED, &c, 4 ) && c == DWM_CLOAKED_INHERITED );
    on = FALSE; T( !DwmSetWindowAttribute( a, DWMWA_CLOAK, &on, 4 ) ); T( WindowFromPoint( pt ) == k );
    T( DwmSetWindowAttribute( GetDesktopWindow(), DWMWA_CLOAK, &on, 4 ) == E_ACCESSDENIED );
    if (!bad) puts( "CHECK OK" );
    return bad;
}
