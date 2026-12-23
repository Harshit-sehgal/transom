/* ReadDirectoryChangesExW with the plain and the extended information, waited for and overlapped. */
#include <windows.h>
#include <stdio.h>
static int bad;
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s (error %lu)\n", __LINE__, #x, GetLastError()); bad++; } } while (0)
typedef struct { DWORD next, action; LARGE_INTEGER created, written, changed, accessed, alloc, size; DWORD attr, tag; LARGE_INTEGER id, parent; DWORD len; WCHAR name[1]; } EXT;
static BOOL (WINAPI *readex)(HANDLE, void *, DWORD, BOOL, DWORD, DWORD *, OVERLAPPED *, LPOVERLAPPED_COMPLETION_ROUTINE, int);
static WCHAR dir[300], file[300];
static void touch(void) { DWORD n; HANDLE h = CreateFileW(file, GENERIC_WRITE, 7, NULL, OPEN_ALWAYS, 0, NULL); WriteFile(h, "12345", 5, &n, NULL); CloseHandle(h); }
int main(void)
{
    LARGE_INTEGER buf[512]; DWORD n = 0; HANDLE h; OVERLAPPED ov = {0}; int cls, seen;
    DWORD filter = FILE_NOTIFY_CHANGE_FILE_NAME | FILE_NOTIFY_CHANGE_SIZE | FILE_NOTIFY_CHANGE_LAST_WRITE;
    readex = (void *)GetProcAddress(GetModuleHandleA("kernel32"), "ReadDirectoryChangesExW");
    CHECK(readex != NULL); if (!readex) return 99;
    GetTempPathW(300, dir); wcscat(dir, L"notifyex"); CreateDirectoryW(dir, NULL); wcscpy(file, dir); wcscat(file, L"\\some file.txt");
    ov.hEvent = CreateEventW(NULL, FALSE, FALSE, NULL);
    for (cls = 1; cls <= 2; cls++)
    {
        touch();     /* the file is there with its 5 bytes: the notification may come before the next write ends */
        h = CreateFileW(dir, FILE_LIST_DIRECTORY, 7, NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OVERLAPPED, NULL);
        CHECK(readex(h, buf, sizeof(buf), FALSE, filter, NULL, &ov, NULL, cls));
        touch(); CHECK(GetOverlappedResult(h, &ov, &n, TRUE)); CHECK(n > 0 && n <= sizeof(buf));
        for (seen = 0;;)
        {
            char *p = (char *)buf; seen = 0;
            for (;;)
            {
                EXT *e = (EXT *)p; FILE_NOTIFY_INFORMATION *f = (FILE_NOTIFY_INFORMATION *)p; seen++;
                CHECK(!((ULONG_PTR)p & 3));
                if (cls == 1) CHECK(f->FileNameLength == 26 && !memcmp(f->FileName, L"some file.txt", 26));
                else
                {
                    FILETIME now; GetSystemTimeAsFileTime(&now);
                    CHECK(e->len == 26 && !memcmp(e->name, L"some file.txt", 26)); CHECK(e->size.QuadPart == 5); CHECK(e->id.QuadPart && e->parent.QuadPart);
                    CHECK(!(e->attr & FILE_ATTRIBUTE_DIRECTORY)); CHECK(*(LONGLONG *)&now - e->written.QuadPart < 600000000 && e->created.QuadPart);
                }
                if (!e->next) break; p += e->next;
            }
            break;
        }
        CHECK(seen >= 1); CloseHandle(h);
    }
    h = CreateFileW(dir, FILE_LIST_DIRECTORY, 7, NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OVERLAPPED, NULL);
    CHECK(!readex(h, buf, sizeof(buf), FALSE, filter, NULL, &ov, NULL, 9) && GetLastError() == ERROR_INVALID_PARAMETER);
    touch(); CHECK(readex(h, buf, sizeof(buf), FALSE, filter, NULL, &ov, NULL, 2)); DeleteFileW(file);      /* a file that is gone: zeros */
    CHECK(GetOverlappedResult(h, &ov, &n, TRUE)); CHECK(((EXT *)buf)->action == FILE_ACTION_REMOVED && !((EXT *)buf)->size.QuadPart);
    CloseHandle(h); RemoveDirectoryW(dir); puts(bad ? "CHECK FAILED" : "CHECK OK"); return bad;
}
