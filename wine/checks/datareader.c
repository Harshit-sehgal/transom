/* DataReader: byte order, strings, bounds, and an async load from a memory stream */
#define COBJMACROS
#include <stdio.h>
#include <windows.h>
#include <initguid.h>
#include <roapi.h>
#include <winstring.h>
#include <asyncinfo.h>
static int bad; 
#define OK(c) do { if (!(c)) { bad++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)
/* raw vtables: slot numbers are the public Windows ABI */
#define V(o,n,...) ((HRESULT (WINAPI *)(void *, ##__VA_ARGS__))(*(void ***)(o))[n])
static const GUID readerstatics={0x11fcbfc8,0xf93a,0x471b,{0xb1,0x21,0xf3,0x79,0xe3,0x49,0x31,0x3c}};
static const GUID readerfactory={0xd7527847,0x57da,0x4e15,{0x91,0x4c,0x06,0x80,0x66,0x99,0xa0,0x98}};
static const GUID bufferfactory={0x71af914d,0xc10f,0x484b,{0xbc,0x50,0x14,0xbc,0x62,0x3b,0x3a,0x27}};
static const GUID byteaccess={0x905a0fef,0xbc53,0x11df,{0x8c,0x49,0x00,0x1e,0x4f,0xc6,0x86,0xda}};
static const GUID inputstream={0x905a0fe2,0xbc53,0x11df,{0x8c,0x49,0x00,0x1e,0x4f,0xc6,0x86,0xda}};
static const GUID outputstream={0x905a0fe6,0xbc53,0x11df,{0x8c,0x49,0x00,0x1e,0x4f,0xc6,0x86,0xda}};
static const GUID randomstream={0x905a0fe1,0xbc53,0x11df,{0x8c,0x49,0x00,0x1e,0x4f,0xc6,0x86,0xda}};
static const GUID asyncinfo={0x00000036,0,0,{0xc0,0,0,0,0,0,0,0x46}};
static void *factory(const WCHAR *n,const GUID *g){HSTRING s;void *f=0;WindowsCreateString(n,wcslen(n),&s);HRESULT h=RoGetActivationFactory(s,g,&f);if(h)printf("%ls %lx\n",n,h);WindowsDeleteString(s);return f;}
static HRESULT waitop(void *op){IUnknown *i;int st=0,n=0;IUnknown_QueryInterface((IUnknown*)op,&asyncinfo,(void**)&i);do{V(i,7,int*)(i,&st);if(!st)Sleep(10);}while(!st&&++n<300);IUnknown_Release(i);return st==1?S_OK:E_FAIL;}
int main(void){
 static const BYTE src[]={1,2,3,4, 'h',0xc3,0xa9, 0x12,0x34, 9};
 void *bf,*rs,*rf,*buf,*r,*s,*in,*out,*op,*rnd; BYTE *p,b; UINT32 u; UINT16 w; HSTRING h; HRESULT hr;
 RoInitialize(RO_INIT_MULTITHREADED);
 bf=factory(L"Windows.Storage.Streams.Buffer",&bufferfactory); rs=factory(L"Windows.Storage.Streams.DataReader",&readerstatics); rf=factory(L"Windows.Storage.Streams.DataReader",&readerfactory);
 OK(bf&&rs&&rf); if(!bf||!rs||!rf) return 99;
 OK(!V(bf,6,UINT32,void**)(bf,sizeof(src),&buf));
 {IUnknown *a; OK(!IUnknown_QueryInterface((IUnknown*)buf,&byteaccess,(void**)&a)); V(a,3,BYTE**)(a,&p); memcpy(p,src,sizeof(src)); V(buf,8,UINT32)(buf,sizeof(src)); IUnknown_Release(a);}
 OK(!V(rs,6,void*,void**)(rs,buf,&r));
 OK(!V(r,6,UINT32*)(r,&u)&&u==sizeof(src));
 V(r,10,int)(r,1); OK(!V(r,22,UINT32*)(r,&u)); printf("u32 %x\n",u);
 { int order; V(r,9,int*)(r,&order); OK(order==1);} 
 OK(u==0x01020304||u==0x04030201);
 OK(!V(r,26,UINT32,HSTRING*)(r,3,&h)); {UINT32 n; const WCHAR *c=WindowsGetStringRawBuffer(h,&n); OK(n==2&&c[0]=='h'&&c[1]==0xe9);}
 OK(!V(r,21,UINT16*)(r,&w)); printf("u16 %x\n",w);
 OK(V(r,22,UINT32*)(r,&u)==(HRESULT)0x8000000b); OK(!V(r,13,BYTE*)(r,&b)&&b==9); OK(V(r,13,BYTE*)(r,&b)==(HRESULT)0x8000000b);
 IUnknown_Release((IUnknown*)r);
 {HSTRING n; WindowsCreateString(L"Windows.Storage.Streams.InMemoryRandomAccessStream",50,&n); OK(!RoActivateInstance(n,(IInspectable**)&s));}
 OK(!IUnknown_QueryInterface((IUnknown*)s,&randomstream,&rnd)); OK(!IUnknown_QueryInterface((IUnknown*)s,&outputstream,&out));
 OK(!V(out,6,void*,void**)(out,buf,&op)); OK(!waitop(op));
 OK(!V(rnd,11,UINT64)(rnd,0)); OK(!IUnknown_QueryInterface((IUnknown*)rnd,&inputstream,&in));
 OK(!V(rf,6,void*,void**)(rf,in,&r)); OK(!V(r,6,UINT32*)(r,&u)&&u==0);
 hr=V(r,29,UINT32,void**)(r,64,&op); OK(!hr); OK(!waitop(op)); u=0; OK(!V(op,8,UINT32*)(op,&u)&&u==sizeof(src));
 {BYTE got[sizeof(src)]; OK(!V(r,14,UINT32,BYTE*)(r,sizeof(got),got)&&!memcmp(got,src,sizeof(src)));}
 printf(bad?"CHECK FAILED\n":"CHECK OK\n"); return bad; }
