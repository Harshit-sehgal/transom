/* Exercise Wine's actual Notepad edit controls and File > Save command.
 * Runs on a disposable desktop with a fresh prefix in tests/picker.py. */
#include <windows.h>
#include <stdio.h>

#define CMD_SAVE 0x102 /* Wine programs/notepad/notepad_res.h */
int main(void)
{
    HWND first = NULL, second = NULL;
    for (int i = 0; i < 300; i++)
    {
        HWND window = NULL;
        while ((window = FindWindowExW(NULL, window, L"Notepad", NULL)))
        {
            HWND edit = FindWindowExW(window, NULL, L"Edit", NULL);
            WCHAR text[64] = {0};
            if (!edit) continue;
            SendMessageW(edit, WM_GETTEXT, 64, (LPARAM)text);
            if (!wcscmp(text, L"first document")) first = window;
            if (!wcscmp(text, L"second document")) second = window;
        }
        if (first && second) break;
        Sleep(100);
    }
    if (!first || !second || first == second)
    {
        puts("Expected two open documents in Notepad");
        return 1;
    }
    HWND edit = FindWindowExW(second, NULL, L"Edit", NULL);
    SendMessageW(edit, WM_SETTEXT, 0, (LPARAM)L"saved from Notepad");
    SendMessageW(edit, EM_SETMODIFY, TRUE, 0);
    SendMessageW(second, WM_COMMAND, CMD_SAVE, 0);
    PostMessageW(first, WM_CLOSE, 0, 0);
    PostMessageW(second, WM_CLOSE, 0, 0);
    return 0;
}
