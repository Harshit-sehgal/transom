/* Run under tests/picker.py. A real Windows client, with a scripted picker on the host. */
#define COBJMACROS
#include <windows.h>
#include <shobjidl.h>
#include <commdlg.h>
#include <stdio.h>

#define CHECK(x) do { if (!(x)) { printf("failed at line %d\n", __LINE__); return 1; } } while (0)

static BOOL write_text(const WCHAR *path, const char *text)
{
    DWORD written;
    HANDLE f = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, NULL);
    if (f == INVALID_HANDLE_VALUE) return FALSE;
    BOOL ok = WriteFile(f, text, strlen(text), &written, NULL) && written == strlen(text);
    return CloseHandle(f) && ok;
}

int main(void)
{
    WCHAR path[MAX_PATH] = L"";
    OPENFILENAMEW dialog = {0};
    IFileOpenDialog *open;
    IShellItemArray *items;
    IFileSaveDialog *save;
    IShellItem *item;
    WCHAR *name;
    DWORD count;
    WCHAR temp[MAX_PATH];
    char contents[16] = {0};
    HANDLE f;

    dialog.lStructSize = sizeof(dialog);
    dialog.lpstrFile = path;
    dialog.nMaxFile = MAX_PATH;
    dialog.lpstrFilter = L"Text\0*.txt\0";
    CHECK(GetOpenFileNameW(&dialog));
    CHECK(!wcscmp(path + dialog.nFileOffset, L"example.txt"));
    CHECK(!wcscmp(path + dialog.nFileExtension, L"txt"));
    f = CreateFileW(path, GENERIC_READ, 0, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    CHECK(f != INVALID_HANDLE_VALUE);
    CHECK(ReadFile(f, contents, sizeof(contents), &count, NULL));
    CHECK(CloseHandle(f) && count == 8 && !memcmp(contents, "original", 8));
    /* Editors often write beside the document, then rename over the original. */
    CHECK(wcslen(path) + 5 < MAX_PATH);
    wcscpy(temp, path);
    wcscat(temp, L".tmp");
    CHECK(write_text(temp, "edited"));
    CHECK(MoveFileExW(temp, path, MOVEFILE_REPLACE_EXISTING));
    CHECK(!GetSaveFileNameW(&dialog) && !CommDlgExtendedError());
    CHECK(SUCCEEDED(CoInitialize(NULL)));
    CHECK(SUCCEEDED(CoCreateInstance(&CLSID_FileOpenDialog, NULL, CLSCTX_INPROC_SERVER,
                                     &IID_IFileOpenDialog, (void **)&open)));
    CHECK(SUCCEEDED(IFileOpenDialog_SetOptions(open, FOS_ALLOWMULTISELECT | FOS_FORCEFILESYSTEM)));
    CHECK(SUCCEEDED(IFileOpenDialog_Show(open, NULL)));
    CHECK(SUCCEEDED(IFileOpenDialog_GetResults(open, &items)));
    CHECK(SUCCEEDED(IShellItemArray_GetCount(items, &count)) && count == 2);
    IShellItemArray_Release(items);
    IFileOpenDialog_Release(open);
    CHECK(SUCCEEDED(CoCreateInstance(&CLSID_FileSaveDialog, NULL, CLSCTX_INPROC_SERVER,
                                     &IID_IFileSaveDialog, (void **)&save)));
    CHECK(SUCCEEDED(IFileSaveDialog_SetDefaultExtension(save, L"txt")));
    CHECK(SUCCEEDED(IFileSaveDialog_SetFileName(save, L"draft")));
    CHECK(SUCCEEDED(IFileSaveDialog_Show(save, NULL)));
    CHECK(SUCCEEDED(IFileSaveDialog_GetResult(save, &item)));
    CHECK(SUCCEEDED(IShellItem_GetDisplayName(item, SIGDN_FILESYSPATH, &name)));
    CHECK(wcsstr(name, L"new \u00e9.txt"));
    CHECK(write_text(name, "saved as"));
    CoTaskMemFree(name);
    IShellItem_Release(item);
    IFileSaveDialog_Release(save);
    CoUninitialize();
    puts("picker passed");
    return 0;
}
