/* Threads that ended must give their stack and thread block back.
 * Ways to end: 0 return, 1 ExitThread, 2 killed while waiting, 3 killed while running. */
#include <windows.h>
#include <stdio.h>

static volatile LONG started;

static DWORD WINAPI body( void *arg )
{
    InterlockedIncrement( &started );
    if (arg == (void *)1) ExitThread( 0 );
    if (arg == (void *)2) Sleep( INFINITE );
    if (arg == (void *)3) for (;;) ;
    return 0;
}

/* address space in use, in KB */
static SIZE_T used(void)
{
    MEMORY_BASIC_INFORMATION mbi;
    SIZE_T total = 0;
    char *p = NULL;

    while (VirtualQuery( p, &mbi, sizeof(mbi) ))
    {
        if (mbi.State != MEM_FREE) total += mbi.RegionSize;
        p = (char *)mbi.BaseAddress + mbi.RegionSize;
    }
    return total / 1024;
}

static void run( ULONG_PTR way, int count )
{
    while (count--)
    {
        LONG before = started;
        HANDLE h = CreateThread( NULL, 0, body, (void *)way, 0, NULL );
        while (started == before) Sleep( 0 );
        if (way >= 2) TerminateThread( h, 0 );
        WaitForSingleObject( h, INFINITE );
        CloseHandle( h );
    }
}

int main(void)
{
    static const char *names[] = { "return", "ExitThread", "killed waiting", "killed running" };
    int way, bad = 0;

    for (way = 0; way < 4; way++)
    {
        SIZE_T before, after;
        run( way, 10 );
        Sleep( 100 );
        before = used();
        run( way, 100 );
        Sleep( 100 );
        after = used();
        /* a few may still be on their way out */
        if (after > before + 10 * 1100) bad++;
        printf( "%s: %+ld KB after 100 threads\n", names[way], (long)(after - before) );
    }
    printf( "done, %d bad\n", bad );
    return bad;
}
