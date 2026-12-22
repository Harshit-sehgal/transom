/* Functions that Dia's own files import and Wine did not have: calling one ended the program. */
#define COBJMACROS
#include <windows.h>
#include <sddl.h>
#include <stdio.h>
static int bad;
#define CHECK(c,...) do{int ok_=!!(c); if(!ok_) bad++; printf("%s ",ok_?"ok  ":"FAIL"); printf(__VA_ARGS__); puts("");}while(0)
static void *get(const char *dll,const char *fn)
{
    void *p=GetProcAddress(LoadLibraryA(dll),fn);
    if(!p){bad++;printf("FAIL %s.%s missing\n",dll,fn);} return p;
}
#define F(ret,name,args,dll) ret (WINAPI *p##name) args=get(dll,#name)
int main(void)
{
    F(BOOL,GetThreadInformation,(HANDLE,int,void*,DWORD),"kernel32");
    F(LONG,GetStagedPackagePathByFullName,(LPCWSTR,UINT32*,LPWSTR),"kernel32");
    F(DWORD,OfferVirtualMemory,(void*,SIZE_T,int),"kernel32"); F(DWORD,ReclaimVirtualMemory,(void const*,SIZE_T),"kernel32");
    F(DWORD,PssWalkMarkerCreate,(void const*,HANDLE*),"kernel32"); F(DWORD,PssWalkMarkerFree,(HANDLE),"kernel32");
    F(DWORD,PssWalkSnapshot,(HANDLE,int,HANDLE,void*,DWORD),"kernel32");
    F(HRESULT,CreateAppContainerProfile,(LPCWSTR,LPCWSTR,LPCWSTR,void*,DWORD,PSID*),"userenv");
    F(HRESULT,DeleteAppContainerProfile,(LPCWSTR),"userenv"); F(HRESULT,GetAppContainerFolderPath,(LPCWSTR,LPWSTR*),"userenv");
    F(DWORD,PowerReadACValue,(HKEY,const GUID*,const GUID*,const GUID*,ULONG*,BYTE*,DWORD*),"powrprof");
    F(HRESULT,RoGetMetaDataFile,(void*,void*,void*,void*,void*),"wintypes");
    F(HRESULT,CreateInteractionContext,(void**),"ninput"); F(HRESULT,DestroyInteractionContext,(void*),"ninput");
    F(HRESULT,SetMouseWheelParameterInteractionContext,(void*,int,float),"ninput"); F(HRESULT,GetMouseWheelParameterInteractionContext,(void*,int,float*),"ninput");
    F(HRESULT,SetInertiaParameterInteractionContext,(void*,int,float),"ninput"); F(HRESULT,GetInertiaParameterInteractionContext,(void*,int,float*),"ninput");
    struct cs{int t;float d;}; F(HRESULT,SetCrossSlideParametersInteractionContext,(void*,UINT32,struct cs*),"ninput");
    F(HRESULT,GetCrossSlideParameterInteractionContext,(void*,int,float*),"ninput"); F(HRESULT,SetPivotInteractionContext,(void*,float,float,float),"ninput");
    setvbuf(stdout,NULL,_IONBF,0);
    if(bad) return bad;
    { ULONG pri=0; struct{ULONG v,c,s;} pt={1,7,7};
      CHECK(pGetThreadInformation(GetCurrentThread(),0,&pri,sizeof(pri))&&pri==5,"memory priority is normal: %lu",pri);
      CHECK(pGetThreadInformation(GetCurrentThread(),3,&pt,sizeof(pt))&&!pt.c&&!pt.s,"no power throttling");
      SetLastError(0); CHECK(!pGetThreadInformation(GetCurrentThread(),0,&pri,1)&&GetLastError()==ERROR_BAD_LENGTH,"wrong size refused: %lu",GetLastError()); }
    { char *m=VirtualAlloc(NULL,0x2000,MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE); memset(m,7,0x2000);
      CHECK(!pOfferVirtualMemory(m,0x2000,2),"memory offered"); CHECK(!pReclaimVirtualMemory(m,0x2000),"memory taken back"); CHECK(m[0]==7&&m[0x1fff]==7,"contents kept"); m[0]=1;
      CHECK(pOfferVirtualMemory(m+1,0x1000,2)==ERROR_INVALID_PARAMETER&&pReclaimVirtualMemory(m,5)==ERROR_INVALID_PARAMETER,"unaligned refused"); VirtualFree(m,0,MEM_RELEASE); }
    { HANDLE mk=NULL; CHECK(!pPssWalkMarkerCreate(NULL,&mk)&&mk,"walk marker"); CHECK(pPssWalkSnapshot(NULL,1,mk,NULL,0)==ERROR_INVALID_HANDLE,"no snapshot to walk"); CHECK(!pPssWalkMarkerFree(mk),"marker freed"); }
    { static const WCHAR n[]=L"dia.check.Profile2"; PSID sid=NULL; WCHAR *s=NULL,*path=NULL ; HRESULT hr; DWORD a;
      pDeleteAppContainerProfile(n);
      hr=pCreateAppContainerProfile(n,L"Check",L"Check",NULL,0,&sid); CHECK(hr==S_OK&&IsValidSid(sid),"profile made: %08lx",hr); if(hr) return bad;
      hr=pCreateAppContainerProfile(n,L"Check",L"Check",NULL,0,&sid); CHECK(hr==HRESULT_FROM_WIN32(ERROR_ALREADY_EXISTS),"made twice: %08lx",hr);
      ((HRESULT(WINAPI*)(LPCWSTR,PSID*))get("userenv","DeriveAppContainerSidFromAppContainerName"))(n,&sid); ConvertSidToStringSidW(sid,&s); hr=pGetAppContainerFolderPath(s,&path); CHECK(hr==S_OK&&path,"folder: %08lx %ls",hr,path?path:L"-"); if(!path) return bad;
      a=GetFileAttributesW(path); CHECK(a!=INVALID_FILE_ATTRIBUTES&&(a&FILE_ATTRIBUTE_DIRECTORY),"folder exists");
      hr=pDeleteAppContainerProfile(n); CHECK(hr==S_OK,"profile deleted: %08lx",hr); CHECK(GetFileAttributesW(path)==INVALID_FILE_ATTRIBUTES,"folder is gone");
      path=NULL; hr=pGetAppContainerFolderPath(s,&path); CHECK(FAILED(hr)&&!path,"no folder any more: %08lx",hr);
      hr=pDeleteAppContainerProfile(n); CHECK(hr==S_OK,"deleting a missing one is fine: %08lx",hr);
      hr=pDeleteAppContainerProfile(L"..\\.."); CHECK(hr==E_INVALIDARG,"path as a name refused: %08lx",hr);
      hr=pCreateAppContainerProfile(L"..",L"x",L"x",NULL,0,&sid); CHECK(hr==E_INVALIDARG,"dots as a name refused: %08lx",hr); }
    { GUID g={0}; DWORD sz=4,v; DWORD e=pPowerReadACValue(NULL,&g,&g,&g,NULL,(BYTE*)&v,&sz); CHECK(e==ERROR_FILE_NOT_FOUND,"unknown power setting: %lu",e); }
    { HRESULT hr=pRoGetMetaDataFile(NULL,NULL,NULL,NULL,NULL); CHECK(FAILED(hr),"no metadata file: %08lx",hr); }
    { void *c=NULL; float v=0; struct cs cs[2]={{0,5},{3,40}};
      pCreateInteractionContext(&c);
      CHECK(!pSetMouseWheelParameterInteractionContext(c,2,48)&&!pGetMouseWheelParameterInteractionContext(c,2,&v)&&v==48,"wheel %g",v);
      CHECK(!pSetInertiaParameterInteractionContext(c,6,3)&&!pGetInertiaParameterInteractionContext(c,6,&v)&&v==3,"inertia %g",v);
      CHECK(!pSetCrossSlideParametersInteractionContext(c,2,cs)&&!pGetCrossSlideParameterInteractionContext(c,3,&v)&&v==40,"cross slide %g",v);
      CHECK(pSetMouseWheelParameterInteractionContext(c,7,1)==E_INVALIDARG&&pSetInertiaParameterInteractionContext(c,0,1)==E_INVALIDARG&&pGetCrossSlideParameterInteractionContext(c,4,&v)==E_INVALIDARG,"unknown ones refused");
      CHECK(!pSetPivotInteractionContext(c,1,2,3),"pivot"); CHECK(pSetPivotInteractionContext(NULL,1,2,3)==E_HANDLE,"no context"); pDestroyInteractionContext(c); }
    printf("done, %d failures\n",bad); return bad;
}
