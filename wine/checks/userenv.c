/* Size contract of the profile directory functions: the size asked for must fit the text and its terminator. */
#include <windows.h>
#include <userenv.h>
#include <stdio.h>
#include <string.h>
static int bad;
#define CHECK(x) do { if (!(x)) { printf("FAIL %s line %d: %s (err %lu)\n", name, __LINE__, #x, GetLastError()); bad++; } } while (0)
static void check_w(const char *name, BOOL (WINAPI *f)(LPWSTR, LPDWORD))
{
    WCHAR buf[MAX_PATH + 1]; DWORD n = 0, need;
    SetLastError(0); CHECK(!f(NULL, &n)); CHECK(GetLastError() == ERROR_INSUFFICIENT_BUFFER); need = n; CHECK(need > 3);
    if (need < 2) return;
    n = need - 1; memset(buf, 0x7e, sizeof(buf)); CHECK(!f(buf, &n)); CHECK(n == need); CHECK(buf[need - 1] == 0x7e7e);
    n = need; memset(buf, 0x7e, sizeof(buf)); CHECK(f(buf, &n)); CHECK(wcslen(buf) + 1 == need); CHECK(buf[need] == 0x7e7e);
    CHECK(!f(buf, NULL)); CHECK(GetFileAttributesW(buf) != INVALID_FILE_ATTRIBUTES);
    printf("%s: need %lu, %ls\n", name, need, buf);
}
static void check_a(const char *name, BOOL (WINAPI *f)(LPSTR, LPDWORD))
{
    char buf[MAX_PATH + 1]; DWORD n = 1, need;
    CHECK(!f(buf, &n)); CHECK(GetLastError() == ERROR_INSUFFICIENT_BUFFER); need = n; CHECK(need > 3);
    if (need < 2) return;
    n = need; memset(buf, 0x7e, sizeof(buf)); CHECK(f(buf, &n)); CHECK(strlen(buf) + 1 == need);
    printf("%s: need %lu, %s\n", name, need, buf);
}
int main(void)
{
    check_w("GetProfilesDirectoryW", GetProfilesDirectoryW); check_w("GetAllUsersProfileDirectoryW", GetAllUsersProfileDirectoryW);
    check_a("GetProfilesDirectoryA", GetProfilesDirectoryA); check_a("GetAllUsersProfileDirectoryA", GetAllUsersProfileDirectoryA);
    puts(bad ? "CHECK FAILED" : "CHECK OK"); return bad;
}
