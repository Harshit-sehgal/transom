/* A tab is added to a tab control that has no tab selected. Windows does not send TCN_SELCHANGING or TCN_SELCHANGE for it.
 * WinSCP asked for the page of the new tab when it got them, before there was one, and showed "Invalid access to memory". */
#include <windows.h>
#include <commctrl.h>
#include <stdio.h>
static int told;
static LRESULT CALLBACK proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    if (msg == WM_NOTIFY && (((NMHDR *)lp)->code == TCN_SELCHANGE || ((NMHDR *)lp)->code == TCN_SELCHANGING)) told++;
    return DefWindowProcA(hwnd, msg, wp, lp);
}
int main(void)
{
    WNDCLASSA wc = {0, proc, 0, 0, NULL, NULL, NULL, NULL, NULL, "tabinsert"};
    TCITEMA item = {TCIF_TEXT, 0, 0, (char *)"tab"};
    HWND parent, tab;
    InitCommonControls();
    RegisterClassA(&wc);
    parent = CreateWindowA("tabinsert", NULL, WS_POPUP, 0, 0, 300, 100, NULL, NULL, NULL, NULL);
    tab = CreateWindowA(WC_TABCONTROLA, NULL, WS_CHILD, 0, 0, 300, 100, parent, NULL, NULL, NULL);
    if (!tab || SendMessageA(tab, TCM_INSERTITEMA, 0, (LPARAM)&item)) { puts("FAIL no tab control"); return 1; }
    SendMessageA(tab, TCM_SETCURSEL, -1, 0);
    told = 0;
    SendMessageA(tab, TCM_INSERTITEMA, 1, (LPARAM)&item);
    puts(told ? "FAIL the parent is told of a new selection" : "CHECK OK");
    return !!told;
}
