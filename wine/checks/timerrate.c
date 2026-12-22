/* Window timers follow the 15.6 ms system clock on Windows: the shortest one ticks about 64 times a second, never 100. */
#include <windows.h>
#include <stdio.h>
static int count( UINT elapse )
{
    DWORD end = GetTickCount() + 3000; int n = 0; MSG msg;
    UINT_PTR id = SetTimer( NULL, 0, elapse, NULL );
    while ((int)(end - GetTickCount()) > 0 && GetMessageW( &msg, NULL, 0, 0 )) if (msg.message == WM_TIMER) n++;
    KillTimer( NULL, id );
    return n / 3;
}
int main(void)
{
    int fast = count( 1 ), ten = count( 10 ), twenty = count( 20 ), hundred = count( 100 ), bad;
    bad = fast < 50 || fast > 66 || ten < 50 || ten > 66 || twenty < 30 || twenty > 51 || hundred < 8 || hundred > 10;
    printf( "done, %d bad: 1 ms %d, 10 ms %d, 20 ms %d, 100 ms %d a second\n", bad, fast, ten, twenty, hundred );
    return bad;
}
