/* SC_MAXIMIZE sent to a hidden window that is maximized already leaves it hidden (Aside crashed at every start with a
 * remembered maximized window); all other ways to maximize still show the window. */
#include <windows.h>
#include <stdio.h>
static int bad;
#define CHECK(x) do { if (!(x)) { bad++; printf("FAIL line %d: %s\n", __LINE__, #x); } } while (0)
int main(void)
{
    WNDCLASSA wc = {0, DefWindowProcA, 0, 0, NULL, NULL, NULL, NULL, NULL, "maxhidden"}; HWND w;
    RegisterClassA(&wc);
    w = CreateWindowA("maxhidden", "", WS_OVERLAPPEDWINDOW | WS_MAXIMIZE, 10, 10, 300, 200, 0, 0, 0, 0);
    SendMessageA(w, WM_SYSCOMMAND, SC_MAXIMIZE, 0); CHECK(!IsWindowVisible(w)); CHECK(IsZoomed(w)); CHECK(GetActiveWindow() != w);
    ShowWindow(w, SW_SHOWMAXIMIZED); CHECK(IsWindowVisible(w)); CHECK(IsZoomed(w)); CHECK(GetActiveWindow() == w);
    SendMessageA(w, WM_SYSCOMMAND, SC_RESTORE, 0); CHECK(!IsZoomed(w));
    SendMessageA(w, WM_SYSCOMMAND, SC_MAXIMIZE, 0); CHECK(IsZoomed(w)); DestroyWindow(w);
    w = CreateWindowA("maxhidden", "", WS_OVERLAPPEDWINDOW, 10, 10, 300, 200, 0, 0, 0, 0);
    SendMessageA(w, WM_SYSCOMMAND, SC_MAXIMIZE, 0); CHECK(IsWindowVisible(w)); CHECK(IsZoomed(w));
    printf(bad ? "%d failed\n" : "maximize ok\n", bad); return !!bad;
}
