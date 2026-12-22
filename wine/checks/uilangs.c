/* SetProcessPreferredUILanguages with a language list that has one terminating NUL instead of two, as the Windows App
 * SDK passes it ("en-US" from an HSTRING). Reading on past the name ran into whatever followed, up to the end of the
 * page: XAML apps crashed at start. The rest of the page is filled with non-zero data, the next page is unreadable. */
#include <windows.h>
#include <stdio.h>

int main(void)
{
    SYSTEM_INFO si; BYTE *mem; WCHAR *p, out[256]; ULONG n = 0, size = ARRAYSIZE(out); DWORD old; int bad = 0, i;
    static const WCHAR two[] = L"fr-FR\0de-DE\0";
    GetSystemInfo(&si);
    mem = VirtualAlloc(NULL, 2 * si.dwPageSize, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    p = (WCHAR *)(mem + si.dwPageSize) - 200;
    for (i = 0; i < 200; i++) p[i] = 0x0303;
    memcpy(p, L"en-US", 12);
    VirtualProtect(mem + si.dwPageSize, si.dwPageSize, PAGE_NOACCESS, &old);

    if (!SetProcessPreferredUILanguages(MUI_LANGUAGE_NAME, p, &n)) { bad++; printf("FAIL single NUL list refused %lu\n", GetLastError()); }
    if (!GetProcessPreferredUILanguages(MUI_LANGUAGE_NAME, &n, out, &size) || n != 1 || wcscmp(out, L"en-US"))
    { bad++; printf("FAIL after a single NUL list: %lu languages, first %ls\n", n, out); }

    n = 0; size = ARRAYSIZE(out);
    if (!SetProcessPreferredUILanguages(MUI_LANGUAGE_NAME, two, &n) || n != 2) { bad++; printf("FAIL two languages: set %lu\n", n); }
    if (!GetProcessPreferredUILanguages(MUI_LANGUAGE_NAME, &n, out, &size) || n != 2 || wcscmp(out, L"fr-FR") || wcscmp(out + 6, L"de-DE"))
    { bad++; printf("FAIL two languages read back: %lu\n", n); }
    printf("done, %d bad\n", bad); return bad;
}
