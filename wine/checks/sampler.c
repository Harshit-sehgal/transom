/* sampler NAME [COUNT] [DEPTH] [TID]: where the busy (or every) thread of a program is: instruction address and code addresses on its stack, as module+offset */
#define _WIN32_WINNT 0x0A00
#include <stdio.h>
#include <stdlib.h>
#include <windows.h>
#include <tlhelp32.h>
#include <psapi.h>
static HANDLE p; static MODULEENTRY32 m[600]; static int nm;
static int isexec( DWORD64 a ) { MEMORY_BASIC_INFORMATION i; return VirtualQueryEx( p, (void *)a, &i, sizeof(i) ) && i.Type == MEM_IMAGE && (i.Protect & 0xf0); }
static const char *where( DWORD64 a, int stack ) { static char b[300]; int i; for (i = 0; i < nm; i++) if (a - (DWORD64)m[i].modBaseAddr < m[i].modBaseSize) { sprintf( b, "%s+%llx", m[i].szModule, a - (DWORD64)m[i].modBaseAddr ); return b; } if (stack) return NULL; sprintf( b, "%llx", a ); return b; }
int main( int c, char **v )
{
    HANDLE s = CreateToolhelp32Snapshot( TH32CS_SNAPPROCESS, 0 ); PROCESSENTRY32 e = { sizeof(e) }; DWORD pid = 0; int n, d = c > 3 ? atoi( v[3] ) : 25, k;
    for (n = Process32First( s, &e ); n; n = Process32Next( s, &e )) if (!stricmp( e.szExeFile, v[1] ) && (!pid || (c > 5 && e.th32ProcessID == strtoul( v[5], 0, 16 )))) pid = e.th32ProcessID;
    if (!(p = OpenProcess( PROCESS_ALL_ACCESS, 0, pid ))) { printf( "no process\n" ); return 1; }
    s = CreateToolhelp32Snapshot( TH32CS_SNAPMODULE, pid ); m[0].dwSize = sizeof(m[0]);
    for (n = Module32First( s, &m[0] ); n && nm < 598; n = Module32Next( s, &m[nm] )) { nm++; m[nm].dwSize = sizeof(m[0]); }
    printf( "pid %lx, %d modules\n", pid, nm ); for (n = 0; n < nm; n++) printf( " %p %s\n", m[n].modBaseAddr, m[n].szExePath );
    for (k = 0; k < (c > 2 ? atoi( v[2] ) : 3); k++, Sleep( 300 ))
    {
        THREADENTRY32 t = { sizeof(t) }; s = CreateToolhelp32Snapshot( TH32CS_SNAPTHREAD, 0 );
        for (n = Thread32First( s, &t ); n; n = Thread32Next( s, &t ))
        {
            CONTEXT x; HANDLE h; DWORD64 st[4096]; SIZE_T got = 0; int i, shown = 0; const char *w; FILETIME a, b, kt, ut;
            if (t.th32OwnerProcessID != pid || (c > 4 && strtoul( v[4], 0, 16 ) && strtoul( v[4], 0, 16 ) != t.th32ThreadID)) continue;
            if (!(h = OpenThread( THREAD_ALL_ACCESS, 0, t.th32ThreadID ))) continue;
            SuspendThread( h ); memset( &x, 0, sizeof(x) ); x.ContextFlags = CONTEXT_FULL; GetThreadContext( h, &x ); GetThreadTimes( h, &a, &b, &kt, &ut );
            for (i = sizeof(st); i >= 512 && !ReadProcessMemory( p, (void *)x.Rsp, st, i, &got ); i /= 2) got = 0;
            printf( "#%d thread %lx cpu %lu ms rip %s rcx %llx rdx %llx r8 %llx\n", k, t.th32ThreadID, (kt.dwLowDateTime + ut.dwLowDateTime) / 10000, where( x.Rip, 0 ), x.Rcx, x.Rdx, x.R8 );
            for (i = 0; i < (int)(got / 8) && shown < d; i++) if ((w = where( st[i], 1 )) && isexec( st[i] )) { printf( "    [%x] %s\n", i * 8, w ); shown++; }
            ResumeThread( h ); CloseHandle( h );
        }
    }
    return 0;
}
