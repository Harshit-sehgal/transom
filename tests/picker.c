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
    HWND control = NULL;
    BOOL classic = !!GetEnvironmentVariableW(L"TRANSOM_TEST_CLASSIC", NULL, 0);
    HWND owner = CreateWindowW(L"STATIC", L"Transom editor", WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                               10, 10, 380, 250, NULL, NULL, NULL, NULL);
    CHECK(owner != NULL);
    UpdateWindow(owner);
    if (classic)
    {
        control = CreateWindowW(L"EDIT", L"inside", WS_VISIBLE | WS_CHILD | WS_BORDER,
                                20, 50, 200, 40, owner, NULL, NULL, NULL);
        CHECK(control != NULL);
        SetFocus(control);
        CHECK(GetFocus() == control);
    }
    dialog.hwndOwner = owner;
    dialog.lStructSize = sizeof(dialog);
    dialog.lpstrFile = path;
    dialog.nMaxFile = MAX_PATH;
    dialog.lpstrFilter = L"Text\0*.txt\0";
    CHECK(GetOpenFileNameW(&dialog));
    if (classic && GetForegroundWindow() == owner) CHECK(GetFocus() == control);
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
    if (classic && GetForegroundWindow() == owner) CHECK(GetFocus() == control);
    CHECK(SUCCEEDED(CoInitialize(NULL)));
    CHECK(SUCCEEDED(CoCreateInstance(&CLSID_FileOpenDialog, NULL, CLSCTX_INPROC_SERVER,
                                     &IID_IFileOpenDialog, (void **)&open)));
    CHECK(SUCCEEDED(IFileOpenDialog_SetOptions(open, FOS_ALLOWMULTISELECT | FOS_FORCEFILESYSTEM)));
    if (classic)
    {
        COMDLG_FILTERSPEC types[] = {{L"Images", L"*.png"}, {L"Text", L"*.txt"}};
        CHECK(SUCCEEDED(IFileOpenDialog_SetFileTypes(open, ARRAYSIZE(types), types)));
        CHECK(SUCCEEDED(IFileOpenDialog_SetFileTypeIndex(open, 2)));
    }
    CHECK(SUCCEEDED(IFileOpenDialog_Show(open, owner)));
    CHECK(SUCCEEDED(IFileOpenDialog_GetResults(open, &items)));
    CHECK(SUCCEEDED(IShellItemArray_GetCount(items, &count)) && count == 2);
    IShellItemArray_Release(items);
    IFileOpenDialog_Release(open);
    CHECK(SUCCEEDED(CoCreateInstance(&CLSID_FileSaveDialog, NULL, CLSCTX_INPROC_SERVER,
                                     &IID_IFileSaveDialog, (void **)&save)));
    CHECK(SUCCEEDED(IFileSaveDialog_SetDefaultExtension(save, L"txt")));
    CHECK(SUCCEEDED(IFileSaveDialog_SetFileName(save, L"draft")));
    CHECK(SUCCEEDED(IFileSaveDialog_Show(save, owner)));
    CHECK(SUCCEEDED(IFileSaveDialog_GetResult(save, &item)));
    CHECK(SUCCEEDED(IShellItem_GetDisplayName(item, SIGDN_FILESYSPATH, &name)));
    CHECK(wcsstr(name, L"new \u00e9.txt"));
    CHECK(write_text(name, "saved as"));
    CoTaskMemFree(name);
    IShellItem_Release(item);
    IFileSaveDialog_Release(save);
    if (classic)
    {
        OPENFILENAMEA ansi = {0};
        char paths[1024] = {0};
        WCHAR both[1024] = {0}, wide[1024];
        static const WCHAR expected[] = L"another.txt\0new \u00e9.txt\0";
        UINT offset;
        dialog.Flags = OFN_EXPLORER | OFN_ALLOWMULTISELECT | OFN_FILEMUSTEXIST;
        dialog.lpstrFile = both;
        dialog.nMaxFile = ARRAYSIZE(both);
        dialog.lpstrFilter = L"Images\0*.png\0Text\0*.txt\0";
        dialog.nFilterIndex = 2;
        CHECK(GetOpenFileNameW(&dialog));
        offset = wcslen(both) + 1;
        CHECK(dialog.nFileOffset == offset && !dialog.nFileExtension);
        CHECK(offset + ARRAYSIZE(expected) <= ARRAYSIZE(both));
        CHECK(!memcmp(both + offset, expected, sizeof(expected)));
        ansi.lStructSize = sizeof(ansi);
        ansi.hwndOwner = owner;
        ansi.Flags = dialog.Flags;
        ansi.lpstrFile = paths;
        ansi.nMaxFile = sizeof(paths);
        ansi.lpstrFilter = "Images\0*.png\0Text\0*.txt\0";
        ansi.nFilterIndex = 2;
        CHECK(GetOpenFileNameA(&ansi));
        CHECK(ansi.nFileOffset == strlen(paths) + 1 && !ansi.nFileExtension);
        CHECK(MultiByteToWideChar(CP_ACP, 0, paths, sizeof(paths), wide, ARRAYSIZE(wide)));
        CHECK(!memcmp(both, wide, (offset + ARRAYSIZE(expected)) * sizeof(WCHAR)));
    }
    CHECK(IsWindowEnabled(owner));
    CHECK(DestroyWindow(owner));
    CoUninitialize();
    puts("picker passed");
    return 0;
}
