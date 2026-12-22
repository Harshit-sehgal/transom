/* hangwatch: when a window stops answering, write the windows and what every thread is doing to C:\hang-DATE.txt.
   Started next to an app by winapp when app.json has "hangwatch": true. Ends with the last window it has seen. */
#include <stdio.h>
#include <windows.h>
static HWND hung; static int seen; static FILE *out;
static const WCHAR *cls( HWND w ) { static WCHAR c[80]; c[0] = 0; GetClassNameW( w, c, 80 ); return c; }
static BOOL CALLBACK test( HWND w, LPARAM l )
{
    DWORD_PTR r; DWORD pid;
    GetWindowThreadProcessId( w, &pid );
    if (!IsWindowVisible( w ) || pid == GetCurrentProcessId() || !wcscmp( cls( w ), L"Shell_TrayWnd" )) return TRUE;
    seen = 1;
    if (SendMessageTimeoutW( w, WM_NULL, 0, 0, SMTO_NORMAL, 4000, &r ) || GetLastError() != ERROR_TIMEOUT) return TRUE;
    hung = w; return FALSE;
}
static BOOL CALLBACK show( HWND w, LPARAM depth )
{
    DWORD pid, tid = GetWindowThreadProcessId( w, &pid ); RECT r; HWND c;
    GetWindowRect( w, &r );   /* no titles: they can hold private text */
    fprintf( out, "%*s%p %04lx/%04lx %ls style %08lx ex %08lx owner %p %s%s(%ld,%ld) %ldx%ld\n", (int)depth * 2, "", w, pid, tid, cls( w ), GetWindowLongW( w, GWL_STYLE ),
             GetWindowLongW( w, GWL_EXSTYLE ), GetWindow( w, GW_OWNER ), IsWindowVisible( w ) ? "visible " : "", IsWindowEnabled( w ) ? "" : "disabled ", r.left, r.top, r.right - r.left, r.bottom - r.top );
    for (c = GetWindow( w, GW_CHILD ); c; c = GetWindow( c, GW_HWNDNEXT )) show( c, depth + 1 );
    return TRUE;
}
static void stacks( const char *name, DWORD pid )
{
    SECURITY_ATTRIBUTES sa = { sizeof(sa), NULL, TRUE }; STARTUPINFOA si = { sizeof(si) }; PROCESS_INFORMATION pi; HANDLE in, o; DWORD n; char b[99];
    in = CreateFileA( "C:\\hangwatch.cmd", GENERIC_READ | GENERIC_WRITE, 3, &sa, CREATE_ALWAYS, 0, 0 );
    n = sprintf( b, "attach 0x%lx\nbt all\ndetach\nquit\n", pid ); WriteFile( in, b, n, &n, NULL ); CloseHandle( in );
    o = CreateFileA( name, FILE_APPEND_DATA, 3, &sa, OPEN_ALWAYS, 0, 0 );
    si.dwFlags = STARTF_USESTDHANDLES; si.hStdOutput = si.hStdError = o; si.hStdInput = NULL;
    if (CreateProcessA( NULL, (char[]){ "winedbg --file C:\\hangwatch.cmd" }, NULL, NULL, TRUE, CREATE_NO_WINDOW, NULL, NULL, &si, &pi ))
    { if (WaitForSingleObject( pi.hProcess, 90000 )) TerminateProcess( pi.hProcess, 1 ); CloseHandle( pi.hProcess ); CloseHandle( pi.hThread ); }
    CloseHandle( o ); DeleteFileA( "C:\\hangwatch.cmd" );
}
int main( void )
{
    char name[99]; SYSTEMTIME t; DWORD pid; int i, empty = 0, dumps = 0, limit = 120;
    CreateMutexW( NULL, FALSE, L"winapp_hangwatch" );
    if (GetLastError() == ERROR_ALREADY_EXISTS) return 0;
    while (dumps < 3 && empty < limit)
    {
        Sleep( 1000 ); hung = 0; seen = 0;
        EnumWindows( test, 0 );
        empty = seen ? 0 : empty + 1;
        if (seen) limit = 5;
        if (!hung) continue;
        dumps++; GetLocalTime( &t ); GetWindowThreadProcessId( hung, &pid );
        sprintf( name, "C:\\hang-%04d%02d%02d-%02d%02d%02d.txt", t.wYear, t.wMonth, t.wDay, t.wHour, t.wMinute, t.wSecond );
        for (i = 0; i < 2; i++)     /* twice: a busy thread moves, a stuck one does not */
        {
            if (!(out = fopen( name, "a" ))) return 1;
            fprintf( out, "==== %d: window %p of process %04lx does not answer\n", i + 1, hung, pid );
            EnumWindows( show, 0 ); fclose( out ); stacks( name, pid ); Sleep( 3000 );
        }
        while (IsWindow( hung ) && !SendMessageTimeoutW( hung, WM_NULL, 0, 0, SMTO_NORMAL, 4000, NULL )) Sleep( 1000 );
        if ((out = fopen( name, "a" ))) { fprintf( out, "==== %s\n", IsWindow( hung ) ? "it answers again" : "the window is gone" ); fclose( out ); }
    }
    return 0;
}
