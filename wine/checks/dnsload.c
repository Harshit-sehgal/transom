/* Loading dnsapi.dll must not wait for a DNS server: its DllMain runs under the loader lock, so every thread of the program
 * would wait with it (bin/dnsload runs this with a server that never answers). Asking for our own name still has to work. */
#include <windows.h>
#include <windns.h>
#include <stdio.h>
int main(void)
{
    ULONGLONG t=GetTickCount64(); int bad=0; DNS_RECORDA *r=NULL; DNS_STATUS s; char n[256]="";
    DNS_STATUS (WINAPI *q)(PCSTR,WORD,DWORD,PVOID,DNS_RECORDA**,PVOID*); HMODULE m=LoadLibraryW(L"dnsapi.dll");
    t=GetTickCount64()-t; if(!m||t>1000) bad++; printf("%s loaded in %llu ms\n",m&&t<=1000?"ok  ":"FAIL",t);
    if(GetEnvironmentVariableA("OWN_NAME",n,sizeof(n))&&m){q=(void*)GetProcAddress(m,"DnsQuery_UTF8");s=q(n,DNS_TYPE_AAAA,0,NULL,&r,NULL);if(s==DNS_ERROR_RCODE_NAME_ERROR)s=q(n,DNS_TYPE_A,0,NULL,&r,NULL);
      if(s||!r) bad++; printf("%s own name %s: %ld, %s\n",!s&&r?"ok  ":"FAIL",n,s,r?r->pName:"-");}
    return bad;
}
