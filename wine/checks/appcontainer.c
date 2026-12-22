/* What Chromium does to start a helper in an AppContainer profile: register the package SID, label its folder, make a token,
 * start the process with the package's capabilities. Every step missing here ends Dia about 3 minutes after its start. */
#include <windows.h>
#include <sddl.h>
#include <aclapi.h>
#include <userenv.h>
#include <stdio.h>
static int bad; 
#define CHECK(c,...) do{int ok_=!!(c); if(!ok_) bad++; printf("%s ",ok_?"ok  ":"FAIL"); printf(__VA_ARGS__); puts("");}while(0)
#define F(n) (void*)GetProcAddress(kb,n)
int main(int argc,char **argv)
{
    HMODULE kb=GetModuleHandleW(L"kernelbase.dll");
    HRESULT (WINAPI *reg)(PSID,LPCWSTR,LPCWSTR)=F("AppContainerRegisterSid"),(WINAPI *unreg)(PSID)=F("AppContainerUnregisterSid"),(WINAPI *look)(PSID,LPWSTR*)=F("AppContainerLookupMoniker");
    void (WINAPI *fre)(void*)=F("AppContainerFreeMemory");
    BOOL (WINAPI *mktok)(HANDLE,PSECURITY_CAPABILITIES,PHANDLE)=F("CreateAppContainerToken");
    PSID sid,cap; HRESULT hr; WCHAR *m=NULL,dir[MAX_PATH],cmd[MAX_PATH+8]; HANDLE tok,low=NULL,imp=NULL;
    if(argc>1) return 42;
    DeriveAppContainerSidFromAppContainerName(L"dia.check.Profile",&sid);
    CHECK(reg&&unreg&&look&&fre,"the four AppContainer functions exist"); if(!reg||!unreg||!look||!fre) return 1;
    unreg(sid);
    hr=look(sid,&m); CHECK(FAILED(hr),"unknown SID is not found: %08lx",hr);
    hr=reg(sid,L"dia.check.Profile",L"Check"); CHECK(hr==S_OK,"register: %08lx",hr);
    hr=reg(sid,L"dia.check.Profile",L"Check"); CHECK(hr==HRESULT_FROM_WIN32(ERROR_ALREADY_EXISTS),"register again: %08lx",hr);
    m=NULL; hr=look(sid,&m); CHECK(hr==S_OK&&m&&!wcscmp(m,L"dia.check.Profile"),"look up: %08lx %ls",hr,m?m:L"-"); if(m) fre(m);

    ConvertStringSidToSidW(L"S-1-15-3-1",&cap);   /* internetClient */
    SID_AND_ATTRIBUTES caps={cap,SE_GROUP_ENABLED}; SECURITY_CAPABILITIES sc={sid,&caps,1,0};
    OpenProcessToken(GetCurrentProcess(),TOKEN_ALL_ACCESS,&tok);
    CHECK(mktok,"CreateAppContainerToken exists");
    if(mktok){ CHECK(mktok(tok,&sc,&low)&&low,"token made: %lu",GetLastError());
        CHECK(DuplicateTokenEx(low,TOKEN_ALL_ACCESS,NULL,SecurityImpersonation,TokenImpersonation,&imp),"impersonation copy: %lu",GetLastError()); }

    GetTempPathW(MAX_PATH,dir); wcscat(dir,L"accheck"); CreateDirectoryW(dir,NULL);
    { PACL old,acl; PSECURITY_DESCRIPTOR sd,lsd; BOOL p,d; PACL sacl; EXPLICIT_ACCESSW ea={FILE_ALL_ACCESS,GRANT_ACCESS,SUB_CONTAINERS_AND_OBJECTS_INHERIT,{0}}; DWORD e;
      BuildTrusteeWithSidW(&ea.Trustee,sid); e=GetNamedSecurityInfoW(dir,SE_FILE_OBJECT,DACL_SECURITY_INFORMATION,NULL,NULL,&old,NULL,&sd); CHECK(!e,"folder rights read: %lu",e);
      e=SetEntriesInAclW(1,&ea,old,&acl); CHECK(!e,"package added: %lu",e);
      ConvertStringSecurityDescriptorToSecurityDescriptorW(L"S:(ML;OICI;NW;;;LW)",SDDL_REVISION_1,&lsd,NULL); GetSecurityDescriptorSacl(lsd,&p,&sacl,&d);
      e=SetNamedSecurityInfoW(dir,SE_FILE_OBJECT,DACL_SECURITY_INFORMATION|LABEL_SECURITY_INFORMATION,NULL,NULL,acl,sacl); CHECK(!e,"folder rights and label set: %lu",e); }
    { PSECURITY_DESCRIPTOR sd=NULL; PACL l=NULL; DWORD e=GetNamedSecurityInfoW(dir,SE_FILE_OBJECT,LABEL_SECURITY_INFORMATION,NULL,NULL,NULL,&l,&sd); CHECK(!e,"label alone can be read: %lu, %d entries",e,l?l->AceCount:0); }
    { HANDLE f; WCHAR t[MAX_PATH]; wsprintfW(t,L"%s\\x",dir); f=CreateFileW(t,GENERIC_WRITE,0,NULL,CREATE_ALWAYS,FILE_FLAG_DELETE_ON_CLOSE,NULL); CHECK(f!=INVALID_HANDLE_VALUE,"folder still writable"); CloseHandle(f); RemoveDirectoryW(dir); }

    { SIZE_T n=0; DWORD out=1,code=0; STARTUPINFOEXW si={{sizeof(si)}}; PROCESS_INFORMATION pi; BOOL r;
      InitializeProcThreadAttributeList(NULL,2,0,&n); si.lpAttributeList=malloc(n); InitializeProcThreadAttributeList(si.lpAttributeList,2,0,&n);
      CHECK(UpdateProcThreadAttribute(si.lpAttributeList,0,0x20009,&sc,sizeof(sc),NULL,NULL),"start option: capabilities");
      CHECK(UpdateProcThreadAttribute(si.lpAttributeList,0,0x2000f,&out,sizeof(out),NULL,NULL),"start option: all packages policy");
      GetModuleFileNameW(NULL,cmd,MAX_PATH); wcscat(cmd,L" x");
      r=CreateProcessAsUserW(tok,NULL,cmd,NULL,NULL,FALSE,EXTENDED_STARTUPINFO_PRESENT,NULL,NULL,&si.StartupInfo,&pi);
      if(r){WaitForSingleObject(pi.hProcess,10000);GetExitCodeProcess(pi.hProcess,&code);} CHECK(r&&code==42,"helper started and ended: %d %lu",r,code); }

    hr=unreg(sid); CHECK(hr==S_OK,"unregister: %08lx",hr);
    hr=look(sid,&m); CHECK(FAILED(hr),"gone afterwards: %08lx",hr);
    printf("done, %d failures\n",bad); return bad;
}
