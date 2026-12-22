/* winstate X Y: foreground, focus, capture, window at a point, and whether each visible window answers messages */
#include <stdio.h>
#include <stdlib.h>
#include <windows.h>
static void one(const char *w,HWND h){WCHAR c[80]=L"";GetClassNameW(h,c,80);printf("%s %p [%ls] enabled %d\n",w,h,c,IsWindowEnabled(h));}
static BOOL CALLBACK cb(HWND h,LPARAM l){DWORD_PTR r;WCHAR c[80];DWORD p;if(!IsWindowVisible(h))return TRUE;GetClassNameW(h,c,80);RECT rc;GetWindowRect(h,&rc);
 LRESULT ok=SendMessageTimeoutW(h,WM_NULL,0,0,SMTO_NORMAL,1500,&r);
 printf("  %p tid %lx [%ls] (%ld,%ld) %ldx%ld ex %lx enabled %d owner %p answers %s\n",h,GetWindowThreadProcessId(h,&p),c,rc.left,rc.top,rc.right-rc.left,rc.bottom-rc.top,GetWindowLongW(h,GWL_EXSTYLE),IsWindowEnabled(h),GetWindow(h,GW_OWNER),ok?"yes":"NO");return TRUE;}
int main(int n,char**a){POINT p={atoi(a[1]),atoi(a[2])};GUITHREADINFO g={sizeof(g)};DWORD pid;HWND f=GetForegroundWindow();setvbuf(stdout,0,_IONBF,0);
 one("foreground",f);GetGUIThreadInfo(GetWindowThreadProcessId(f,&pid),&g);one("active",g.hwndActive);one("focus",g.hwndFocus);one("capture",g.hwndCapture);one("at point",WindowFromPoint(p));
 EnumWindows(cb,0);return 0;}
