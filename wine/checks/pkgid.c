/* Package.Current.Id, with and without a package identity. */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <roapi.h>
#include <winstring.h>
#include <inspectable.h>
#include <stdio.h>
static int bad;
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); bad++; } } while (0)
#define SLOT(o, n) ((*(void ***)(o))[n])
DEFINE_GUID(IID_Statics, 0x4e534bdf,0x2960,0x4878,0x97,0xa4,0x96,0x24,0xde,0xb7,0x2f,0x2d);
typedef HRESULT (WINAPI *get_fn)(void *, void *);
static void str(void *id, int slot, const WCHAR *want)
{
    HSTRING s = NULL; HRESULT hr = ((get_fn)SLOT(id, slot))(id, &s); const WCHAR *got = WindowsGetStringRawBuffer(s, NULL);
    if (hr || wcscmp(got, want)) { printf("FAIL slot %d: hr %lx '%ls' not '%ls'\n", slot, hr, got, want); bad++; }
    WindowsDeleteString(s);
}
int main(void)
{
    static const WCHAR cls[] = L"Windows.ApplicationModel.Package";
    HSTRING s; IUnknown *st = NULL, *pkg = NULL, *id = NULL; USHORT v[5] = {0,0,0,0,0x7e7e}; int arch = -1;
    RoInitialize(RO_INIT_MULTITHREADED); WindowsCreateString(cls, wcslen(cls), &s);
    CHECK(RoGetActivationFactory(s, &IID_Statics, (void **)&st) == S_OK); if (!st) return 99;
    SetEnvironmentVariableW(L"WINE_UWP_PACKAGE_FULL_NAME", NULL);
    CHECK(((get_fn)SLOT(st, 6))(st, &pkg) == (HRESULT)0x80073d54); CHECK(!pkg);
    SetEnvironmentVariableW(L"WINE_UWP_PACKAGE_FULL_NAME", L"Some.App_1.20.3.4_x64__ttt1ap7aakyb4");
    CHECK(((get_fn)SLOT(st, 6))(st, &pkg) == S_OK); if (!pkg) return 98;
    SetEnvironmentVariableW(L"WINE_UWP_PACKAGE_FULL_NAME", NULL);
    CHECK(((get_fn)SLOT(pkg, 6))(pkg, &id) == (HRESULT)0x80073d54); CHECK(!id);
    SetEnvironmentVariableW(L"WINE_UWP_PACKAGE_FULL_NAME", L"Some.App_1.20.3.4_x64__ttt1ap7aakyb4");
    SetEnvironmentVariableW(L"WINE_UWP_PACKAGE_FAMILY_NAME", L"Some.App_ttt1ap7aakyb4");
    CHECK(((get_fn)SLOT(pkg, 6))(pkg, &id) == S_OK); if (!id) return 97;
    str(id, 6, L"Some.App"); str(id, 9, L""); str(id, 11, L"ttt1ap7aakyb4"); str(id, 12, L"Some.App_1.20.3.4_x64__ttt1ap7aakyb4"); str(id, 13, L"Some.App_ttt1ap7aakyb4");
    CHECK(((get_fn)SLOT(id, 7))(id, v) == S_OK); CHECK(v[0] == 1 && v[1] == 20 && v[2] == 3 && v[3] == 4 && v[4] == 0x7e7e);
    CHECK(((get_fn)SLOT(id, 8))(id, &arch) == S_OK); CHECK(arch == 9); CHECK(((get_fn)SLOT(id, 6))(id, NULL) == E_INVALIDARG);
    CHECK(IUnknown_Release(id) == 0);
    puts(bad ? "CHECK FAILED" : "CHECK OK"); return bad;
}
