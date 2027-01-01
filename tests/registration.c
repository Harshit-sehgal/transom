/* Failing to marshal a local server must leave its class available for a retry. */
#define COBJMACROS
#include <windows.h>
#include <objbase.h>
#include <servprov.h>
#include <stdio.h>

static const CLSID clsid = {0x36cb6843,0xfbd8,0x4577,{0xb5,0xac,0xcd,0x41,0x82,0xa4,0x78,0xb9}};
static const CLSID missing = {0x368f7cbc,0x389e,0x4625,{0x9a,0xb2,0x14,0x0,0x41,0x50,0x08,0xf3}};
static LONG refs = 1;

static ULONG WINAPI add(IClassFactory *self) { return InterlockedIncrement(&refs); }
static ULONG WINAPI release(IClassFactory *self) { return InterlockedDecrement(&refs); }

static HRESULT WINAPI query(IClassFactory *self, REFIID iid, void **out)
{
    *out = NULL;
    if (!IsEqualIID(iid, &IID_IUnknown) && !IsEqualIID(iid, &IID_IClassFactory)) return E_NOINTERFACE;
    *out = self;
    add(self);
    return S_OK;
}

static HRESULT WINAPI create(IClassFactory *self, IUnknown *outer, REFIID iid, void **out)
{
    *out = NULL;
    return E_NOTIMPL;
}

static HRESULT WINAPI lock(IClassFactory *self, BOOL locked) { return S_OK; }
static IClassFactoryVtbl methods = {query, add, release, create, lock};
static IClassFactory factory = {&methods};

static int check_registration(void)
{
    CLSID original;
    IClassFactory *found = NULL;
    DWORD cookie = 0xdeadbeef;
    HRESULT hr, restored, lookup;

    /* CoRegisterPSClsid changes only this process. Restore the real mapping before retrying. */
    if (CoGetPSClsid(&IID_IServiceProvider, &original) != S_OK) return 2;
    if (CoRegisterPSClsid(&IID_IServiceProvider, &missing) != S_OK) return 3;
    hr = CoRegisterClassObject(&clsid, (IUnknown *)&factory, CLSCTX_LOCAL_SERVER, REGCLS_MULTIPLEUSE, &cookie);
    restored = CoRegisterPSClsid(&IID_IServiceProvider, &original);
    if (restored != S_OK) return 4;
    /* MULTIPLEUSE would also have published the factory in this process. */
    lookup = CoGetClassObject(&clsid, CLSCTX_INPROC_SERVER, NULL, &IID_IClassFactory, (void **)&found);
    if (found) IClassFactory_Release(found);
    printf("Marshal failure %#lx, cookie %lu, references %ld, lookup %#lx\n", hr, cookie, refs, lookup);
    if (hr != E_NOINTERFACE || cookie || refs != 1 || lookup != REGDB_E_CLASSNOTREG) return 5;

    hr = CoRegisterClassObject(&clsid, (IUnknown *)&factory, CLSCTX_LOCAL_SERVER, REGCLS_SINGLEUSE, &cookie);
    if (hr != S_OK || !cookie) return 6;
    if (CoRevokeClassObject(cookie) != S_OK || refs != 1) return 7;
    return 0;
}

int main(void)
{
    int result;
    if (FAILED(CoInitializeEx(NULL, COINIT_MULTITHREADED))) return 1;
    result = check_registration();
    CoUninitialize();
    if (!result) printf("Registration retry passed (%u-bit)\n", (unsigned)(8 * sizeof(void *)));
    return result;
}
