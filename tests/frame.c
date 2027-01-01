/* A custom-caption editor with a real non-client resize border. */
#define UNICODE
#include <windows.h>
#include <dwmapi.h>
#include <stdio.h>

static LRESULT CALLBACK proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    if (msg == WM_NCCALCSIZE)
    {
        InflateRect((RECT *)lp, -6, -6);
        return 0;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

static COLORREF edge(HWND hwnd)
{
    HDC dc;
    COLORREF color;
    RedrawWindow(hwnd, NULL, NULL, RDW_UPDATENOW | RDW_FRAME | RDW_INVALIDATE);
    dc = GetWindowDC(hwnd);
    color = GetPixel(dc, 3, 40);
    ReleaseDC(hwnd, dc);
    printf("edge %08lx\n", color);
    return color;
}

int main(int argc, char **argv)
{
    WNDCLASSW cls = {.lpfnWndProc = proc, .lpszClassName = L"TransomFrame",
                     .hbrBackground = (HBRUSH)GetStockObject(BLACK_BRUSH),
                     .hInstance = GetModuleHandleW(NULL)};
    HWND window;
    COLORREF values[] = {RGB(18, 24, 31), 0, 0xffffffff}, read;
    unsigned i;
    if (argc > 1)
    {
        DWORD color;
        BOOL opaque;
        if (FAILED(DwmGetColorizationColor(&color, &opaque)) || color != 0xffaa00cc) return 7;
    }
    if (!RegisterClassW(&cls)) return 1;
    window = CreateWindowW(cls.lpszClassName, L"Test frame", WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                           80, 80, 360, 260, NULL, NULL, cls.hInstance, NULL);
    if (!window) return 2;
    if (edge(window) != RGB(32,32,32)) return 3;
    for (i = 0; i < 3; i++)
    {
        if (FAILED(DwmSetWindowAttribute(window, 34, &values[i], sizeof(COLORREF)))) return 4;
        if (FAILED(DwmGetWindowAttribute(window, 34, &read, sizeof(read))) || read != values[i]) return 5;
        if (edge(window) != (i == 2 ? RGB(32,32,32) : values[i])) return 6;
    }
    DestroyWindow(window);
    puts("frame passed");
    return 0;
}
