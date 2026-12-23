/* Installers made with WiX set the icon of a link to a web page and save the link while its properties are still open.
 * When that fails, the whole installation is undone. */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <shlobj.h>
#include <intshcut.h>
#include <isguids.h>
#include <stdio.h>
DEFINE_GUID(FMTID_Intshcut, 0x000214a0, 0, 0, 0xc0, 0, 0, 0, 0, 0, 0, 0x46);
#define MUST(x) do { HRESULT h_ = (x); if (h_ != S_OK) { printf("FAIL %s %#lx\n", #x, h_); return 1; } } while (0)
static char *read_file(const WCHAR *name)
{
    static char buf[1000]; DWORD n = 0;
    HANDLE f = CreateFileW(name, GENERIC_READ, 7, NULL, OPEN_EXISTING, 0, NULL);
    ReadFile(f, buf, sizeof(buf) - 1, &n, NULL); CloseHandle(f); buf[n] = 0;
    return buf;
}
int main(void)
{
    IUniformResourceLocatorW *url; IPropertySetStorage *set; IPropertyStorage *prop; IPersistFile *file;
    PROPSPEC ps[2] = {{PRSPEC_PROPID, {PID_IS_ICONFILE}}, {PRSPEC_PROPID, {PID_IS_ICONINDEX}}};
    PROPVARIANT v[2], got; WCHAR dir[MAX_PATH], name[MAX_PATH]; char *text;
    GetTempPathW(MAX_PATH, dir); GetTempFileNameW(dir, L"url", 0, name);
    CoInitialize(NULL);
    MUST(CoCreateInstance(&CLSID_InternetShortcut, NULL, CLSCTX_ALL, &IID_IUniformResourceLocatorW, (void **)&url));
    MUST(url->lpVtbl->QueryInterface(url, &IID_IPersistFile, (void **)&file));
    MUST(url->lpVtbl->SetURL(url, L"https://example.com/", 0));
    MUST(IPersistFile_Save(file, name, TRUE));
    if (strstr(text = read_file(name), "ICON")) { printf("FAIL an icon from nowhere: %s\n", text); return 1; }
    MUST(url->lpVtbl->QueryInterface(url, &IID_IPropertySetStorage, (void **)&set));
    MUST(IPropertySetStorage_Open(set, &FMTID_Intshcut, STGM_WRITE, &prop));
    v[0].vt = VT_LPWSTR; v[0].pwszVal = (WCHAR *)L"C:\\app.ico"; v[1].vt = VT_I4; v[1].lVal = 3;
    MUST(IPropertyStorage_WriteMultiple(prop, 1, ps, v, 0));
    MUST(IPersistFile_Save(file, name, TRUE));
    if (!strstr(text = read_file(name), "ICONFILE=C:\\app.ico\r\n") || strstr(text, "ICONINDEX")) { printf("FAIL icon only: %s\n", text); return 1; }
    MUST(IPropertyStorage_WriteMultiple(prop, 2, ps, v, 0));
    MUST(IPersistFile_Save(file, name, TRUE));
    if (!strstr(text = read_file(name), "ICONINDEX=3\r\n")) { printf("FAIL icon and index: %s\n", text); return 1; }
    MUST(IPropertyStorage_Commit(prop, 0)); IPropertyStorage_Release(prop);
    MUST(IPersistFile_Load(file, name, 0));
    MUST(IPropertySetStorage_Open(set, &FMTID_Intshcut, STGM_READ, &prop));
    MUST(IPropertyStorage_ReadMultiple(prop, 1, ps, &got));
    if (got.vt != VT_LPWSTR || wcscmp(got.pwszVal, L"C:\\app.ico")) { printf("FAIL read back, type %u\n", got.vt); return 1; }
    IPropertyStorage_Release(prop); IPropertySetStorage_Release(set); IPersistFile_Release(file); url->lpVtbl->Release(url);
    DeleteFileW(name); puts("CHECK OK"); return 0;
}
