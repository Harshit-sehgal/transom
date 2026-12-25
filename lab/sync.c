/* speed and correctness of events, mutexes, semaphores: within a process and between two */
#include <windows.h>
#include <stdio.h>
static double now(void){LARGE_INTEGER a,f;QueryPerformanceCounter(&a);QueryPerformanceFrequency(&f);return 1e6*a.QuadPart/f.QuadPart;}
static HANDLE A,B,M,S,all[8]; static volatile LONG count,bad; static int plain; static FILE*o;
#define CHECK(x) do{if(!(x)){InterlockedIncrement(&bad);fprintf(o,"BAD line %d err %lu\n",__LINE__,GetLastError());}}while(0)
static DWORD WINAPI pong(void*n){for(int i=0;i<(int)(INT_PTR)n;i++){WaitForSingleObject(A,INFINITE);SetEvent(B);}return 0;}
static DWORD WINAPI locker(void*n){for(int i=0;i<(int)(INT_PTR)n;i++){WaitForSingleObject(M,INFINITE);plain++;ReleaseMutex(M);}return 0;}
static DWORD WINAPI worker(void*n){(void)n;for(;;){WaitForSingleObject(S,INFINITE);LONG c=InterlockedDecrement(&count);if(c<0)return 0;volatile int x=0;for(int i=0;i<2000;i++)x+=i;if(c==0)SetEvent(B);}}
static DWORD WINAPI abandon(void*n){(void)n;WaitForSingleObject(M,INFINITE);return 0;}
static DWORD WINAPI setall(void*n){(void)n;for(int i=0;i<8;i++){Sleep(2);SetEvent(all[i]);}return 0;}
static VOID CALLBACK apc(ULONG_PTR p){InterlockedIncrement((LONG*)p);}
static DWORD WINAPI alertable(void*n){(void)n;return WaitForSingleObjectEx(A,5000,TRUE);}
int main(int c,char**v){
  double t;int n=20000,i;HANDLE h,th[4];DWORD r;
  if(c>2&&!strcmp(v[1],"child")){A=OpenEventA(EVENT_ALL_ACCESS,0,"tA");B=OpenEventA(EVENT_ALL_ACCESS,0,"tB");pong((void*)(INT_PTR)atoi(v[2]));return 7;}
  o=fopen(c>1?v[1]:"C:\\s.txt","w");
  A=CreateEventA(0,0,0,"tA");B=CreateEventA(0,0,0,"tB");M=CreateMutexA(0,0,0);S=CreateSemaphoreA(0,0,1000000,0);
  t=now();for(i=0;i<n;i++)SetEvent(A);fprintf(o,"SetEvent %.2f\n",(now()-t)/n);ResetEvent(A);
  t=now();for(i=0;i<n;i++){WaitForSingleObject(M,INFINITE);ReleaseMutex(M);}fprintf(o,"mutex_lock_unlock %.2f\n",(now()-t)/n);
  t=now();for(i=0;i<n;i++)WaitForSingleObject(A,0);fprintf(o,"poll_event %.2f\n",(now()-t)/n);
  h=CreateThread(0,0,pong,(void*)(INT_PTR)n,0,0);t=now();for(i=0;i<n;i++){SetEvent(A);WaitForSingleObject(B,INFINITE);}fprintf(o,"thread_round_trip %.2f\n",(now()-t)/n);WaitForSingleObject(h,INFINITE);
  char self[300],cmd[400];GetModuleFileNameA(0,self,300);sprintf(cmd,"\"%s\" child %d",self,n);STARTUPINFOA si={sizeof si};PROCESS_INFORMATION pi;
  CHECK(CreateProcessA(self,cmd,0,0,0,0,0,0,&si,&pi));SetEvent(A);WaitForSingleObject(B,INFINITE);
  t=now();for(i=1;i<n;i++){SetEvent(A);WaitForSingleObject(B,INFINITE);}fprintf(o,"process_round_trip %.2f\n",(now()-t)/n);WaitForSingleObject(pi.hProcess,INFINITE);GetExitCodeProcess(pi.hProcess,&r);CHECK(r==7);
  t=now();for(i=0;i<4;i++)th[i]=CreateThread(0,0,locker,(void*)(INT_PTR)n,0,0);WaitForMultipleObjects(4,th,1,INFINITE);fprintf(o,"contended_mutex_4_threads %.2f\n",(now()-t)/(4*n));CHECK(plain==4*n);
  /* thread pool: 50 batches of 400 small jobs, 4 workers */
  for(i=0;i<4;i++)th[i]=CreateThread(0,0,worker,0,0,0);
  t=now();for(int b=0;b<50;b++){count=400;for(i=0;i<400;i++)ReleaseSemaphore(S,1,0);WaitForSingleObject(B,INFINITE);}fprintf(o,"job_through_4_workers %.2f\n",(now()-t)/20000);
  count=0;ReleaseSemaphore(S,4,0);CHECK(WaitForMultipleObjects(4,th,1,10000)==WAIT_OBJECT_0);
  /* correctness */
  h=CreateThread(0,0,abandon,0,0,0);WaitForSingleObject(h,INFINITE);CHECK(WaitForSingleObject(M,1000)==WAIT_ABANDONED);ReleaseMutex(M);CHECK(!ReleaseMutex(M)&&GetLastError()==ERROR_NOT_OWNER);
  for(int k=0;k<50;k++){for(i=0;i<8;i++)all[i]=CreateEventA(0,k&1,0,0);h=CreateThread(0,0,setall,0,0,0);CHECK(WaitForMultipleObjects(8,all,1,5000)==WAIT_OBJECT_0);WaitForSingleObject(h,INFINITE);CHECK(WaitForMultipleObjects(8,all,1,0)==(k&1?WAIT_OBJECT_0:WAIT_TIMEOUT));for(i=0;i<8;i++)CloseHandle(all[i]);}
  LONG hit=0;ResetEvent(A);h=CreateThread(0,0,alertable,0,0,0);Sleep(50);QueueUserAPC(apc,h,(ULONG_PTR)&hit);WaitForSingleObject(h,INFINITE);GetExitCodeThread(h,&r);CHECK(r==WAIT_IO_COMPLETION&&hit==1);
  LONG prev;CHECK(ReleaseSemaphore(S,3,&prev)&&prev==0);for(i=0;i<3;i++)CHECK(WaitForSingleObject(S,0)==WAIT_OBJECT_0);CHECK(WaitForSingleObject(S,0)==WAIT_TIMEOUT);
  t=now();CHECK(WaitForSingleObject(S,200)==WAIT_TIMEOUT);t=now()-t;CHECK(t>180e3&&t<600e3);
  fprintf(o,bad?"BAD\n":"CORRECT\n");fclose(o);return bad!=0;}
