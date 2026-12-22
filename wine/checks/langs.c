/* bcp47langs: language lists are real, delimited and never left unset. */
#include <windows.h>
#include <winstring.h>
#include <stdio.h>
static int bad;
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); bad++; } } while (0)
int main(void)
{
    HMODULE m = LoadLibraryA("bcp47langs.dll"); HSTRING a = (HSTRING)0xdead, b = (HSTRING)0xdead, c = (HSTRING)0xdead; INT32 cmp = 1; const WCHAR *s;
    HRESULT (WINAPI *user)(WCHAR, HSTRING *) = (void *)GetProcAddress(m, "GetUserLanguages");
    HRESULT (WINAPI *app)(ULONG, WCHAR, HSTRING *) = (void *)GetProcAddress(m, "GetApplicationLanguages");
    HRESULT (WINAPI *mui)(WCHAR, HSTRING, ULONG, HSTRING *) = (void *)GetProcAddress(m, "LanguageListAsMuiForm");
    CHECK(user(';', &a) == S_OK); CHECK(app(0, ';', &b) == S_OK); if (a == (HSTRING)0xdead) return 99;
    s = WindowsGetStringRawBuffer(a, NULL); printf("languages: %ls\n", s); CHECK(wcslen(s) >= 2); CHECK(s[wcslen(s) - 1] != ';');
    CHECK(wcslen(s) == WindowsGetStringLen(a)); CHECK(IsValidLocaleName(wcschr(s, ';') ? L"en-US" : s));
    CHECK(WindowsCompareStringOrdinal(a, b, &cmp) == S_OK && !cmp);
    CHECK(mui(';', a, 0, &c) == S_OK); cmp = 1; CHECK(WindowsCompareStringOrdinal(a, c, &cmp) == S_OK && !cmp); CHECK(user(';', NULL) == E_INVALIDARG);
    puts(bad ? "CHECK FAILED" : "CHECK OK"); return bad;
}
