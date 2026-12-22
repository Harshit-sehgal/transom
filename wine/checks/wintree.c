/* wintree: list every window of the session with class, title, owner process, styles, rect */
#include <stdio.h>
#include <windows.h>
static void show(HWND h,int d){WCHAR c[80],t[80];RECT r;DWORD p,tid=GetWindowThreadProcessId(h,&p);GetClassNameW(h,c,80);t[0]=0;InternalGetWindowText(h,t,80);GetWindowRect(h,&r);
 printf("%*s%p pid %lx tid %lx [%ls] \"%ls\" st %08lx ex %08lx %s (%ld,%ld) %ldx%ld\n",d*2,"",h,p,tid,c,t,GetWindowLongW(h,GWL_STYLE),GetWindowLongW(h,GWL_EXSTYLE),IsWindowVisible(h)?"VIS":"hid",r.left,r.top,r.right-r.left,r.bottom-r.top);
 if(GetWindowLongW(h,GWL_EXSTYLE)&WS_EX_LAYERED){COLORREF k=0;BYTE a=0;DWORD f=0;BOOL ok=GetLayeredWindowAttributes(h,&k,&a,&f);printf("%*s  layered: set %d alpha %d flags %lx\n",d*2,"",ok,a,f);}
 {HRGN g=CreateRectRgn(0,0,0,0);RECT b={0};int t=GetWindowRgn(h,g);if(t){GetRgnBox(g,&b);printf("%*s  region type %d (%ld,%ld)-(%ld,%ld)\n",d*2,"",t,b.left,b.top,b.right,b.bottom);}DeleteObject(g);}
 for(HWND k=GetWindow(h,GW_CHILD);k;k=GetWindow(k,GW_HWNDNEXT))show(k,d+1);}
static BOOL CALLBACK cb(HWND h,LPARAM l){show(h,0);return TRUE;}
int main(void){setvbuf(stdout,0,_IONBF,0);EnumWindows(cb,0);puts("-- message-only");for(HWND k=0;(k=FindWindowExW(HWND_MESSAGE,k,0,0));)show(k,1);return 0;}
