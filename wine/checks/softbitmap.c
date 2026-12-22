/* SoftwareBitmap: create, lock, write, copy, convert, size limits */
#define COBJMACROS
#include <stdio.h>
#include <windows.h>
#include <roapi.h>
#include <winstring.h>
static int bad;
#define OK(c) do { if (!(c)) { bad++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)
#define V(o,n,...) ((HRESULT (WINAPI *)(void *, ##__VA_ARGS__))(*(void ***)(o))[n])
static const GUID fac={0xc99feb69,0x2d62,0x4d47,{0xa6,0xb3,0x4f,0xdb,0x6a,0x07,0xfd,0xf8}};
static const GUID sta={0xdf0385db,0x672f,0x4a9d,{0x80,0x6e,0xc2,0x44,0x2f,0x34,0x3e,0x86}};
static const GUID mem={0xfbc4dd2a,0x245b,0x11e4,{0xaf,0x98,0x68,0x94,0x23,0x26,0x0c,0xf8}};
static const GUID acc={0x5b0d3235,0x4dba,0x4d44,{0x86,0x5e,0x8f,0x1d,0x0e,0x4f,0xd0,0x4d}};
static BYTE *bytes(void *bmp,UINT32 *size){void *b,*m,*r,*a;BYTE *p=0;INT32 n=0,d[4];
 OK(!V(bmp,15,int,void**)(bmp,2,&b)); OK(!V(b,6,INT32*)(b,&n)&&n==1); OK(!V(b,7,INT32,INT32*)(b,0,d)&&d[0]==0&&d[1]==3&&d[2]==2&&d[3]==12);
 OK(!IUnknown_QueryInterface((IUnknown*)b,&mem,&m)); OK(!V(m,6,void**)(m,&r)); OK(!IUnknown_QueryInterface((IUnknown*)r,&acc,&a));
 OK(!V(a,3,BYTE**,UINT32*)(a,&p,size)); IUnknown_Release((IUnknown*)a);IUnknown_Release((IUnknown*)r);IUnknown_Release((IUnknown*)m);IUnknown_Release((IUnknown*)b); return p;}
int main(void){ HSTRING s; void *f=0,*t=0,*b=0,*c=0; UINT32 n=0; BYTE *p,*q; INT32 v;
 RoInitialize(RO_INIT_MULTITHREADED); WindowsCreateString(L"Windows.Graphics.Imaging.SoftwareBitmap",39,&s);
 OK(!RoGetActivationFactory(s,&fac,&f)); OK(!RoGetActivationFactory(s,&sta,&t)); if(!f||!t) return 99;
 OK(!V(f,7,int,int,int,int,void**)(f,87,3,2,0,&b)); if(!b) return 98;
 OK(!V(b,8,INT32*)(b,&v)&&v==3); OK(!V(b,9,INT32*)(b,&v)&&v==2);
 p=bytes(b,&n); OK(p&&n==24); memset(p,0,n); p[0]=10;p[1]=20;p[2]=30;p[3]=255;
 OK(!V(t,6,void*,void**)(t,b,&c)); q=bytes(c,&n); OK(q!=p&&!memcmp(p,q,24)); IUnknown_Release((IUnknown*)c);
 OK(!V(t,7,void*,int,void**)(t,b,30,&c)); q=bytes(c,&n); OK(q[0]==30&&q[1]==20&&q[2]==10&&q[3]==255); IUnknown_Release((IUnknown*)c);
 OK(V(f,7,int,int,int,int,void**)(f,87,65536,65536,0,&c)==E_INVALIDARG); OK(V(f,7,int,int,int,int,void**)(f,87,0,2,0,&c)==E_INVALIDARG);
 printf(bad?"CHECK FAILED\n":"CHECK OK\n"); return bad; }
