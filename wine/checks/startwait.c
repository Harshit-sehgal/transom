/* start /wait must report a real program's exit code and accept a
 * successful shortcut dispatch with no child handle. Use a throwaway
 * prefix. Build with -municode -lole32 -luuid.
 */
#define COBJMACROS
#include <windows.h>
#include <shlobj.h>
#include <stdio.h>

#define CHECK(expr) do { if (!(expr)) { fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #expr); ExitProcess(1); } } while (0)

static DWORD start(const WCHAR *file, const WCHAR *args)
{
    STARTUPINFOW si = {.cb = sizeof(si)};
    PROCESS_INFORMATION pi;
    WCHAR cmd[2 * MAX_PATH + 128];
    DWORD code;

    CHECK(swprintf(cmd, ARRAYSIZE(cmd), L"start.exe /wait \"%ls\" %ls", file, args) > 0);
    CHECK(CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi));
    CloseHandle(pi.hThread);
    CHECK(WaitForSingleObject(pi.hProcess, 15000) == WAIT_OBJECT_0);
    CHECK(GetExitCodeProcess(pi.hProcess, &code));
    CloseHandle(pi.hProcess);
    return code;
}

int wmain(int argc, WCHAR **argv)
{
    WCHAR exe[MAX_PATH], dir[MAX_PATH], path[MAX_PATH], event[64];
    IShellLinkW *link;
    IPersistFile *persist;
    HANDLE done;
    DWORD len, code;

    if (argc == 2)
    {
        if (!wcscmp(argv[1], L"exit29")) return 29;
        done = OpenEventW(EVENT_MODIFY_STATE, FALSE, argv[1]);
        CHECK(done && SetEvent(done));
        CloseHandle(done);
        return 0;
    }
    CHECK(argc == 1);
    len = GetModuleFileNameW(NULL, exe, ARRAYSIZE(exe));
    CHECK(len && len < ARRAYSIZE(exe));
    len = GetTempPathW(ARRAYSIZE(dir), dir);
    CHECK(len && len < ARRAYSIZE(dir));
    CHECK(swprintf(event, ARRAYSIZE(event), L"TransomStart%lu", GetCurrentProcessId()) > 0);
    done = CreateEventW(NULL, TRUE, FALSE, event);
    CHECK(done && GetLastError() != ERROR_ALREADY_EXISTS);
    CHECK(swprintf(path, ARRAYSIZE(path), L"%ls%ls test.lnk", dir, event) > 0);
    CHECK(GetFileAttributesW(path) == INVALID_FILE_ATTRIBUTES && GetLastError() == ERROR_FILE_NOT_FOUND);

    CHECK(SUCCEEDED(CoInitialize(NULL)));
    CHECK(SUCCEEDED(CoCreateInstance(&CLSID_ShellLink, NULL, CLSCTX_INPROC_SERVER, &IID_IShellLinkW, (void **)&link)));
    CHECK(SUCCEEDED(IShellLinkW_SetPath(link, exe)));
    CHECK(SUCCEEDED(IShellLinkW_SetArguments(link, event)));
    CHECK(SUCCEEDED(IShellLinkW_QueryInterface(link, &IID_IPersistFile, (void **)&persist)));
    CHECK(SUCCEEDED(IPersistFile_Save(persist, path, TRUE)));
    IPersistFile_Release(persist);
    IShellLinkW_Release(link);
    CoUninitialize();

    CHECK(start(exe, L"exit29") == 29);
    code = start(path, L"");
    CHECK(WaitForSingleObject(done, 15000) == WAIT_OBJECT_0);
    CloseHandle(done);
    CHECK(DeleteFileW(path));
    CHECK(!code);
    CHECK(start(path, L"") != 0);
    puts("OK");
    return 0;
}
