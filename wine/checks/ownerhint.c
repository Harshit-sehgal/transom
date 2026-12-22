/* Creating, moving or hiding a window must not call into the window that happens to lie under its corner:
 * WinUI's input code ends the program when it is entered again in the middle of its own work. */
#include <windows.h>
#include <stdio.h>
static int hits;
static LRESULT CALLBACK proc(HWND h,UINT m,WPARAM w,LPARAM l){ if(m==WM_NCHITTEST) hits++; return DefWindowProcA(h,m,w,l); }
int main(void)
{
    WNDCLASSA c={0}; HWND big,h; MSG m; int i,bad;
    c.lpfnWndProc=proc; c.lpszClassName="big"; RegisterClassA(&c); c.lpfnWndProc=DefWindowProcA; c.lpszClassName="small"; RegisterClassA(&c);
    big=CreateWindowA("big","big",WS_POPUP|WS_VISIBLE,0,0,600,400,0,0,0,0);
    SetCursorPos(1000,800);
    for(i=0;i<20;i++){ while(PeekMessageA(&m,0,0,0,PM_REMOVE)) DispatchMessageA(&m); Sleep(10); }
    hits=0; if(WindowFromPoint((POINT){50,50})!=big||!hits){puts("FAIL: the test window is not there");return 1;}
    hits=0; h=CreateWindowA("small","helper",WS_OVERLAPPEDWINDOW,50,50,10,10,0,0,0,0); i=hits;
    SetWindowPos(h,0,80,80,20,20,SWP_NOACTIVATE|SWP_NOZORDER); DestroyWindow(h);
    bad=hits!=0; printf("%s: %d hit tests sent by creating, %d by moving and destroying\n",bad?"FAIL":"ok",i,hits-i); return bad;
}
