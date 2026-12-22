/* Windows App SDK windows: ask for the AppWindow of a window and its title bar, close the window, again and again.
 * Run inside Dia's package (bin/appwin), it uses the Microsoft.UI.Windowing.dll shipped there. Result = number of failures. */
#define COBJMACROS
#include <windows.h>
#include <stdio.h>
#include <roapi.h>
#include <winstring.h>
typedef struct O { void **v; } O;
#define V(o,n) ((o)->v[n])
#define QI(o,i,p) ((HRESULT(WINAPI*)(O*,const GUID*,O**))V(o,0))(o,i,p)
#define REL(o) ((ULONG(WINAPI*)(O*))V(o,2))(o)
static const GUID S_win={0x3c315c24,0xd540,0x5d72,{0xb5,0x18,0xb2,0x26,0xb8,0x36,0x27,0xcb}};
static const GUID S_dq={0xf18d6145,0x722b,0x593d,{0xbc,0xf2,0xa6,0x1e,0x71,0x3f,0x00,0x37}};
static HRESULT fac(const WCHAR *n,const GUID *g,O **o){HSTRING s;HRESULT h;WindowsCreateString(n,wcslen(n),&s);h=RoGetActivationFactory(s,g,(void**)o);WindowsDeleteString(s);return h;}
static FILE *f;
#define P(...) (fprintf(f,__VA_ARGS__),fflush(f))
static void pump(void){MSG m;while(PeekMessageW(&m,0,0,0,PM_REMOVE)){TranslateMessage(&m);DispatchMessageW(&m);}}
int main(int c,char **a)
{
    WNDCLASSW wc={.lpfnWndProc=DefWindowProcW,.lpszClassName=L"appwin"}; O *sw=0,*dq=0,*ctl=0; int i,k,bad=0; HRESULT h; HMODULE core;
    f=fopen("C:\\users\\Public\\appwin.out","w"); RoInitialize(RO_INIT_SINGLETHREADED); RegisterClassW(&wc);
    h=fac(L"Microsoft.UI.Dispatching.DispatcherQueueController",&S_dq,&dq); P("dispatcher %#lx\n",h); if(h) return 1;
    h=((HRESULT(WINAPI*)(O*,O**))V(dq,7))(dq,&ctl); P("on this thread %#lx\n",h);
    h=fac(L"Microsoft.UI.Windowing.AppWindow",&S_win,&sw); P("windowing %#lx\n",h); if(h) return 1;
    core=GetModuleHandleW(L"Microsoft.UI.Windowing.Core.dll");
    for(i=0;i<200;i++)
    {
        HWND w=CreateWindowW(L"appwin",L"t",WS_OVERLAPPEDWINDOW|(i&1?WS_VISIBLE:0),10,10,300,200,0,0,0,0); O *win=0,*tb[3]={0};
        h=((HRESULT(WINAPI*)(O*,UINT64,O**))V(sw,9))(sw,(UINT64)(ULONG_PTR)w,&win);
        if(h||!win){P("round %d: window %#lx\n",i,h);bad++;DestroyWindow(w);continue;}
        for(k=0;k<3;k++)
        {
            h=((HRESULT(WINAPI*)(O*,O**))V(win,16))(win,&tb[k]);
            if(h||!tb[k]){P("round %d.%d: title bar %#lx\n",i,k,h);bad++;break;}
            if(!i&&!k) P("core %p title bar %p vtable %p\n",core,tb[k],tb[k]->v);
            if(i%3==1) {REL(tb[k]);tb[k]=0;}
            if(i%3==2) pump();
        }
        if(i%4<2){DestroyWindow(w);w=0;pump();}
        for(k=0;k<3;k++) if(tb[k]) REL(tb[k]);
        REL(win); if(w) DestroyWindow(w); pump();
        if(i%50==49) P("%d rounds\n",i+1);
    }
    P("done, %d failures\n",bad); fclose(f); ExitProcess(bad);
}
