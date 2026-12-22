/* Windows.ApplicationModel.DataTransfer.Clipboard: text must reach the Win32 clipboard */
#define COBJMACROS
#define WIDL_using_Windows_ApplicationModel_DataTransfer
#include <stdio.h>
#include <windows.h>
#include <initguid.h>
#include <roapi.h>
#include <winstring.h>
#include <windows.applicationmodel.datatransfer.h>
#define CHECK(x) do { HRESULT h_ = (x); if (FAILED(h_)) { printf("FAIL %s %#lx\n", #x, h_); bad++; } } while (0)
static HSTRING str(const WCHAR *s) { HSTRING h; WindowsCreateString(s, wcslen(s), &h); return h; }
int main(void)
{
    const WCHAR *C = L"Windows.ApplicationModel.DataTransfer.Clipboard", *P = L"Windows.ApplicationModel.DataTransfer.DataPackage";
    IClipboardStatics *clip = NULL; IInspectable *obj = NULL; IDataPackage *pkg = NULL; HANDLE h; int bad = 0;
    RoInitialize(RO_INIT_SINGLETHREADED);
    CHECK(RoGetActivationFactory(str(C), &IID_IClipboardStatics, (void **)&clip));
    CHECK(RoActivateInstance(str(P), &obj));
    if (!clip || !obj) { puts("CHECK FAILED"); return 1; }
    CHECK(IInspectable_QueryInterface(obj, &IID_IDataPackage, (void **)&pkg));
    CHECK(IDataPackage_SetText(pkg, str(L"h\xe9llo")));
    CHECK(IClipboardStatics_SetContent(clip, pkg));
    CHECK(IClipboardStatics_Flush(clip));
    if (!OpenClipboard(NULL)) { puts("FAIL open"); bad++; }
    h = GetClipboardData(CF_UNICODETEXT);
    if (!h || wcscmp(GlobalLock(h), L"h\xe9llo")) { puts("FAIL text not on the Win32 clipboard"); bad++; }
    CloseClipboard();
    puts(bad ? "CHECK FAILED" : "CHECK OK"); return bad;
}
