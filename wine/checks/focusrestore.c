/* Host-initiated X11 restore. In a private desktop minimize this window
 * with the window manager, restore it and type a. Require OK and exit 0.
 * Calling ShowWindow directly does not exercise the driver notification. */
#define UNICODE
#include <windows.h>
#include <stdio.h>

static HWND edit;
static BOOL minimized, restored;
static LRESULT CALLBACK proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg)
    {
    case WM_SETFOCUS:
        if (edit) SetFocus(edit);
        return 0;
    case WM_SIZE:
        if (wp == SIZE_MINIMIZED && !minimized)
        {
            minimized = TRUE;
            puts("minimized");
        }
        else if (wp != SIZE_MINIMIZED && minimized && !restored)
        {
            restored = TRUE;
            puts("restored");
        }
        break;
    case WM_CHAR:
        puts("FAIL key received by parent");
        PostQuitMessage(1);
        return 0;
    case WM_COMMAND:
        if (HIWORD(wp) == EN_CHANGE && (HWND)lp == edit && edit)
        {
            WCHAR text[8];
            BOOL ok = restored && !IsIconic(hwnd) && GetForegroundWindow() == hwnd &&
                      GetFocus() == edit && GetWindowTextW(edit, text, 8) == 1 && text[0] == 'a';
            puts(ok ? "OK" : "FAIL edit control");
            PostQuitMessage(!ok);
        }
        return 0;
    case WM_TIMER:
    case WM_DESTROY:
        PostQuitMessage(2);
        return 0;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

int main(void)
{
    HINSTANCE instance = GetModuleHandleW(NULL);
    WNDCLASSW wc = {.lpfnWndProc = proc, .hInstance = instance, .lpszClassName = L"RestoreFocus"};
    HWND window;
    MSG msg;
    setbuf(stdout, NULL);
    if (!RegisterClassW(&wc)) return 2;
    window = CreateWindowW(wc.lpszClassName, L"Restore focus test", WS_OVERLAPPEDWINDOW,
                           100, 70, 420, 200, NULL, NULL, instance, NULL);
    if (!window) return 2;
    edit = CreateWindowW(L"EDIT", L"", WS_CHILD | WS_VISIBLE | WS_BORDER, 10, 10, 350, 72,
                         window, (HMENU)1, instance, NULL);
    if (!edit || !SetTimer(window, 1, 30000, NULL)) return 2;
    ShowWindow(window, SW_SHOW);
    SetFocus(edit);
    if (GetFocus() != edit) return 2;
    puts("ready");
    while (GetMessageW(&msg, NULL, 0, 0) > 0)
    {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    return (int)msg.wParam;
}
