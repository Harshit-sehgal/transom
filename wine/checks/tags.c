/* bcp47mrm IsWellFormedTag */
#include <windows.h>
#include <stdio.h>
int main(void)
{
    static const struct { const WCHAR *tag; BOOL ok; } t[] = { {L"en",1},{L"en-US",1},{L"zh-Hant-TW",1},{L"sl-rozaj-biske",1},{L"de-CH-1901",1},{L"es-419",1},
        {L"en-u-ca-gregory",1},{L"x-custom",1},{L"en-x-a",1},{L"i-klingon",1},{L"",0},{L"-",0},{L"en-",0},{L"-en",0},{L"en--US",0},{L"e",0},{L"en_US",0},
        {L"toolonglanguage",0},{L"en-toolongsub",0},{L"12",0},{L"en-u",0},{L"en-x",0},{L"a-foo",0},{L"en-u-x-a",0},{NULL,0} };
    BOOL (WINAPI *f)(const WCHAR *) = (void *)GetProcAddress(LoadLibraryA("bcp47mrm.dll"), "IsWellFormedTag"); int i, bad = 0;
    if (!f) { puts("CHECK FAILED: not exported"); return 99; }
    for (i = 0; i < ARRAYSIZE(t); i++) if (!!f(t[i].tag) != t[i].ok) { printf("FAIL %ls\n", t[i].tag ? t[i].tag : L"(null)"); bad++; }
    puts(bad ? "CHECK FAILED" : "CHECK OK"); return bad;
}
