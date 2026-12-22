/* freeze: a window that stops answering after 3 s: the main thread waits for a lock that another thread holds */
#include <windows.h>
static CRITICAL_SECTION cs;
static DWORD WINAPI holder_of_lock( void *a ) { EnterCriticalSection( &cs ); Sleep( 60000 ); ExitProcess( 0 ); }
static void __attribute__((noinline)) stuck_here( void ) { EnterCriticalSection( &cs ); }
int main( void )
{
    MSG m; DWORD t = GetTickCount(); InitializeCriticalSection( &cs );
    CreateWindowExW( 0, L"Static", L"freeze", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 50, 50, 300, 200, 0, 0, 0, 0 );
    while (GetTickCount() - t < 3000) { while (PeekMessageW( &m, 0, 0, 0, PM_REMOVE )) DispatchMessageW( &m ); Sleep( 10 ); }
    CreateThread( 0, 0, holder_of_lock, 0, 0, 0 ); Sleep( 200 ); stuck_here(); return 0;
}
