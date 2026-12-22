/* A packaged app's helper in a subfolder finds DLLs in the package root, and keeps the package identity even when
   its parent starts it with an environment block of its own (Windows keeps identity in the process token). */
#include <windows.h>
#include <appmodel.h>
#include <stdio.h>
static int bad;
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s (err %lu)\n", __LINE__, #x, GetLastError()); bad++; } } while (0)
static int child(void)
{
    WCHAR name[200], v[50]; UINT32 len = 200; HMODULE m;
    CHECK(!GetCurrentPackageFullName(&len, name) && !wcscmp(name, L"Some.App_1.2.3.4_x64__ttt1ap7aakyb4"));
    CHECK((m = LoadLibraryW(L"zzpkgroot.dll"))); if (m) FreeLibrary(m);
    CHECK((m = LoadLibraryExW(L"zzpkgroot.dll", NULL, LOAD_LIBRARY_SEARCH_DEFAULT_DIRS))); if (m) FreeLibrary(m);
    CHECK(!LoadLibraryExW(L"zzpkgroot.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32));
    CHECK(GetEnvironmentVariableW(L"MINE", v, 50) == 2 && !wcscmp(v, L"ok"));
    return bad;
}
static void run(const WCHAR *exe, void *env, DWORD flags, const WCHAR *what)
{
    STARTUPINFOW si = {sizeof(si)}; PROCESS_INFORMATION pi; WCHAR cmd[MAX_PATH + 20]; DWORD code = 99;
    swprintf(cmd, MAX_PATH + 20, L"\"%ls\" child", exe);
    CHECK(CreateProcessW(exe, cmd, NULL, NULL, TRUE, flags, env, L"C:\\", &si, &pi));
    WaitForSingleObject(pi.hProcess, 20000); GetExitCodeProcess(pi.hProcess, &code);
    if (code) { printf("FAIL %ls: %lu\n", what, code); bad += code; }
}
int main(int argc, char **argv)
{
    WCHAR self[MAX_PATH], dir[MAX_PATH], sub[MAX_PATH], exe[MAX_PATH], dll[MAX_PATH], root[MAX_PATH], envw[400], *p = envw; char enva[400], *q = enva;
    setvbuf(stdout, NULL, _IONBF, 0);
    if (argc > 1) return child();
    GetModuleFileNameW(NULL, self, MAX_PATH); GetTempPathW(MAX_PATH, dir); wcscat(dir, L"zzpkg"); CreateDirectoryW(dir, NULL);
    swprintf(sub, MAX_PATH, L"%ls\\sub", dir); CreateDirectoryW(sub, NULL);
    swprintf(exe, MAX_PATH, L"%ls\\t.exe", sub); CHECK(CopyFileW(self, exe, FALSE));
    swprintf(dll, MAX_PATH, L"%ls\\zzpkgroot.dll", dir); CHECK(CopyFileW(self, dll, FALSE));
    SetEnvironmentVariableW(L"WINE_UWP_PACKAGE_FULL_NAME", L"Some.App_1.2.3.4_x64__ttt1ap7aakyb4");
    SetEnvironmentVariableW(L"WINE_UWP_PACKAGE_FAMILY_NAME", L"Some.App_ttt1ap7aakyb4");
    SetEnvironmentVariableW(L"WINE_UWP_PACKAGE_PATH", dir); SetEnvironmentVariableW(L"MINE", L"ok");
    GetEnvironmentVariableW(L"SystemRoot", root, MAX_PATH);
    p += swprintf(p, 300, L"MINE=ok") + 1; p += swprintf(p, 300, L"SystemRoot=%ls", root) + 1; *p = 0;
    q += sprintf(q, "MINE=ok") + 1; q += sprintf(q, "SystemRoot=%ls", root) + 1; *q = 0;
    run(exe, NULL, 0, L"inherited environment"); run(exe, envw, CREATE_UNICODE_ENVIRONMENT, L"own environment"); run(exe, enva, 0, L"own ANSI environment");
    DeleteFileW(exe); DeleteFileW(dll); RemoveDirectoryW(sub); RemoveDirectoryW(dir);
    puts(bad ? "CHECK FAILED" : "CHECK OK"); return bad;
}
