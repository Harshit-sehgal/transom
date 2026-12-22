/* ApiInformation answers every "is this there?" question, and never fails: .NET programs end on the exception. */
#define COBJMACROS
#define WIDL_using_Windows_Foundation_Metadata
#include <windows.h>
#include <stdio.h>
#include "initguid.h"
#include "roapi.h"
#include "winstring.h"
#include "windows.foundation.metadata.h"
static int bad;
static HSTRING S(const WCHAR *s){HSTRING h; WindowsCreateString(s,wcslen(s),&h); return h;}
#define IS(want,call) do{BOOLEAN v=!(want); HRESULT hr=call; int ok_=hr==S_OK&&v==(want); if(!ok_)bad++; printf("%s %s hr %#lx value %d\n",ok_?"ok  ":"FAIL",#call,hr,v);}while(0)
#define BADARG(call) do{BOOLEAN v; HRESULT hr=call; if(hr!=E_INVALIDARG){bad++;printf("FAIL %s hr %#lx\n",#call,hr);}}while(0)
int main(void)
{
    IApiInformationStatics *a; HSTRING x=S(L"Nope"), t=S(L"Windows.Phone.UI.Input.HardwareButtons");
    RoInitialize(RO_INIT_MULTITHREADED);
    if(RoGetActivationFactory(S(L"Windows.Foundation.Metadata.ApiInformation"),&IID_IApiInformationStatics,(void**)&a)){puts("no ApiInformation");return 1;}
    IS(TRUE,IApiInformationStatics_IsTypePresent(a,S(L"Windows.UI.ViewManagement.AccessibilitySettings"),&v));
    IS(TRUE,IApiInformationStatics_IsTypePresent(a,S(L"Windows.Foundation.FoundationContract"),&v));
    IS(FALSE,IApiInformationStatics_IsTypePresent(a,t,&v));
    IS(FALSE,IApiInformationStatics_IsTypePresent(a,S(L"Windows.UI"),&v));
    IS(FALSE,IApiInformationStatics_IsMethodPresent(a,t,x,&v));
    IS(FALSE,IApiInformationStatics_IsMethodPresentWithArity(a,t,x,1,&v));
    IS(FALSE,IApiInformationStatics_IsEventPresent(a,t,x,&v));
    IS(FALSE,IApiInformationStatics_IsPropertyPresent(a,t,x,&v));
    IS(FALSE,IApiInformationStatics_IsReadOnlyPropertyPresent(a,t,x,&v));
    IS(FALSE,IApiInformationStatics_IsWriteablePropertyPresent(a,t,x,&v));
    IS(FALSE,IApiInformationStatics_IsEnumNamedValuePresent(a,t,x,&v));
    IS(TRUE,IApiInformationStatics_IsApiContractPresentByMajorAndMinor(a,S(L"Windows.Foundation.UniversalApiContract"),7,0,&v));
    IS(FALSE,IApiInformationStatics_IsApiContractPresentByMajorAndMinor(a,S(L"Windows.Foundation.UniversalApiContract"),999,0,&v));
    BADARG(IApiInformationStatics_IsTypePresent(a,NULL,&v)); BADARG(IApiInformationStatics_IsPropertyPresent(a,NULL,x,&v));
    printf("done, %d bad\n",bad); return bad;
}
