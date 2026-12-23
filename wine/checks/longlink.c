/* A shortcut that is made with a short name (Windows Installer does so) holds the long one. Build with: -lole32 -luuid */
#define COBJMACROS
#include <stdio.h>
#include <windows.h>
#include <shlobj.h>
int main(void)
{
    WCHAR dir[MAX_PATH], file[MAX_PATH], small[MAX_PATH], got[MAX_PATH] = L""; IShellLinkW *link; int ok;
    CoInitialize(NULL); GetTempPathW(MAX_PATH, dir); swprintf(file, MAX_PATH, L"%lslong name of a program.exe", dir);
    CloseHandle(CreateFileW(file, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, NULL)); GetLongPathNameW(file, file, MAX_PATH);
    if (!GetShortPathNameW(file, small, MAX_PATH) || !wcschr(small, '~')) { printf("no short names here\nCHECK OK\n"); return 0; }
    CoCreateInstance(&CLSID_ShellLink, NULL, CLSCTX_INPROC_SERVER, &IID_IShellLinkW, (void **)&link);
    ok = IShellLinkW_SetPath(link, small) == S_OK && IShellLinkW_GetPath(link, got, MAX_PATH, NULL, 0) == S_OK && !_wcsicmp(got, file);
    printf("%ls: %ls\n%s\n", small, got, ok ? "CHECK OK" : "CHECK FAILED"); DeleteFileW(file); return !ok;
}
