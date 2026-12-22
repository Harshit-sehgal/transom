#include <windows.h>
#include <stdio.h>
int main(int c,char **v)
{
    static const WCHAR n[]=L"dia.check.Profile2"; HMODULE u=LoadLibraryA("userenv"); PSID s; HRESULT hr;
    HRESULT (WINAPI *mk)(LPCWSTR,LPCWSTR,LPCWSTR,void*,DWORD,PSID*)=(void*)GetProcAddress(u,"CreateAppContainerProfile"),(WINAPI *del)(LPCWSTR)=(void*)GetProcAddress(u,"DeleteAppContainerProfile");
    if(v[1][0]=='m'){ del(n); hr=mk(n,L"x",L"x",NULL,0,&s);} else hr=del(n);
    printf("%s %08lx\n",v[1],hr); return hr!=0;
}
