/* A program makes a window, and only then says that it is aware of the DPI. Avalonia does so: it makes its main window
 * from the procedure of the early one. That procedure has to run with the awareness of the process, not as unaware. */
#include <windows.h>
#include <stdio.h>
static int seen = -1;
static LRESULT CALLBACK proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    if (msg == WM_USER) seen = GetAwarenessFromDpiAwarenessContext(GetThreadDpiAwarenessContext());
    return DefWindowProcA(hwnd, msg, wp, lp);
}
int main(void)
{
    WNDCLASSA wc = {0, proc, 0, 0, NULL, NULL, NULL, NULL, NULL, "latedpi"};
    MSG msg; HWND hwnd; int posted;
    RegisterClassA(&wc);
    hwnd = CreateWindowA("latedpi", NULL, 0, 0, 0, 0, 0, NULL, NULL, NULL, NULL);
    if (!SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)) { puts("FAIL cannot set the awareness"); return 1; }
    PostMessageA(hwnd, WM_USER, 0, 0);
    while (seen == -1 && GetMessageA(&msg, NULL, 0, 0)) DispatchMessageA(&msg);
    posted = seen;
    SendMessageA(hwnd, WM_USER, 0, 0);
    if (posted != DPI_AWARENESS_PER_MONITOR_AWARE || seen != DPI_AWARENESS_PER_MONITOR_AWARE)
    {
        printf("FAIL awareness in the procedure is %d (posted) and %d (sent), not 2\n", posted, seen);
        return 1;
    }
    puts("CHECK OK");
    return 0;
}
