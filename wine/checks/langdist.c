/* bcp47mrm GetDistanceOfClosestLanguageInList: documented results, and a sensible order in between. */
#include <windows.h>
#include <stdio.h>
typedef HRESULT (WINAPI *F)(const WCHAR*,const WCHAR*,WCHAR,double*); static F f; static HRESULT hr;
static double d(const WCHAR*a,const WCHAR*l,WCHAR c){ double v=-1; hr=f(a,l,c,&v); return v; }
#define T(e) do{ if(!(e)){printf("CHECK FAILED line %d: %s hr %lx\n",__LINE__,#e,hr);return 1;} }while(0)
int main(void){ f=(F)GetProcAddress(LoadLibraryA("bcp47mrm.dll"),"GetDistanceOfClosestLanguageInList");
 T(d(L"en-US",L"fr-FR;en-us",';')==1.0&&hr==S_OK); T(d(L"en-US",L"fr-FR;de",';')==0.0&&hr==HRESULT_FROM_WIN32(ERROR_NO_MATCH));
 T(d(L"en-US",L"fr-FR\0en-US\0",0)==1.0); T(d(L"en-US",L"",';')==0.0&&hr==HRESULT_FROM_WIN32(ERROR_NO_MATCH));
 T(d(L"en",L"en-US",';')>d(L"en-GB",L"en-US",';')&&hr==S_OK); T(d(L"zh-TW",L"zh-CN",';')==0.0); T(d(L"zh-Hant",L"zh-HK",';')>0.0);
 T(d(L"en-US",L";;en-US;",';')==1.0); T(d(L"",L"en",';')==0.0&&hr==E_INVALIDARG); T(d(L"en",L"eng-US",';')==0.0);
 puts("CHECK OK"); return 0; }
