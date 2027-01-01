/* Report only events delivered by Shell_NotifyIcon to our Windows callback. */
#define UNICODE
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>

static LRESULT CALLBACK callback(HWND hwnd, UINT msg, WPARAM id, LPARAM event)
{
    if (msg == WM_APP && id == 42)
    {
        if (event == WM_LBUTTONUP || event == WM_RBUTTONUP)
        {
            FILE *file = fopen(event == WM_LBUTTONUP ? "activated" : "context", "w");
            if (!file) ExitProcess(2);
            fclose(file);
            if (event == WM_RBUTTONUP) PostQuitMessage(0);
        }
        return 0;
    }
    return DefWindowProcW(hwnd, msg, id, event);
}

int main(void)
{
    WNDCLASSW cls = {.lpfnWndProc = callback, .lpszClassName = L"TrayProbe",
                     .hInstance = GetModuleHandleW(NULL)};
    NOTIFYICONDATAW icon = {.cbSize = sizeof(icon), .uID = 42,
        .uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP, .uCallbackMessage = WM_APP};
    MSG msg;
    if (!RegisterClassW(&cls)) return 1;
    icon.hWnd = CreateWindowW(cls.lpszClassName, L"", 0, 0, 0, 0, 0, NULL, NULL, cls.hInstance, NULL);
    icon.hIcon = LoadIconW(NULL, IDI_APPLICATION);
    lstrcpyW(icon.szTip, L"Transom \u2605");
    if (!icon.hWnd || !Shell_NotifyIconW(NIM_ADD, &icon)) return 1;
    icon.uFlags = NIF_INFO;
    lstrcpyW(icon.szInfoTitle, L"Test notification");
    lstrcpyW(icon.szInfo, L"<document> saved");
    if (!Shell_NotifyIconW(NIM_MODIFY, &icon)) return 3;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) DispatchMessageW(&msg);
    Shell_NotifyIconW(NIM_DELETE, &icon);
    return 0;
}
