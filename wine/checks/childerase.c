/* A child window with WS_EX_NOREDIRECTIONBITMAP has no pixels of its own: its class brush must not cover what the parent painted.
   WinUI 3's caption buttons (black brush) were a black box until the first composed frame. An ordinary child must still be erased. */
#include <stdio.h>
#include <windows.h>
#ifndef WS_EX_NOREDIRECTIONBITMAP
#define WS_EX_NOREDIRECTIONBITMAP 0x00200000
#endif
static void pump( void ) { MSG m; DWORD t = GetTickCount(); while (GetTickCount() - t < 700) { while (PeekMessageW( &m, 0, 0, 0, PM_REMOVE )) DispatchMessageW( &m ); Sleep( 10 ); } }
int main(void)
{
    WNDCLASSW p = { .lpfnWndProc = DefWindowProcW, .hbrBackground = GetStockObject( WHITE_BRUSH ), .lpszClassName = L"ce_parent" };
    WNDCLASSW c = { .lpfnWndProc = DefWindowProcW, .hbrBackground = GetStockObject( BLACK_BRUSH ), .lpszClassName = L"ce_child" };
    HWND top; HDC dc; COLORREF none, usual, bare; int bad;
    RegisterClassW( &p ); RegisterClassW( &c );
    top = CreateWindowExW( 0, L"ce_parent", L"", WS_POPUP | WS_VISIBLE, 100, 100, 300, 100, 0, 0, 0, 0 );
    CreateWindowExW( WS_EX_NOREDIRECTIONBITMAP, L"ce_child", L"", WS_CHILD | WS_VISIBLE, 0, 0, 100, 100, top, 0, 0, 0 );
    CreateWindowExW( 0, L"ce_child", L"", WS_CHILD | WS_VISIBLE, 100, 0, 100, 100, top, 0, 0, 0 );
    pump(); dc = GetDC( top );
    none = GetPixel( dc, 50, 50 ); usual = GetPixel( dc, 150, 50 ); bare = GetPixel( dc, 250, 50 );
    bad = none != 0xffffff || usual != 0 || bare != 0xffffff;
    printf( "%s without own pixels %06lx, ordinary child %06lx, parent %06lx\n", bad ? "FAILED" : "CHECK OK", none, usual, bare );
    return bad;
}
