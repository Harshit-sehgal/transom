/* A Windows editor saving by replacing its working copy under Wine. */
#include <windows.h>
#include <stdio.h>
#include <wchar.h>
#include <string.h>

int wmain(int argc, wchar_t **argv)
{
    const WCHAR prefix[] = L"Z:\\run\\transom-staged\\";
    WCHAR path[MAX_PATH], *name;
    FILE *file;
    char input[16] = {0};

    if (argc != 2 || wcsncmp(argv[1], prefix, wcslen(prefix)) ||
        wcslen(argv[1]) >= MAX_PATH - 32) return 1;
    wcscpy(path, argv[1]);
    name = wcsrchr(path, L'\\') + 1;
    file = _wfopen(path, L"rb");
    if (!file || fread(input, 1, sizeof(input), file) != 8 ||
        memcmp(input, "original", 8) || fclose(file)) return 2;
    wcscpy(name, L"neighbor.txt");
    if (GetFileAttributesW(path) != INVALID_FILE_ATTRIBUTES) return 3;
    wcscpy(name, L"..\\origin.json");
    if (GetFileAttributesW(path) != INVALID_FILE_ATTRIBUTES) return 4;
    wcscpy(name, L".editor-save.tmp");
    file = _wfopen(path, L"wb");
    if (!file || fputs("saved from Wine", file) < 0 || fclose(file)) return 5;
    if (!MoveFileExW(path, argv[1], MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) return 6;
    return 0;
}
