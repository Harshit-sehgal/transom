/* give Dia's window the styles of a normal main window (resize, minimize, maximize), to test what its sign-in window does not allow */
#include <windows.h>
#include <stdio.h>
BOOL CALLBACK cb(HWND h,LPARAM l){char t[99];GetWindowTextA(h,t,99);if(IsWindowVisible(h)&&!strcmp(t,"Dia")){LONG s=GetWindowLongW(h,GWL_STYLE);
 printf("window %p style %08lx",h,s);SetWindowLongW(h,GWL_STYLE,s|WS_THICKFRAME|WS_MINIMIZEBOX|WS_MAXIMIZEBOX|WS_SYSMENU);SetWindowPos(h,0,0,0,0,0,SWP_NOMOVE|SWP_NOSIZE|SWP_NOZORDER|SWP_NOACTIVATE|SWP_FRAMECHANGED);printf(" -> %08lx\n",GetWindowLongW(h,GWL_STYLE));}return 1;}
int main(void){EnumWindows(cb,0);return 0;}
