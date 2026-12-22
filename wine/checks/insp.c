/* Windows Runtime base interfaces can be called across apartments: IInspectable, IActivationFactory, IWeakReferenceSource.
 * (Windows App SDK's RedirectActivationToAsync marshals IAppActivationArguments, whose proxy is built on IInspectable's.) */
#define COBJMACROS
#include <windows.h>
#include <stdio.h>
#include <initguid.h>
#include <roapi.h>
#include <winstring.h>
#include <activation.h>
static const GUID IID_WRS={0x00000038,0,0,{0xc0,0,0,0,0,0,0,0x46}},IID_WR={0x00000037,0,0,{0xc0,0,0,0,0,0,0,0x46}};
typedef struct{void *v;} A;
static A fac,wrs,wr; static const GUID *asked;
static HRESULT WINAPI QI(A *s,REFIID i,void **o){*o=0;
  if(s==&wr){if(!IsEqualGUID(i,&IID_IUnknown)&&!IsEqualGUID(i,&IID_WR))return E_NOINTERFACE;*o=s;return S_OK;}
  if(IsEqualGUID(i,&IID_IUnknown)||IsEqualGUID(i,&IID_IInspectable)||IsEqualGUID(i,&IID_IActivationFactory)){*o=&fac;return S_OK;}
  if(IsEqualGUID(i,&IID_WRS)){*o=&wrs;return S_OK;} return E_NOINTERFACE;}
static ULONG WINAPI R(A *s){return 2;}
static HRESULT WINAPI iids(A *s,ULONG *n,IID **p){*n=0;*p=0;return S_OK;}
static HRESULT WINAPI name(A *s,HSTRING *h){return WindowsCreateString(L"Check.Class",11,h);}
static HRESULT WINAPI trust(A *s,TrustLevel *t){*t=PartialTrust;return S_OK;}
static HRESULT WINAPI act(A *s,IInspectable **o){*o=(void*)&fac;return S_OK;}
static HRESULT WINAPI getref(A *s,void **o){*o=&wr;return S_OK;}
static HRESULT WINAPI resolve(A *s,REFIID i,void **o){return QI(&fac,i,o);}
static void *fv[]={QI,R,R,iids,name,trust,act},*sv[]={QI,R,R,getref},*wv[]={QI,R,R,resolve};
static IStream *st[4]; static HANDLE ready,quit; static HRESULT mh[4];
/* the arguments the app was started with, as a second start hands them to the first */
static const GUID S_AI={0x9d11e77f,0x9ea6,0x47af,{0xa6,0xec,0x46,0x78,0x4c,0x5b,0xa2,0x54}},ALL[7]={{0xcf651713,0xcd08,0x4fd8,{0xb6,0x97,0xa2,0x81,0xb6,0x54,0x4e,0x2e}},{0xfbc93e26,0xa14a,0x4b4f,{0x82,0xb0,0x33,0xbe,0xd9,0x20,0xaf,0x52}},{0x0fd37ebc,0x9dc9,0x46b5,{0x9a,0xce,0xbd,0x95,0xd4,0x56,0x53,0x45}},{0x0c44717b,0x19f7,0x48d6,{0xb0,0x46,0xcf,0x22,0x82,0x6e,0xaa,0x74}},{0x930cef4b,0xb829,0x40fc,{0x88,0xf4,0x85,0x13,0xe8,0xa6,0x47,0x38}},{0x1cf09b9e,0x9962,0x4936,{0x80,0xff,0xaf,0xc8,0xe8,0xae,0x5c,0x8c}},{0x33f288a6,0x5c2c,0x4d27,{0xba,0xc7,0x75,0x36,0x08,0x8f,0x12,0x19}}};
static IUnknown *start_args(void){HSTRING s;struct{void **v;}*f=0;IUnknown *a=0;WindowsCreateString(L"Windows.ApplicationModel.AppInstance",36,&s);
  if(!RoGetActivationFactory(s,&S_AI,(void**)&f))((HRESULT(WINAPI*)(void*,IUnknown**))f->v[7])(f,&a);return a;}
static const GUID *ids[3]={&IID_IInspectable,&IID_IActivationFactory,&IID_WRS};
static DWORD WINAPI host(void *p){MSG m;int i;RoInitialize(RO_INIT_SINGLETHREADED);
  for(i=0;i<3;i++){LARGE_INTEGER z={0};CreateStreamOnHGlobal(0,TRUE,&st[i]);mh[i]=CoMarshalInterface(st[i],ids[i],(IUnknown*)&fac,MSHCTX_LOCAL,0,MSHLFLAGS_NORMAL);IStream_Seek(st[i],z,0,0);}
  {LARGE_INTEGER z={0};IUnknown *a=start_args();CreateStreamOnHGlobal(0,TRUE,&st[3]);mh[3]=a?CoMarshalInterface(st[3],&IID_IInspectable,a,MSHCTX_LOCAL,0,MSHLFLAGS_NORMAL):E_FAIL;IStream_Seek(st[3],z,0,0);}
  SetEvent(ready);while(MsgWaitForMultipleObjects(1,&quit,0,INFINITE,QS_ALLINPUT)){while(PeekMessageW(&m,0,0,0,1))DispatchMessageW(&m);}return 0;}
#define OK(c,...) do{int r=!!(c);printf("%s ",r?"ok  ":"FAIL");printf(__VA_ARGS__);puts("");bad+=!r;}while(0)
int main(void)
{
    int bad=0; IInspectable *in=0,*o=0; IActivationFactory *f=0; struct{void **v;} *s=0,*w=0; HRESULT h; TrustLevel t=0; HSTRING n=0; HANDLE th;
    fac.v=fv;wrs.v=sv;wr.v=wv; RoInitialize(RO_INIT_MULTITHREADED); ready=CreateEventW(0,1,0,0);quit=CreateEventW(0,1,0,0); th=CreateThread(0,0,host,0,0,0); WaitForSingleObject(ready,20000);
    OK(!mh[0],"marshal IInspectable %#lx",mh[0]);OK(!mh[1],"marshal IActivationFactory %#lx",mh[1]);OK(!mh[2],"marshal IWeakReferenceSource %#lx",mh[2]);
    if(!mh[0]){h=CoUnmarshalInterface(st[0],&IID_IInspectable,(void**)&in);OK(!h&&(void*)in!=(void*)&fac,"proxy %#lx",h);
      if(in){h=IInspectable_GetTrustLevel(in,&t);OK(!h&&t==PartialTrust,"GetTrustLevel %#lx %d",h,t);h=IInspectable_GetRuntimeClassName(in,&n);OK(!h&&!wcscmp(WindowsGetStringRawBuffer(n,0),L"Check.Class"),"GetRuntimeClassName %#lx",h);}}
    if(!mh[1]){h=CoUnmarshalInterface(st[1],&IID_IActivationFactory,(void**)&f);OK(!h,"factory proxy %#lx",h);if(f){h=IActivationFactory_ActivateInstance(f,&o);OK(!h&&o,"ActivateInstance %#lx",h);t=0;h=IActivationFactory_GetTrustLevel(f,&t);OK(!h&&t==PartialTrust,"inherited GetTrustLevel %#lx",h);}}
    if(!mh[2]){h=CoUnmarshalInterface(st[2],&IID_WRS,(void**)&s);OK(!h,"weak source proxy %#lx",h);if(s){h=((HRESULT(WINAPI*)(void*,void**))s->v[3])(s,(void**)&w);OK(!h&&w,"GetWeakReference %#lx",h);}
      if(w){o=0;h=((HRESULT(WINAPI*)(void*,REFIID,void**))w->v[3])(w,&IID_IInspectable,(void**)&o);OK(!h&&o,"Resolve %#lx",h);}}
    OK(!mh[3],"marshal the start arguments %#lx",mh[3]);
    if(!mh[3]){IUnknown *a=0;int i;h=CoUnmarshalInterface(st[3],&IID_IInspectable,(void**)&a);OK(!h,"arguments proxy %#lx",h);
      for(i=0;a&&i<7;i++){struct{void **v;}*p=0;h=IUnknown_QueryInterface(a,&ALL[i],(void**)&p);OK(!h&&p,"interface %d %#lx",i,h);
        if(p&&i==1){HSTRING t=0;h=((HRESULT(WINAPI*)(void*,HSTRING*))p->v[6])(p,&t);OK(!h&&wcsstr(WindowsGetStringRawBuffer(t,0),L"https://example.com/"),"arguments %ls",WindowsGetStringRawBuffer(t,0));}
        else if(p){void *x=(void*)-1;h=((HRESULT(WINAPI*)(void*,void**))p->v[i?6:8])(p,&x);OK(!h,"its getter %#lx",h);}}}
    printf("%d failed\n",bad); ExitProcess(bad);
}
