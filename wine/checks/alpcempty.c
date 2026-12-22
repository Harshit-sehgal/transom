/* alpcempty: receiving from an empty port made with the non-blocking flag returns at once; without it, it waits.
 * A synchronous request waits for its reply either way. */
#include <stdio.h>
#include <windows.h>
#include <winternl.h>
typedef struct { USHORT DataLength, TotalLength, Type, DataInfoOffset; HANDLE pid, tid; ULONG id, pad; ULONG_PTR cv; } MSG_;
typedef struct { MSG_ h; BYTE data[64]; } PKT;
typedef NTSTATUS (WINAPI *create_t)(HANDLE*,OBJECT_ATTRIBUTES*,void*);
typedef NTSTATUS (WINAPI *connect_t)(HANDLE*,UNICODE_STRING*,OBJECT_ATTRIBUTES*,void*,ULONG,PSID,MSG_*,SIZE_T*,void*,void*,LARGE_INTEGER*);
typedef NTSTATUS (WINAPI *accept_t)(HANDLE*,HANDLE,ULONG,OBJECT_ATTRIBUTES*,void*,void*,MSG_*,void*,BOOLEAN);
typedef NTSTATUS (WINAPI *swr_t)(HANDLE,ULONG,MSG_*,void*,MSG_*,SIZE_T*,void*,LARGE_INTEGER*);
static create_t crt; static connect_t con; static accept_t acc; static swr_t swr;
static HANDLE srv, cli; static volatile LONG stop; static UNICODE_STRING name;
static DWORD WINAPI server(void *a){HANDLE comm=0;PKT p;SIZE_T n;NTSTATUS s;
 for(;;){n=sizeof(p);s=swr(srv,0,NULL,NULL,&p.h,&n,NULL,NULL);if(s){printf("server recv %lx\n",s);return 1;}
  switch(p.h.Type&0xff){case 10:p.h.DataLength=0;p.h.TotalLength=sizeof(p.h);s=acc(&comm,srv,0,NULL,NULL,NULL,&p.h,NULL,TRUE);if(s)printf("accept %lx\n",s);break;
  case 1:s=swr(srv,0x10000,&p.h,NULL,NULL,NULL,NULL,NULL);if(s)printf("reply %lx\n",s);break;
  default:return 0;}}}

typedef struct { ULONG flags; SECURITY_QUALITY_OF_SERVICE qos; SIZE_T sizes[8]; } ATTR_;
int main(void){HMODULE nt=GetModuleHandleA("ntdll");OBJECT_ATTRIBUTES oa;NTSTATUS s;int bad=0,k;PKT p,r;SIZE_T n;ATTR_ a;LARGE_INTEGER t;
 crt=(void*)GetProcAddress(nt,"NtAlpcCreatePort");con=(void*)GetProcAddress(nt,"NtAlpcConnectPort");acc=(void*)GetProcAddress(nt,"NtAlpcAcceptConnectPort");swr=(void*)GetProcAddress(nt,"NtAlpcSendWaitReceivePort");
 RtlInitUnicodeString(&name,L"\\BaseNamedObjects\\alpcemptycheck");InitializeObjectAttributes(&oa,&name,0,NULL,NULL);
 if((s=crt(&srv,&oa,NULL))){printf("create %lx\n",s);return 1;}
 CreateThread(0,0,server,0,0,0);
 for(k=0;k<2;k++){DWORD t0,d;memset(&a,0,sizeof(a));a.flags=k?0x40000:0;a.qos.Length=sizeof(a.qos);a.sizes[0]=4096;
  memset(&p,0,sizeof(p));p.h.TotalLength=sizeof(p.h);n=sizeof(p);
  if((s=con(&cli,&name,NULL,&a,0x20000,NULL,&p.h,&n,NULL,NULL,NULL))){printf("connect %lx\n",s);return 1;}
  t.QuadPart=-3000000;n=sizeof(r);t0=GetTickCount();s=swr(cli,0,NULL,NULL,&r.h,&n,NULL,&t);d=GetTickCount()-t0;
  if(k?(s!=(NTSTATUS)0xC0000001||d>150):(s!=(NTSTATUS)0x102||d<200)){printf("flag %d: empty receive %lx after %lu ms\n",k,s,d);bad++;}
  for(int i=0;i<200;i++){memset(&p,0,sizeof(p));p.h.DataLength=8;p.h.TotalLength=sizeof(p.h)+8;*(int*)p.data=i;n=sizeof(r);
   s=swr(cli,0x20000,&p.h,NULL,&r.h,&n,NULL,NULL);if(s||*(int*)r.data!=i){printf("flag %d call %d: %lx\n",k,i,s);bad++;break;}}}
 puts(bad?"CHECK FAILED":"CHECK OK");return bad;}
