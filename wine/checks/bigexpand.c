/* ExpandEnvironmentStringsW() beyond 32767 characters, and XML that ends too early: WinUI 3 desktop apps need the first to find their classes */
#define COBJMACROS
#define INITGUID
#include <stdio.h>
#include <windows.h>
#include <shlwapi.h>
#include <xmllite.h>
#define ok(c, ...) do { if (c) printf( "ok " ); else { bad++; printf( "FAILED " ); } printf( __VA_ARGS__ ); printf( "\n" ); } while (0)
int main( void )
{
    int bad = 0, n = 128000, i; WCHAR *s = malloc( (n + 20) * 2 ), *d; DWORD r; IXmlReader *x; IStream *st; XmlNodeType t; HRESULT hr;
    static const char *docs[] = { "<a><b/>\r\n", "<a>text", "<a>", "<a><b>  " };
    SetEnvironmentVariableW( L"TRTEST", L"four" ); for (i = 0; i < n; i++) s[i] = 'x'; wcscpy( s + n, L"%TRTEST%" );
    r = ExpandEnvironmentStringsW( s, NULL, 0 ); ok( r == n + 5, "size %lu", r );
    d = calloc( r + 1, 2 ); r = ExpandEnvironmentStringsW( s, d, r ); ok( r == n + 5 && !wcscmp( d + n, L"four" ), "text %lu", r );
    r = ExpandEnvironmentStringsW( L"%TRTEST%", d, 3 ); ok( r == 5, "short buffer %lu", r );
    r = ExpandEnvironmentStringsW( L"%TRTEST%", d, 5 ); ok( r == 5 && !wcscmp( d, L"four" ), "exact buffer %lu", r );
    for (i = 0; i < 4; i++)
    {
        int k = 0; st = SHCreateMemStream( (BYTE *)docs[i], strlen( docs[i] ) ); CreateXmlReader( &IID_IXmlReader, (void **)&x, NULL ); IXmlReader_SetInput( x, (IUnknown *)st );
        while ((hr = IXmlReader_Read( x, &t )) == S_OK && k < 100) k++;
        ok( FAILED(hr) && k < 6, "truncated document %d: %d nodes, %08lx", i, k, hr ); IXmlReader_Release( x );
    }
    printf( "%s (%d failures)\n", bad ? "CHECK FAILED" : "CHECK OK", bad ); return bad;
}
