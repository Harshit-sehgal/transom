/* CoreApplication: the same property map must come back each time and keep what is stored in it. */
#define COBJMACROS
#include <initguid.h>
#include <windows.h>
#include <roapi.h>
#include <winstring.h>
#include <inspectable.h>
#include <stdio.h>
static int bad;
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); bad++; } } while (0)
DEFINE_GUID(IID_Core, 0x0aacf7a4,0x5e1d,0x49df,0x80,0x34,0xfb,0x6a,0x68,0xbc,0x5e,0xd1);
DEFINE_GUID(IID_Life, 0x17b0e613,0x942a,0x422d,0x90,0x4c,0xf9,0x0d,0xc7,0x1a,0x7d,0xae);
DEFINE_GUID(IID_Map, 0x1b0d3570,0x0877,0x5ec2,0x8a,0x2c,0x3b,0x95,0x39,0x50,0x6a,0xca);
#define SLOT(o, n) ((*(void ***)(o))[n])
typedef HRESULT (WINAPI *get_fn)(void *, IUnknown **);
typedef HRESULT (WINAPI *lookup_fn)(void *, HSTRING, IUnknown **);
typedef HRESULT (WINAPI *insert_fn)(void *, HSTRING, IUnknown *, BOOLEAN *);
typedef HRESULT (WINAPI *remove_fn)(void *, HSTRING);
int main(void)
{
    static const WCHAR cls[] = L"Windows.ApplicationModel.Core.CoreApplication";
    HSTRING s, key; IUnknown *core = NULL, *life = NULL, *again = NULL, *a = NULL, *b = NULL, *map = NULL, *got = NULL; BOOLEAN replaced = 7;
    RoInitialize(RO_INIT_MULTITHREADED); WindowsCreateString(cls, wcslen(cls), &s); WindowsCreateString(L"key", 3, &key);
    CHECK(RoGetActivationFactory(s, &IID_Core, (void **)&core) == S_OK); CHECK(RoGetActivationFactory(s, &IID_Life, (void **)&life) == S_OK);
    if (!core || !life) return 99;
    CHECK(IUnknown_QueryInterface(life, &IID_Core, (void **)&again) == S_OK && again == core);
    CHECK(((get_fn)SLOT(core, 11))(core, &a) == S_OK); CHECK(((get_fn)SLOT(life, 7))(life, &b) == S_OK); CHECK(a && a == b);
    CHECK(((get_fn)SLOT(core, 11))(core, NULL) == E_POINTER);
    CHECK(b && IUnknown_QueryInterface(b, &IID_Map, (void **)&map) == S_OK); if (!map) return 98;
    CHECK(FAILED(((lookup_fn)SLOT(map, 6))(map, key, &got))); CHECK(!got);
    CHECK(((insert_fn)SLOT(map, 10))(map, key, core, &replaced) == S_OK); CHECK(!replaced);
    CHECK(((lookup_fn)SLOT(map, 6))(map, key, &got) == S_OK); CHECK(got == core);
    CHECK(((remove_fn)SLOT(map, 11))(map, key) == S_OK);
    {   /* slots 11 and 12 of the private interface: the last chance error event */
        INT64 token = 0; HRESULT (WINAPI *add)(void *, IUnknown *, INT64 *) = SLOT(life, 11); HRESULT (WINAPI *rem)(void *, INT64) = SLOT(life, 12);
        CHECK(add(life, core, &token) == S_OK); CHECK(token); CHECK(rem(life, token) == S_OK); CHECK(add(life, NULL, &token) == E_POINTER);
    }
    puts(bad ? "CHECK FAILED" : "CHECK OK"); return bad;
}
