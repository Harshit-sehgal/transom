/* Many threads that start and kill others at the same time must neither crash nor hang.
 * A victim is killed only once it runs: before that it may hold the loader lock, on Windows too. */
#include <windows.h>
#include <stdio.h>
static DWORD WINAPI victim( void *arg )
{
    char *volatile p;
    SetEvent( ((HANDLE *)arg)[0] );
    /* allocate and free, so that some get killed inside a system call */
    for (;;)
    {
        p = VirtualAlloc( NULL, 65536, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE );
        if (p) { p[0] = 1; VirtualFree( p, 0, MEM_RELEASE ); }
        if (((HANDLE *)arg)[1]) Sleep( 0 );
    }
    return 0;
}
static DWORD WINAPI killer( void *arg )
{
    HANDLE args[2] = { CreateEventW( NULL, FALSE, FALSE, NULL ) };
    int i;
    for (i = 0; i < 400; i++)
    {
        HANDLE h;
        args[1] = (HANDLE)(ULONG_PTR)(i & 1);
        if (!(h = CreateThread( NULL, 0, victim, args, 0, NULL ))) return 1;
        if (WaitForSingleObject( args[0], 20000 )) return 2;
        if (i % 3) Sleep( i % 3 - 1 );
        TerminateThread( h, 0 );
        if (WaitForSingleObject( h, 20000 )) return 1;
        CloseHandle( h );
    }
    return 0;
}
int main(void)
{
    HANDLE h[8];
    DWORD i, code, bad = 0;
    for (i = 0; i < 8; i++) h[i] = CreateThread( NULL, 0, killer, NULL, 0, NULL );
    if (WaitForMultipleObjects( 8, h, TRUE, 60000 )) { printf( "hung\n" ); return 1; }
    for (i = 0; i < 8; i++) { GetExitCodeThread( h[i], &code ); bad += code; }
    printf( "done, %lu bad\n", bad );
    return bad;
}
