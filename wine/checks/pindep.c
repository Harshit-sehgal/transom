/* A DLL pinned for the life of the process keeps the DLLs it imports: one FreeLibrary too many on those must not unload them.
 * (Microsoft.UI.Windowing.dll pins itself and over-releases Microsoft.UI.Windowing.Core.dll.) And without a pin they still go away. */
#include <windows.h>
#include <stdio.h>
#define OK(c,t) do{int r=!!(c);printf("%s %s\n",r?"ok  ":"FAIL",t);bad+=!r;}while(0)
int main(void)
{
    const WCHAR *a=L"avifil32.dll",*b=L"msvfw32.dll"; HMODULE m,p; int bad=0;
    OK(!GetModuleHandleW(a)&&!GetModuleHandleW(b),"neither is loaded at start");
    m=LoadLibraryW(a); OK(m&&GetModuleHandleW(b),"loading one loads its import");
    FreeLibrary(m); OK(!GetModuleHandleW(a)&&!GetModuleHandleW(b),"unpinned: both are unloaded");
    m=LoadLibraryW(a); GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_PIN,a,&p);
    FreeLibrary(GetModuleHandleW(b)); FreeLibrary(GetModuleHandleW(b));
    OK(GetModuleHandleW(b),"pinned: the import survives extra FreeLibrary calls");
    FreeLibrary(m); FreeLibrary(m); OK(GetModuleHandleW(a)==m,"pinned: the DLL itself stays");
    printf("%d failed\n",bad); return bad;
}
