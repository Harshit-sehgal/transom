/* Echo a selection through the Win32 clipboard on an isolated test compositor. */
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>

static void pump(void)
{
    MSG msg;
    while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE))
    {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    Sleep(20);
}

static BOOL echo(HWND window, UINT format)
{
    HANDLE data, copy;
    void *src, *dest;
    SIZE_T len;
    BOOL result = FALSE;

    if (GetClipboardOwner() == window || !IsClipboardFormatAvailable(format)) return FALSE;
    if (!OpenClipboard(window)) return FALSE;
    if (GetClipboardOwner() == window || !(data = GetClipboardData(format))) goto done;
    if (format == CF_HDROP && DragQueryFileW(data, 0xffffffff, NULL, 0) != 2) goto done;
    if (!(len = GlobalSize(data)) || len > 1024 * 1024) goto done;
    if (!(copy = GlobalAlloc(GMEM_MOVEABLE, len + (format == CF_UNICODETEXT ? 16 : 0)))) goto done;
    src = GlobalLock(data);
    dest = GlobalLock(copy);
    if (src && dest)
    {
        memcpy(dest, src, len);
        if (format == CF_UNICODETEXT)
        {
            /* Windows expects CRLF. Trailing allocation bytes must never leak. */
            static const WCHAR expected[] = L"H\u00e9llo \u4e16\u754c\r\nsecond\r\nthird\r\n";
            if (len < sizeof(expected) || memcmp(src, expected, sizeof(expected)))
            {
                GlobalUnlock(copy);
                GlobalUnlock(data);
                GlobalFree(copy);
                goto done;
            }
            memset((char *)dest + len, '!', 16);
        }
    }
    if (dest) GlobalUnlock(copy);
    if (src) GlobalUnlock(data);
    if (src && dest && EmptyClipboard() && SetClipboardData(format, copy)) result = TRUE;
    else GlobalFree(copy);
done:
    CloseClipboard();
    return result;
}

static BOOL hold_reader(HWND window, const char *marker, const char *release)
{
    DWORD start = GetTickCount();
    FILE *file;

    if (!OpenClipboard(window)) return FALSE;
    if ((file = fopen(marker, "w")))
    {
        fclose(file);
        while (GetFileAttributesA(release) == INVALID_FILE_ATTRIBUTES)
        {
            if (GetTickCount() - start > 10000) break;
            pump();
        }
    }
    return CloseClipboard() && GetFileAttributesA(release) != INVALID_FILE_ATTRIBUTES;
}

int main(void)
{
    UINT formats[] = {CF_UNICODETEXT, RegisterClipboardFormatW(L"HTML Format"),
                      RegisterClipboardFormatW(L"PNG"), CF_HDROP, CF_DIB, CF_DIB,
                      RegisterClipboardFormatW(L"Rich Text Format")};
    HWND window = CreateWindowW(L"STATIC", L"Transom clipboard", WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                                40, 40, 400, 300, NULL, NULL, NULL, NULL);
    if (!window) return 1;
    for (unsigned int i = 0; i <= ARRAYSIZE(formats); i++)
    {
        char path[32];
        DWORD start = GetTickCount();
        sprintf(path, "Downloads/ready-%u", i);
        FILE *file = fopen(path, "w");
        if (!file) return 2;
        fclose(file);
        if (i == 1)
        {
            /* Contend with a Linux paste, then with the next Linux copy. */
            if (!hold_reader(window, "Downloads/ready-paste", "Downloads/requested-text")) return 10;
            while (GetFileAttributesA("Downloads/read-text") == INVALID_FILE_ATTRIBUTES)
            {
                if (GetTickCount() - start > 10000) return 11;
                pump();
            }
            if (!hold_reader(window, "Downloads/ready-locked", "Downloads/copied-html")) return 12;
        }
        for (;;)
        {
            pump();
            if (GetTickCount() - start > 20000) return 3 + i;
            if (i == ARRAYSIZE(formats))
            {
                if (GetFileAttributesA("Downloads/done") != INVALID_FILE_ATTRIBUTES) return 0;
            }
            else if (echo(window, formats[i])) break;
        }
    }
    return 1;
}
