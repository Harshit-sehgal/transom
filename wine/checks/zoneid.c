/* A browser's mark on a download (NAME:Zone.Identifier) is refused and leaves no file; other names with a colon still work. */
#include <windows.h>
#include <stdio.h>
static int bad;
#define CHECK(x) do { if (!(x)) { bad++; printf("FAIL line %d: %s (error %lu)\n", __LINE__, #x, GetLastError()); } } while (0)
int main(void)
{
    WIN32_FIND_DATAA fd; HANDLE h, f; int n = 0;
    CreateDirectoryA("C:\\zoneid", NULL); SetCurrentDirectoryA("C:\\zoneid");
    h = CreateFileA("a.bin", GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, 0); CHECK(h != INVALID_HANDLE_VALUE); CloseHandle(h);
    h = CreateFileA("C:\\zoneid\\a.bin:Zone.Identifier", GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, 0);
    CHECK(h == INVALID_HANDLE_VALUE && GetLastError() == ERROR_INVALID_NAME); if (h != INVALID_HANDLE_VALUE) CloseHandle(h);
    if ((f = FindFirstFileA("C:\\zoneid\\a*", &fd)) != INVALID_HANDLE_VALUE) { do n++; while (FindNextFileA(f, &fd)); FindClose(f); }
    CHECK(n == 1);
    h = CreateFileA("C:\\zoneid\\b.bin:other", GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, 0); CHECK(h != INVALID_HANDLE_VALUE); CloseHandle(h);
    printf(bad ? "%d failed\n" : "zone ok\n", bad); return !!bad;
}
