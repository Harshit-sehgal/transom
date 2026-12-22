/* The real name of a folder below a Linux mount point (every app's sandbox has one), in each form Windows offers.
 * Bun asks for the device form before it lists a folder: Dia's agent server lost its tools over this. */
#include <windows.h>
#include <winternl.h>
#include <stdio.h>
static int bad;
#define CHECK(c,...) do{int ok_=!!(c); if(!ok_) bad++; printf("%s ",ok_?"ok  ":"FAIL"); printf(__VA_ARGS__); puts("");}while(0)
int main(void)
{
    static const WCHAR dir[]=L"Z:\\usr\\share"; WCHAR b[600],dev[300],w[600]; DWORD n;
    HANDLE h=CreateFileW(dir,GENERIC_READ,7,NULL,OPEN_EXISTING,FILE_FLAG_BACKUP_SEMANTICS,NULL);
    CHECK(h!=INVALID_HANDLE_VALUE,"folder opened");
    n=GetFinalPathNameByHandleW(h,b,600,VOLUME_NAME_DOS); CHECK(n&&!wcsicmp(b+4,dir),"drive form: %lu %ls",n,n?b:L"-");
    QueryDosDeviceW(L"Z:",dev,300); wsprintfW(w,L"%s%s",dev,dir+2);
    SetLastError(0); n=GetFinalPathNameByHandleW(h,b,600,VOLUME_NAME_NT); CHECK(n==wcslen(w)&&!wcsicmp(b,w),"device form: %lu err %lu %ls",n,GetLastError(),n?b:L"-");
    SetLastError(0); n=GetFinalPathNameByHandleW(h,b,600,VOLUME_NAME_NONE); CHECK(n&&!wcsicmp(b,dir+2),"no drive: %lu err %lu %ls",n,GetLastError(),n?b:L"-");
    SetLastError(0); n=GetFinalPathNameByHandleW(h,b,600,VOLUME_NAME_GUID); CHECK(n>48&&!wcsicmp(b+48,dir+2),"volume form: %lu err %lu %ls",n,GetLastError(),n?b:L"-");
    CloseHandle(h);
    h=CreateFileW(L"Z:\\",GENERIC_READ,7,NULL,OPEN_EXISTING,FILE_FLAG_BACKUP_SEMANTICS,NULL); wsprintfW(w,L"%s\\",dev);
    n=GetFinalPathNameByHandleW(h,b,600,VOLUME_NAME_NT); CHECK(n&&!wcsicmp(b,w),"drive root: %ls",n?b:L"-"); CloseHandle(h);
    { const WCHAR *pre[]={L"",L"\\??\\GLOBALROOT"}; int i; WCHAR t[MAX_PATH],f[600]; UNICODE_STRING us; OBJECT_ATTRIBUTES oa={sizeof(oa)}; IO_STATUS_BLOCK io; NTSTATUS st; char d[1000];
      for(i=0;i<2;i++){ wsprintfW(w,L"%s%s%s",pre[i],dev,dir+2); RtlInitUnicodeString(&us,w); oa.ObjectName=&us; oa.Attributes=0; h=NULL;
        st=NtCreateFile(&h,GENERIC_READ|SYNCHRONIZE,&oa,&io,NULL,0,7,FILE_OPEN,FILE_DIRECTORY_FILE|FILE_SYNCHRONOUS_IO_NONALERT,NULL,0); CHECK(!st,"folder opened by %ls: %08lx",w,st);
        if(!st){ CHECK(GetFileInformationByHandleEx(h,FileIdBothDirectoryInfo,d,sizeof(d)),"and listed"); n=GetFinalPathNameByHandleW(h,b,600,0); CHECK(n&&!wcsicmp(b+4,dir),"same name back: %ls",n?b:L"-"); CloseHandle(h);} }
      GetTempPathW(MAX_PATH,t); QueryDosDeviceW(L"C:",dev,300); wsprintfW(f,L"\\\\?\\GLOBALROOT%s%snew file.txt",dev,t+2);
      h=CreateFileW(f,GENERIC_WRITE,7,NULL,CREATE_NEW,0,NULL); CHECK(h!=INVALID_HANDLE_VALUE,"new file through GLOBALROOT: %lu",GetLastError()); CloseHandle(h);
      wcscat(t,L"new file.txt"); CHECK(DeleteFileW(t),"it is in the temp folder");
      h=CreateFileW(L"\\\\?\\GLOBALROOT\\Device\\HarddiskVolume999\\x",GENERIC_READ,7,NULL,OPEN_EXISTING,0,NULL); CHECK(h==INVALID_HANDLE_VALUE,"unknown volume refused: %lu",GetLastError()); }
    printf("done, %d failures\n",bad); return bad;
}
