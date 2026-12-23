/* GetMenuItemRect on a menu bar with owner-drawn items asks the window for their size: it must not hold a lock then. */
#include <windows.h>
#include <stdio.h>
static int measured;
static LRESULT CALLBACK proc(HWND h, UINT m, WPARAM w, LPARAM l)
{
    if (m == WM_MEASUREITEM) { RECT r; GetWindowRect(h, &r); SendMessageW(h, WM_NULL, 0, 0); ((MEASUREITEMSTRUCT *)l)->itemWidth = 70; ((MEASUREITEMSTRUCT *)l)->itemHeight = 25; measured++; return TRUE; }
    return DefWindowProcW(h, m, w, l);
}
int main(void)
{
    WNDCLASSW c = {0}; HMENU bar = CreateMenu(); HWND h; RECT r = {0}, w; BOOL ok; int i;
    c.lpfnWndProc = proc; c.lpszClassName = L"menurect"; RegisterClassW(&c);
    for (i = 0; i < 3; i++) AppendMenuW(bar, MF_OWNERDRAW | MF_POPUP, (UINT_PTR)CreatePopupMenu(), (WCHAR *)(INT_PTR)(i + 1));
    h = CreateWindowW(L"menurect", L"x", WS_OVERLAPPEDWINDOW, 50, 50, 500, 300, 0, bar, 0, 0);
    ok = GetMenuItemRect(h, bar, 1, &r); GetWindowRect(h, &w);
    printf("%d %ld,%ld-%ld,%ld measured %d\n", ok, r.left - w.left, r.top - w.top, r.right - w.left, r.bottom - w.top, measured);
    ok = ok && measured && r.right - r.left >= 70 && !GetMenuItemRect(h, bar, 7, &r);
    puts(ok ? "CHECK OK" : "CHECK FAILED"); return !ok;
}
