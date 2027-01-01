/* Report the real foreground EDIT control and the text in both windows. */
#include <stdio.h>
#include <string.h>
#include <windows.h>

static HWND windows[2], edits[2];

/* Record only the keys used by the two synthetic Compose sequences. */
static void report_scan(const char *route, UINT scan, BOOL released)
{
    if (scan == 0x15c || scan == 0x28 || scan == 0x0d || scan == 0x12)
        printf("input-%s\t%03x%c\n", route, scan, released ? '-' : '+');
}

static LRESULT CALLBACK window_proc(HWND window, UINT message, WPARAM wp, LPARAM lp)
{
    if (message == WM_ACTIVATE && LOWORD(wp) != WA_INACTIVE)
        SetFocus(GetDlgItem(window, 1));
    if (message == WM_SETFOCUS)
    {
        SetFocus(GetDlgItem(window, 1));
        return 0;
    }
    if (message == WM_PAINT)
    {
        COLORREF color = window == windows[0] ? RGB(25, 165, 143) : RGB(191, 70, 64);
        HBRUSH brush = CreateSolidBrush(color);
        PAINTSTRUCT paint;
        BeginPaint(window, &paint);
        FillRect(paint.hdc, &paint.rcPaint, brush);
        EndPaint(window, &paint);
        DeleteObject(brush);
        return 0;
    }
    if (message == WM_DESTROY)
    {
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(window, message, wp, lp);
}

static void report_state(void)
{
    static char previous[300];
    char text[2][128], state[300];
    HWND foreground = GetForegroundWindow(), focused = GetFocus();
    char active = '-';

    for (int i = 0; i < 2; i++)
    {
        WCHAR value[32];
        GetWindowTextW(edits[i], value, ARRAYSIZE(value));
        WideCharToMultiByte(CP_UTF8, 0, value, -1, text[i], sizeof(text[i]), NULL, NULL);
        if (foreground == windows[i] && focused == edits[i]) active = 'A' + i;
    }
    snprintf(state, sizeof(state), "input-probe\t%c\t%s\t%s\n", active, text[0], text[1]);
    if (strcmp(previous, state))
    {
        strcpy(previous, state);
        fputs(state, stdout);
        fflush(stdout);
    }
}

int main(int argc, char **argv)
{
    BOOL queue_altgr = argc == 2 && !strcmp(argv[1], "--queue-altgr");
    HINSTANCE instance = GetModuleHandleW(NULL);
    WNDCLASSW cls = {.lpfnWndProc = window_proc, .hInstance = instance,
                     .hbrBackground = (HBRUSH)(COLOR_WINDOW + 1), .lpszClassName = L"InputProbe"};
    const WCHAR *titles[] = {L"Transom Input A", L"Transom Input B"};
    MSG message;
    int status;
    RAWINPUTDEVICE keyboard = {1, 6, 0, NULL}; /* foreground only */

    if (!RegisterClassW(&cls)) return 1;
    /* Neither window can cover the other's entire client area. */
    for (int i = 0; i < 2; i++)
    {
        windows[i] = CreateWindowW(cls.lpszClassName, titles[i], WS_OVERLAPPEDWINDOW,
                                   80 + 550 * i, 200, 520 - 60 * i, 180 + 40 * i,
                                   NULL, NULL, instance, NULL);
        if (!windows[i]) return 2;
        edits[i] = CreateWindowW(L"EDIT", L"", WS_CHILD | WS_VISIBLE | WS_BORDER | ES_AUTOHSCROLL,
                                 20, 20, 400, 36, windows[i], (HMENU)1, instance, NULL);
        if (!edits[i]) return 3;
        SendMessageW(edits[i], EM_SETLIMITTEXT, 31, 0);
        ShowWindow(windows[i], SW_SHOW);
    }
    /* A sent focus message can be handled within GetMessageW itself. */
    if (!RegisterRawInputDevices(&keyboard, 1, sizeof(keyboard))) return 7;
    if (!SetTimer(NULL, 0, 50, NULL)) return 6;
    report_state();
    while ((status = GetMessageW(&message, NULL, 0, 0)) > 0)
    {
        if (message.message == WM_INPUT)
        {
            RAWINPUT raw;
            UINT size = sizeof(raw);
            if (GetRawInputData((HRAWINPUT)message.lParam, RID_INPUT, &raw, &size, sizeof(raw.header)) != (UINT)-1 &&
                raw.header.dwType == RIM_TYPEKEYBOARD)
                report_scan("raw", raw.data.keyboard.MakeCode | ((raw.data.keyboard.Flags & RI_KEY_E0) ? 0x100 : 0),
                            raw.data.keyboard.Flags & RI_KEY_BREAK);
        }
        if (message.message == WM_KEYDOWN || message.message == WM_KEYUP)
            report_scan("key", (message.lParam >> 16) & 0x1ff, message.message == WM_KEYUP);
        if (queue_altgr && message.message == WM_KEYDOWN && ((message.lParam >> 16) & 0x1ff) == 0x138)
        {
            /* Let each burst (at most 12 events at 35 ms) queue up before translation. */
            puts("input-queued-altgr");
            fflush(stdout);
            Sleep(600);
        }
        if (message.message == WM_KEYUP && message.wParam == VK_ESCAPE)
        {
            fflush(stdout);
            DestroyWindow(windows[0]);
            DestroyWindow(windows[1]);
            return 0;
        }
        TranslateMessage(&message);
        DispatchMessageW(&message);
        report_state();
    }
    return status < 0 ? 4 : 5;
}
