/* Same edit and paint contract as the WinForms and WPF probes. */
#include <windows.h>

static HWND edit;
static BOOL matched;

static LRESULT CALLBACK proc(HWND window, UINT message, WPARAM wp, LPARAM lp)
{
    switch (message)
    {
    case WM_CREATE:
        edit = CreateWindowW(L"EDIT", L"", WS_CHILD | WS_VISIBLE | WS_BORDER,
                             0, 0, 600, 42, window, NULL, NULL, NULL);
        return edit ? 0 : -1;
    case WM_SETFOCUS:
        SetFocus(edit);
        return 0;
    case WM_COMMAND:
        if (HIWORD(wp) == EN_CHANGE && (HWND)lp == edit)
        {
            WCHAR text[32];
            GetWindowTextW(edit, text, 32);
            matched = !lstrcmpW(text, L"transom42");
            InvalidateRect(window, NULL, TRUE);
        }
        return 0;
    case WM_PAINT:
    {
        PAINTSTRUCT ps;
        HDC dc = BeginPaint(window, &ps);
        HBRUSH brush = CreateSolidBrush(matched ? RGB(191, 70, 64) : RGB(25, 165, 143));
        FillRect(dc, &ps.rcPaint, brush);
        DeleteObject(brush);
        EndPaint(window, &ps);
        return 0;
    }
    case WM_DESTROY:
        PostQuitMessage(matched ? 0 : 1);
        return 0;
    }
    return DefWindowProcW(window, message, wp, lp);
}

int WINAPI WinMain(HINSTANCE instance, HINSTANCE previous, LPSTR line, int show)
{
    MSG message;
    HWND window;
    WNDCLASSW cls = {0};
    cls.lpfnWndProc = proc;
    cls.hInstance = instance;
    cls.lpszClassName = L"FrameworkProbe";
    if (!RegisterClassW(&cls)) return 2;
    window = CreateWindowW(cls.lpszClassName, L"Transom Win32", WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN,
                           50, 50, 720, 500, NULL, NULL, instance, NULL);
    if (!window) return 3;
    ShowWindow(window, SW_SHOW);
    SetForegroundWindow(window);
    SetFocus(edit);
    while (GetMessageW(&message, NULL, 0, 0) > 0)
    {
        if (message.message == WM_KEYUP && message.wParam == VK_ESCAPE)
            DestroyWindow(window);
        else
        {
            TranslateMessage(&message);
            DispatchMessageW(&message);
        }
    }
    return message.wParam;
}
