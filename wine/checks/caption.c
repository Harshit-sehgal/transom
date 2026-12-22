/* caption: print the window tree parts around WinUI's caption buttons and pixel values, every 100 ms for 25 s */
#include <stdio.h>
#include <windows.h>
static char old[900];
static BOOL CALLBACK kid(HWND h,LPARAM l){WCHAR c[80];GetClassNameW(h,c,80);if(wcsstr(c,L"Reunion")){*(HWND*)l=h;return FALSE;}return TRUE;}
static BOOL CALLBACK top(HWND h,LPARAM l){HWND k=0;EnumChildWindows(h,kid,(LPARAM)&k);if(k){*(HWND*)l=k;return FALSE;}return TRUE;}
int main(void){DWORD t0=GetTickCount();setvbuf(stdout,0,_IONBF,0);while(GetTickCount()-t0<25000){HWND k=0;EnumWindows(top,(LPARAM)&k);if(k){char b[900];int n=0;for(HWND w=k;w&&w!=GetDesktopWindow();w=GetAncestor(w,GA_PARENT)){WCHAR c[80];RECT r;GetClassNameW(w,c,80);GetWindowRect(w,&r);
 HDC d=GetDCEx(w,0,DCX_CACHE);RECT q;GetWindowRect(k,&q);POINT p={(q.left+q.right)/2,q.top+5};ScreenToClient(w,&p);COLORREF x=GetPixel(d,p.x,p.y);ReleaseDC(w,d);
 n+=sprintf(b+n,"  %p %ls st %lx ex %lx %s (%ld,%ld %ldx%ld) pix %lx brush %p props %p %p\n",w,c,GetWindowLongW(w,GWL_STYLE),GetWindowLongW(w,GWL_EXSTYLE),IsWindowVisible(w)?"VIS":"hid",r.left,r.top,r.right-r.left,r.bottom-r.top,x,(void*)GetClassLongPtrW(w,GCLP_HBRBACKGROUND),GetPropW(w,L"__wine_dcomp_window_is_topmost_composed"),0);}
 if(strcmp(b,old)){printf("CAP %lu\n%s",GetTickCount()-t0,b);strcpy(old,b);}}Sleep(50);}return 0;}
