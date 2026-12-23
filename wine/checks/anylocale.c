/* Windows 10 takes every well-formed language tag, also those it has no data for. .NET makes cultures from them. */
#include <stdio.h>
#include <windows.h>
static int bad;
#define OK(c) do { if (!(c)) { bad++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)
static int is(const WCHAR *name, LCTYPE type, const WCHAR *want)
{
    WCHAR b[100] = L""; int n = GetLocaleInfoEx(name, type, b, 100);
    if (n && !wcscmp(b, want)) return 1;
    printf("%ls %#lx: %d %ls, not %ls\n", name, type, n, b, want); return 0;
}
int main(void)
{
    DWORD v = 9; WCHAR b[100];
    OK(is(L"sr-SP", LOCALE_SNAME, L"sr-SP")); OK(is(L"en-ZZ", LOCALE_SNAME, L"en-ZZ")); OK(is(L"xx-YY", LOCALE_SNAME, L"xx-YY"));
    OK(is(L"en-ZZ", LOCALE_SPARENT, L"en")); OK(is(L"en-ZZ", LOCALE_SDECIMAL, L".")); OK(is(L"de-ZZ", LOCALE_SDECIMAL, L","));
    OK(GetLocaleInfoEx(L"sr-SP", LOCALE_SNAME, NULL, 0) == 6); OK(!GetLocaleInfoEx(L"sr-SP", LOCALE_SNAME, b, 3) && GetLastError() == ERROR_INSUFFICIENT_BUFFER);
    OK(GetLocaleInfoEx(L"en-ZZ", LOCALE_INEUTRAL | LOCALE_RETURN_NUMBER, (WCHAR *)&v, 2) == 2 && v == 0);
    OK(LocaleNameToLCID(L"en-ZZ", 0) == 0x1000); OK(LocaleNameToLCID(L"en-US", 0) == 0x409); OK(LocaleNameToLCID(L"de", 0) == 0x407);
    OK(is(L"en-US", LOCALE_SNAME, L"en-US")); OK(is(L"en", LOCALE_SPARENT, L""));
    OK(!GetLocaleInfoEx(L"no language", LOCALE_SNAME, b, 100)); OK(!GetLocaleInfoEx(L"a", LOCALE_SNAME, b, 100));
    OK(!GetLocaleInfoEx(L"invalid", LOCALE_SNAME, b, 100)); OK(!LocaleNameToLCID(L"invalid", 0));
    OK(!GetLocaleInfoEx(L"-", LOCALE_SNAME, b, 100)); OK(!GetLocaleInfoEx(L"en--US", LOCALE_SNAME, b, 100)); OK(!GetLocaleInfoEx(L"english-toolongpart", LOCALE_SNAME, b, 100));
    OK(ResolveLocaleName(L"en-ZZ", b, 100) && !wcscmp(b, L"en-US"));
    printf(bad ? "CHECK FAILED\n" : "CHECK OK\n"); return bad;
}
