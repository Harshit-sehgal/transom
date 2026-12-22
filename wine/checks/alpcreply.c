/* alpcreply: the reply to a synchronous request must not signal the client port to other waiters */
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
static HANDLE srv, cli; static volatile LONG stop, woke; static UNICODE_STRING name;
static DWORD WINAPI server(void *a){HANDLE comm=0;PKT p;SIZE_T n;NTSTATUS s;
 for(;;){n=sizeof(p);s=swr(srv,0,NULL,NULL,&p.h,&n,NULL,NULL);if(s){printf("server recv %lx\n",s);return 1;}
  switch(p.h.Type&0xff){case 10:p.h.DataLength=0;p.h.TotalLength=sizeof(p.h);s=acc(&comm,srv,0,NULL,NULL,NULL,&p.h,NULL,TRUE);if(s)printf("accept %lx\n",s);break;
  case 1:s=swr(srv,0x10000,&p.h,NULL,NULL,NULL,NULL,NULL);if(s)printf("reply %lx\n",s);break;
  default:return 0;}}}
static DWORD WINAPI waiter(void *a){while(!stop)if(!WaitForSingleObject(cli,50))InterlockedIncrement(&woke);return 0;}
int main(void){HMODULE nt=GetModuleHandleA("ntdll");OBJECT_ATTRIBUTES oa;NTSTATUS s;int bad=0,i;PKT p,r;SIZE_T n;
 crt=(void*)GetProcAddress(nt,"NtAlpcCreatePort");con=(void*)GetProcAddress(nt,"NtAlpcConnectPort");acc=(void*)GetProcAddress(nt,"NtAlpcAcceptConnectPort");swr=(void*)GetProcAddress(nt,"NtAlpcSendWaitReceivePort");
 RtlInitUnicodeString(&name,L"\\BaseNamedObjects\\alpcreplycheck");InitializeObjectAttributes(&oa,&name,0,NULL,NULL);
 if((s=crt(&srv,&oa,NULL))){printf("create %lx\n",s);return 1;}
 CreateThread(0,0,server,0,0,0);
 memset(&p,0,sizeof(p));p.h.TotalLength=sizeof(p.h);n=sizeof(p);
 if((s=con(&cli,&name,NULL,NULL,0x20000,NULL,&p.h,&n,NULL,NULL,NULL))){printf("connect %lx\n",s);return 1;}
 HANDLE w[4];for(i=0;i<4;i++)w[i]=CreateThread(0,0,waiter,0,0,0);
 for(i=0;i<5000;i++){memset(&p,0,sizeof(p));p.h.DataLength=8;p.h.TotalLength=sizeof(p.h)+8;*(int*)p.data=i;n=sizeof(r);
  s=swr(cli,0x20000,&p.h,NULL,&r.h,&n,NULL,NULL);if(s||*(int*)r.data!=i){printf("call %d: %lx got %d\n",i,s,*(int*)r.data);bad++;break;}}
 stop=1;WaitForMultipleObjects(4,w,TRUE,5000);
 {LARGE_INTEGER t;t.QuadPart=-1000000;n=sizeof(r);s=swr(cli,0,NULL,NULL,&r.h,&n,NULL,&t);if(s!=STATUS_TIMEOUT){printf("idle receive %lx\n",s);bad++;}}
 printf("%d calls, %ld false wakes\n",i,woke);if(woke)bad++;
 puts(bad?"CHECK FAILED":"CHECK OK");return bad;}
