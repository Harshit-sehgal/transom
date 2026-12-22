/* Windows App SDK windows: what the main window of a browser does with them.
 * Run inside Dia's package (bin/appwin browserwin), it uses the Microsoft.UI.Windowing.dll shipped there. Result = number of failures. */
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

static int bad; static const GUID T2={0x86faed38,0x748a,0x5b4b,{0x9c,0xcf,0x3b,0xa0,0x49,0x6c,0x90,0x41}},T3={0x07146e74,0x0410,0x5597,{0xab,0xa7,0x1a,0xf2,0x76,0xd2,0xae,0x07}},
 OP={0x21693970,0x4f4c,0x5172,{0x9e,0x9d,0x68,0x2a,0x2d,0x17,0x48,0x84}},OP3={0x55d26138,0x4c38,0x57e7,{0xa0,0xc1,0xd4,0x67,0xb7,0x74,0xdb,0x8c}},
 W2={0x6cd41292,0x794c,0x5cac,{0x89,0x61,0x21,0x0d,0x01,0x2c,0x6e,0xbc}},W4={0x383bfb91,0xea29,0x5414,{0x80,0xcd,0x6c,0x76,0xd9,0x81,0xeb,0x31}},
 DS={0x02ab4926,0x211e,0x5d49,{0x8e,0x4b,0x2a,0xf1,0x93,0xda,0xed,0x09}},NS={0x7d0b775c,0x1903,0x5dc7,{0xbd,0x2f,0x7a,0x4b,0x31,0xf0,0xcf,0xf2}};
typedef struct {int x,y,w,h;} R4; typedef struct {int a,b;} I2;
#define C0(o,n) ((HRESULT(WINAPI*)(O*))V(o,n))(o)
#define C1(o,n,T,a) ((HRESULT(WINAPI*)(O*,T))V(o,n))(o,a)
#define C2(o,n,T,a,U,b) ((HRESULT(WINAPI*)(O*,T,U))V(o,n))(o,a,b)
#define H(t,e) do{HRESULT r_=(e);P("%s %-44s %#lx\n",r_?"FAIL":"ok  ",t,r_);if(r_)bad++;pump();}while(0)
#define OK(c,...) do{int r_=!!(c);P("%s ",r_?"ok  ":"FAIL");P(__VA_ARGS__);P("\n");if(!r_)bad++;}while(0)
static void settle(int ms){DWORD t=GetTickCount();while(GetTickCount()-t<ms){pump();Sleep(10);}}
int main(void)
{
    WNDCLASSW wc={.lpfnWndProc=DefWindowProcW,.lpszClassName=L"browserwin"}; O *sw=0,*dq=0,*ctl=0,*win=0,*w2=0,*w4=0,*tb=0,*t2=0,*t3=0,*pr=0,*op=0,*op3=0,*ds=0,*da=0,*ns=0,*nc=0; int i; RECT r; HWND w;
    f=fopen("C:\\users\\Public\\appwin.out","w"); RoInitialize(RO_INIT_SINGLETHREADED); RegisterClassW(&wc);
    H("dispatcher",fac(L"Microsoft.UI.Dispatching.DispatcherQueueController",&S_dq,&dq)); H("queue on this thread",C1(dq,7,O**,&ctl));
    H("AppWindow factory",fac(L"Microsoft.UI.Windowing.AppWindow",&S_win,&sw)); H("DisplayArea factory",fac(L"Microsoft.UI.Windowing.DisplayArea",&DS,&ds)); H("InputNonClientPointerSource factory",fac(L"Microsoft.UI.Input.InputNonClientPointerSource",&NS,&ns));
    w=CreateWindowW(L"browserwin",L"t",WS_OVERLAPPEDWINDOW|WS_VISIBLE,50,50,900,600,0,0,0,0); settle(300);
    H("AppWindow of the window",C2(sw,9,UINT64,(UINT64)(ULONG_PTR)w,O**,&win)); if(!win) goto end;
    QI(win,&W2,&w2); QI(win,&W4,&w4); OK(w2&&w4,"AppWindow2, AppWindow4");
    H("title bar",C1(win,16,O**,&tb)); QI(tb,&T2,&t2); QI(tb,&T3,&t3); OK(t2&&t3,"title bar 2, title bar 3");
    H("put ExtendsContentIntoTitleBar",C1(tb,25,BYTE,1)); settle(200); {BYTE b=0;C1(tb,24,BYTE*,&b);OK(b,"extends: %d",b);}
    GetClientRect(w,&r); {I2 s={0};POINT p={0,0};RECT q;C1(w2,6,I2*,&s);ClientToScreen(w,&p);GetWindowRect(w,&q);OK(s.a==r.right&&s.b==r.bottom,"client size %dx%d, really %ldx%ld",s.a,s.b,r.right,r.bottom);OK(p.y-q.top<=8,"content starts at the top of the window (%ld px below)",p.y-q.top);}
    for(i=6;i<=34;i++) if(i<24||i==26||i==27||i>=31){ if((i%2)!=(i>=31)) H("put a colour back to default",C1(tb,i,void*,NULL)); else {void *x=(void*)1; H("get a colour",C1(tb,i,void**,&x));} }
    {int h=0,l=-1,q=-1;C1(tb,28,int*,&h);C1(tb,35,int*,&l);C1(tb,36,int*,&q);OK(h>0&&q>0,"title bar height %d, left inset %d, right inset %d",h,l,q);}
    H("tall title bar",C1(t2,7,int,1)); {int h=0;settle(100);C1(tb,28,int*,&h);OK(h>=40,"tall height %d",h);} H("normal title bar",C1(t2,7,int,0)); H("dark title bar",C1(t3,7,int,2));
    {R4 d[2]={{0,0,300,32},{400,0,200,32}};H("SetDragRectangles",C2(tb,38,UINT32,2,R4*,d));settle(100);}
    H("non-client input source",C2(ns,6,UINT64,(UINT64)(ULONG_PTR)w,O**,&nc));
    if(nc){R4 d[1]={{10,0,200,32}},*g=0;UINT32 n=0;for(i=0;i<6;i++){char t[40];sprintf(t,"SetRegionRects kind %d",i);H(t,((HRESULT(WINAPI*)(O*,int,UINT32,R4*))V(nc,10))(nc,i,1,d));}
      H("GetRegionRects",((HRESULT(WINAPI*)(O*,int,UINT32*,R4**))V(nc,9))(nc,2,&n,&g));OK(n==1&&g&&g->w==200,"%u rect, width %d",n,g?g->w:0);H("ClearAllRegionRects",C0(nc,7));}
    {R4 d={120,90,800,500},q={0};H("MoveAndResize",C1(win,20,R4*,&d));settle(200);GetWindowRect(w,&r);OK(r.left==120&&r.top==90&&r.right==920&&r.bottom==590,"window at %ld,%ld %ldx%ld",r.left,r.top,r.right-r.left,r.bottom-r.top);(void)q;}
    H("get presenter",C1(win,12,O**,&pr)); QI(pr,&OP,&op); OK(op,"overlapped presenter");
    if(op){int st=-1;QI(op,&OP3,&op3);H("maximize",C0(op,19));settle(500);C1(op,18,int*,&st);OK(st==0&&IsZoomed(w),"state %d zoomed %d",st,IsZoomed(w));H("restore",C0(op,21));settle(500);C1(op,18,int*,&st);OK(st==2,"state %d",st);
      H("always on top",C1(op,9,BYTE,1));OK(GetWindowLongW(w,GWL_EXSTYLE)&WS_EX_TOPMOST,"topmost");H("not on top",C1(op,9,BYTE,0));H("not resizable",C1(op,17,BYTE,0));H("resizable",C1(op,17,BYTE,1));H("no title bar",C2(op,22,BYTE,1,BYTE,0));H("title bar again",C2(op,22,BYTE,1,BYTE,1));}
    H("full screen",C1(win,26,int,2)); settle(500); GetWindowRect(w,&r); OK(r.left<=0&&r.top<=0&&r.right>=GetSystemMetrics(SM_CXSCREEN)&&r.bottom>=GetSystemMetrics(SM_CYSCREEN),"covers the screen: %ld,%ld %ldx%ld",r.left,r.top,r.right-r.left,r.bottom-r.top);
    H("back to normal",C1(win,26,int,0)); settle(500); GetWindowRect(w,&r); OK(r.right-r.left==800&&r.bottom-r.top==500,"size %ldx%ld",r.right-r.left,r.bottom-r.top);
    H("small always-on-top window",C1(win,26,int,1)); settle(300); H("normal again",C1(win,26,int,0)); settle(300);
    H("hide",C0(win,18)); OK(!IsWindowVisible(w),"hidden"); H("show",C0(win,27)); OK(IsWindowVisible(w),"visible");
    H("display area",((HRESULT(WINAPI*)(O*,UINT64,int,O**))V(ds,9))(ds,(UINT64)(ULONG_PTR)w,1,&da)); if(da){R4 d={0};C1(da,9,R4*,&d);OK(d.w>0&&d.h>0,"work area %d,%d %dx%d",d.x,d.y,d.w,d.h);}
    {HSTRING s;WindowsCreateString(L"new title",9,&s);H("put title",C1(win,15,HSTRING,s));WCHAR t[20]=L"";GetWindowTextW(w,t,20);OK(!wcscmp(t,L"new title"),"title %ls",t);}
    H("destroy",C0(win,17)); settle(200); OK(!IsWindow(w),"window is gone");
end:P("done, %d failures\n",bad); fclose(f); ExitProcess(bad);
}
