/* which WinRT classes named on stdin have no activation factory */
#include <stdio.h>
#include <string.h>
#include <windows.h>
#include <roapi.h>
#include <winstring.h>
int main(void)
{
    char line[300]; WCHAR w[300]; static const GUID insp = {0xaf86e2e0,0xb12d,0x4c6a,{0x9c,0x5a,0xd7,0xaa,0x65,0x10,0x1e,0x90}};
    RoInitialize( RO_INIT_MULTITHREADED );
    while (fgets( line, sizeof(line), stdin ))
    {
        HSTRING s; void *f = NULL; HRESULT hr;
        line[strcspn( line, "\r\n" )] = 0; MultiByteToWideChar( CP_UTF8, 0, line, -1, w, 300 );
        WindowsCreateString( w, wcslen( w ), &s ); hr = RoGetActivationFactory( s, &insp, &f );
        printf( "%s %#lx %s\n", hr ? "MISSING" : "ok", hr, line ); fflush( stdout );
    }
    return 0;
}
