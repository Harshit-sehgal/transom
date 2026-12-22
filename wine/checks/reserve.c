/* Reserving address space must cost almost no memory (Chromium reserves over 1.3 TB in each process), and the state of
 * pages inside must stay right after commit, decommit, release and reserving the same place again. */
#include <windows.h>
#include <psapi.h>
#include <stdio.h>
static int bad;
#define CHECK(c,...) do{int ok_=!!(c); if(!ok_) bad++; printf("%s ",ok_?"ok  ":"FAIL"); printf(__VA_ARGS__); puts("");}while(0)
static int ws(void){PROCESS_MEMORY_COUNTERS m={sizeof(m)};GetProcessMemoryInfo(GetCurrentProcess(),&m,sizeof(m));return m.WorkingSetSize>>20;}
static DWORD st(void *p,SIZE_T *n,DWORD *prot){MEMORY_BASIC_INFORMATION i={0};VirtualQuery(p,&i,sizeof(i));if(n)*n=i.RegionSize;if(prot)*prot=i.Protect;return i.State;}
int main(void)
{
    const SIZE_T T=(SIZE_T)1<<40, M=1<<20; int a=ws(),b; DWORD pr; SIZE_T n; LARGE_INTEGER f,t0,t1; char *p,*q;
    QueryPerformanceFrequency(&f); QueryPerformanceCounter(&t0); p=VirtualAlloc(NULL,T,MEM_RESERVE,PAGE_NOACCESS); QueryPerformanceCounter(&t1);
    b=ws(); CHECK(p,"1 TB reserved in %lld us",(t1.QuadPart-t0.QuadPart)*1000000/f.QuadPart); CHECK(b-a<16,"it costs %d MB",b-a);
    CHECK(st(p+5*M,&n,NULL)==MEM_RESERVE&&n==T-5*M,"reserved all the way");
    /* 1 GB in the middle, off the table's own page borders */
    q=p+T/2+0x3000; CHECK(VirtualAlloc(q,1024*M,MEM_COMMIT,PAGE_READWRITE)==q,"1 GB committed"); q[0]=1; q[1024*M-1]=2;
    CHECK(st(q,&n,&pr)==MEM_COMMIT&&n==1024*M&&pr==PAGE_READWRITE,"committed part: %llu MB",n/M);
    CHECK(st(q-1,NULL,NULL)==MEM_RESERVE&&st(q+1024*M,NULL,NULL)==MEM_RESERVE,"edges stay reserved");
    CHECK(VirtualFree(q+0x1000,1024*M-0x2000,MEM_DECOMMIT),"all but the ends decommitted");
    CHECK(st(q,&n,NULL)==MEM_COMMIT&&n==0x1000&&q[0]==1&&st(q+1024*M-0x1000,&n,NULL)==MEM_COMMIT&&n==0x1000&&q[1024*M-1]==2,"ends kept");
    CHECK(st(q+0x1000,&n,NULL)==MEM_RESERVE&&n==1024*M-0x2000,"middle reserved again");
    VirtualFree(p,0,MEM_RELEASE); CHECK(st(q,NULL,NULL)==MEM_FREE,"released");
    CHECK(VirtualAlloc(p,T,MEM_RESERVE,PAGE_NOACCESS)==p&&st(p,&n,NULL)==MEM_RESERVE&&n==T,"same place again, nothing left over");
    b=ws(); CHECK(b-a<16,"still only %d MB",b-a);
    printf("done, %d failures\n",bad); return bad;
}
