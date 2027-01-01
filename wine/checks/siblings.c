/* A child can be unlinked after GW_CHILD but before NtUserBuildHwndList.
 * Run in a throwaway prefix with an external timeout. Pass an optional log
 * path to retain progress if the server stops responding. Require "OK".
 */
#define UNICODE
#include <windows.h>
#include <stdio.h>

static LONG (WINAPI *build_list)(HDESK, HWND, BOOL, BOOL, ULONG, ULONG, HWND *, ULONG *);
static HWND parent, first, second;
static HANDLE ready, detached, worker;
static FILE *logfile;

#define CHECK(expr) do { if (!(expr)) { fprintf(logfile, "FAIL line %d: %s\n", __LINE__, #expr); ExitProcess(1); } } while (0)

static void enumerate(HWND start, HWND next)
{
    HWND list[4] = {0};
    ULONG count = 0;

    CHECK(!build_list(NULL, start, FALSE, FALSE, 0, 4, list, &count));
    CHECK(count == (next ? 3 : 2));
    CHECK(list[0] == start && list[count - 1] == HWND_BOTTOM);
    if (next) CHECK(list[1] == next);
}

static DWORD WINAPI query(void *arg)
{
    HWND child = GetWindow(parent, GW_CHILD);
    CHECK(child == first);
    enumerate(child, second);
    CHECK(FindWindowExW(parent, child, NULL, NULL) == second);
    fputs("linked OK\n", logfile);
    CHECK(SetEvent(ready));
    CHECK(WaitForSingleObject(detached, 5000) == WAIT_OBJECT_0);

    CHECK(IsWindow(child) && !GetWindow(child, GW_HWNDNEXT));
    fputs("enumerating detached child\n", logfile);
    enumerate(child, NULL);
    CHECK(!FindWindowExW(parent, child, NULL, NULL));
    fputs("detached OK\n", logfile);
    return 0;
}

static LRESULT CALLBACK child_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    if (msg == WM_NCDESTROY)
    {
        CHECK(hwnd == first);
        CHECK(GetWindow(parent, GW_CHILD) == second);
        CHECK(SetEvent(detached));
        CHECK(WaitForSingleObject(worker, 5000) == WAIT_OBJECT_0);
        /* An unlinked insert-after handle must not remove the live sibling. */
        SetWindowPos(second, hwnd, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
        CHECK(GetWindow(parent, GW_CHILD) == second);
        CHECK(!GetWindow(second, GW_HWNDNEXT) && !GetWindow(second, GW_HWNDPREV));
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

int main(int argc, char **argv)
{
    WNDCLASSW cls = {.lpfnWndProc = child_proc, .hInstance = GetModuleHandleW(NULL), .lpszClassName = L"TransomSibling"};
    HMODULE module = GetModuleHandleW(L"win32u.dll");
    logfile = argc > 1 ? fopen(argv[1], "w") : stdout;
    if (!logfile) return 2;
    setvbuf(logfile, NULL, _IONBF, 0);
    CHECK(module);
    build_list = (void *)GetProcAddress(module, "NtUserBuildHwndList");
    CHECK(build_list && RegisterClassW(&cls));
    ready = CreateEventW(NULL, FALSE, FALSE, NULL);
    detached = CreateEventW(NULL, FALSE, FALSE, NULL);
    CHECK(ready && detached);
    parent = CreateWindowW(L"static", NULL, WS_POPUP, 0, 0, 100, 100, NULL, NULL, cls.hInstance, NULL);
    CHECK(parent);
    first = CreateWindowW(cls.lpszClassName, NULL, WS_CHILD, 0, 0, 10, 10, parent, NULL, cls.hInstance, NULL);
    second = CreateWindowW(L"static", NULL, WS_CHILD, 0, 0, 10, 10, parent, NULL, cls.hInstance, NULL);
    CHECK(first && second);
    worker = CreateThread(NULL, 0, query, NULL, 0, NULL);
    CHECK(worker && WaitForSingleObject(ready, 5000) == WAIT_OBJECT_0);
    CHECK(DestroyWindow(first));
    enumerate(second, NULL);
    CHECK(DestroyWindow(parent));
    CloseHandle(worker);
    CloseHandle(detached);
    CloseHandle(ready);
    fputs("OK\n", logfile);
    return fclose(logfile) ? 2 : 0;
}
