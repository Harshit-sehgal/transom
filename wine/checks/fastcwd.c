/* The current directory as Cygwin and MSYS2 look for it in the code of ntdll, and how they replace it. */
#include <windows.h>
#include <winternl.h>
#include <stdio.h>
#include <string.h>
static int bad;
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); bad++; } } while (0)
struct cwd { LONG ref; HANDLE dir; ULONG dismount; UNICODE_STRING path; LONG chars; WCHAR buf[300]; };
static const unsigned char *find(const unsigned char *p, int len, const char *what, int n)
{
    int i; for (i = 0; i + n <= len; i++) if (!memcmp(p + i, what, n)) return p + i; return NULL;
}
static const unsigned char *target(const unsigned char *p, int at, int len) { return p + len + *(int *)(p + at); }
int main(void)
{
    HMODULE nt = GetModuleHandleA("ntdll"); WCHAR dir[300], tmp[300], win[300];
    const unsigned char *get = (void *)GetProcAddress(nt, "RtlGetCurrentDirectory_U"), *enter = (void *)GetProcAddress(nt, "RtlEnterCriticalSection");
    void *peb = *(void **)((char *)NtCurrentTeb() + 0x60), *params = *(void **)((char *)peb + 0x20), *lock = *(void **)((char *)peb + 0x38);
    UNICODE_STRING *path = (void *)((char *)params + 0x38); HANDLE *handle = (void *)((char *)params + 0x48);
    const unsigned char *p; struct cwd **ptr, *mine, *old; int i;
    void (WINAPI *lockit)(void *) = (void *)enter, (WINAPI *unlock)(void *) = (void *)GetProcAddress(nt, "RtlLeaveCriticalSection");

    CHECK((p = memchr(get, 0xe8, 80)) != NULL); if (!p) return 99;
    p = target(p, 1, 5);
    CHECK((p = find(p, 80, "\x48\x8d\x0d", 3)) != NULL); if (!p) return 98;
    CHECK(target(p, 3, 7) == lock);
    CHECK(p[7] == 0xe8 && target(p + 7, 1, 5) == enter);
    p += 12; CHECK(!memcmp(p, "\x48\x8b\x1d", 3) && !memcmp(p + 7, "\x48\x85\xdb", 3));
    ptr = (void *)target(p, 3, 7);
    CHECK(*ptr != NULL); if (!*ptr) return 97;
    CHECK((*ptr)->path.Buffer == (*ptr)->buf && path->Buffer == (*ptr)->buf && (*ptr)->dir == *handle && (*ptr)->ref == 1);

    GetTempPathW(300, tmp); GetWindowsDirectoryW(win, 300);
    for (i = 0; i < 1000; i++) { CHECK(SetCurrentDirectoryW(i & 1 ? tmp : win)); }
    GetCurrentDirectoryW(300, dir); wcscat(dir, L"\\"); CHECK(!wcsicmp(dir, tmp));

    /* Cygwin's way */
    mine = HeapAlloc(GetProcessHeap(), 0, sizeof(*mine)); mine->ref = 1; mine->dismount = 0; mine->chars = 0;
    mine->dir = CreateFileW(win, FILE_TRAVERSE | SYNCHRONIZE, 7, NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
    wcscpy(mine->buf, win); wcscat(mine->buf, L"\\"); mine->path.Buffer = mine->buf; mine->path.Length = wcslen(mine->buf) * 2;
    mine->path.MaximumLength = mine->path.Length + 2;       /* no room for a longer one */
    lockit(lock); old = *ptr; *ptr = mine; *path = mine->path; *handle = mine->dir; unlock(lock);
    CHECK(!InterlockedDecrement(&old->ref)); CloseHandle(old->dir); HeapFree(GetProcessHeap(), 0, old);
    GetCurrentDirectoryW(300, dir); CHECK(!wcsicmp(dir, win));
    CHECK(SetCurrentDirectoryW(tmp)); GetCurrentDirectoryW(300, dir); wcscat(dir, L"\\"); CHECK(!wcsicmp(dir, tmp));
    CHECK(*ptr != mine); CHECK(HeapValidate(GetProcessHeap(), 0, NULL));
    CHECK(GetCurrentDirectoryW(2, dir) == wcslen(tmp));     /* too small: the length with the zero */
    CHECK(!SetCurrentDirectoryW(L"C:\\no\\such")); GetCurrentDirectoryW(300, dir); wcscat(dir, L"\\"); CHECK(!wcsicmp(dir, tmp));
    puts(bad ? "CHECK FAILED" : "CHECK OK"); return bad;
}
