/* A program reads a toolbar button with TB_GETBUTTON into a structure that is not zeroed. Windows clears all reserved
 * bytes. MFC compares the whole structure and inserts the button again, with an empty name, when it looks different. */
#include <windows.h>
#include <commctrl.h>
#include <stdio.h>
int main(void)
{
    TBBUTTON b = {I_IMAGENONE, 100, TBSTATE_ENABLED, BTNS_BUTTON}, got;
    HWND tb; int i, bad = 0;
    InitCommonControls();
    tb = CreateWindowExA(0, TOOLBARCLASSNAMEA, NULL, WS_POPUP, 0, 0, 200, 30, NULL, NULL, NULL, NULL);
    SendMessageA(tb, TB_BUTTONSTRUCTSIZE, sizeof(b), 0);
    if (!tb || !SendMessageA(tb, TB_ADDBUTTONSA, 1, (LPARAM)&b)) { puts("FAIL no toolbar"); return 1; }
    memset(&got, 0xcc, sizeof(got));
    if (!SendMessageA(tb, TB_GETBUTTON, 0, (LPARAM)&got)) { puts("FAIL TB_GETBUTTON"); return 1; }
    for (i = 0; i < sizeof(got.bReserved); i++) bad |= got.bReserved[i];
    puts(bad ? "FAIL reserved bytes are not cleared" : "CHECK OK");
    return !!bad;
}
