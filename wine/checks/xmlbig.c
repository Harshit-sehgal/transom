/* a big manifest, read as Windows App Runtime does it (UCS-2 text in a memory stream, attributes first): every element must be seen once, quickly */
#define COBJMACROS
#define INITGUID
#include <stdio.h>
#include <windows.h>
#include <shlwapi.h>
#include <xmllite.h>
int main( int c, char **v )
{
    IXmlReader *r; IXmlReaderInput *in; IStream *s; XmlNodeType t; const WCHAR *n, *val; WCHAR *text; char *a; HRESULT hr; int nodes = 0, el = 0, bad = 0, end = 0; DWORD t0, len;
    if (c > 1) { FILE *f = fopen( v[1], "rb" ); a = calloc( 1, 1 << 20 ); fread( a, 1, 1 << 20, f ); }
    else { int i; a = malloc( 1 << 20 ); strcpy( a, "<a:assembly xmlns:a=\"urn:a\" xmlns=\"urn:b\">\n" ); for (i = 0; i < 1000; i++) sprintf( a + strlen( a ), "<a:file name=\"f%d.dll\"><a:cls name=\"Some.Long.Namespace.Class%d\" m=\"both\"/></a:file><a:file name=\"x%d\"/>", i, i, i ); strcat( a, "</a:assembly>\r\n" ); }
    len = strlen( a ) + 1; text = malloc( len * 2 ); for (DWORD i = 0; i < len; i++) text[i] = a[i];     /* with its 0, as Microsoft's code has it */
    s = SHCreateMemStream( (BYTE *)text, len * 2 ); CreateXmlReaderInputWithEncodingName( (IUnknown *)s, NULL, L"UCS-2", FALSE, NULL, &in );
    CreateXmlReader( &IID_IXmlReader, (void **)&r, NULL ); IXmlReader_SetInput( r, (IUnknown *)in ); t0 = GetTickCount();
    while ((hr = IXmlReader_Read( r, &t )) == S_OK && GetTickCount() - t0 < 20000)
    {
        nodes++;
        if (t == XmlNodeType_EndElement) { end++; IXmlReader_GetLocalName( r, &n, NULL ); }
        if (t != XmlNodeType_Element) continue;
        el++; IXmlReader_GetLocalName( r, &n, NULL );
        if (IXmlReader_MoveToFirstAttribute( r ) != S_OK) continue;
        do { IXmlReader_GetLocalName( r, &n, NULL ); IXmlReader_GetValue( r, &val, NULL ); } while (IXmlReader_MoveToNextAttribute( r ) == S_OK);
        if (nodes % 500 < 2) { printf( "%d nodes %lu ms\n", nodes, GetTickCount() - t0 ); fflush( stdout ); }
    }
    printf( "end hr %08lx nodes %d elements %d ends %d %lu ms\n", hr, nodes, el, end, GetTickCount() - t0 );
    if (c < 2 && el != 3001) bad++;
    if (GetTickCount() - t0 > 3000) bad++;
    printf( "%s (%d failures)\n", bad ? "CHECK FAILED" : "CHECK OK", bad ); return bad;
}
