/* A thread commits a composition, then is quiet for 13 s while it holds the loader lock (as a thread loading a DLL does).
 * The compositor must leave it alone. It used to suspend the thread after 10 s without a commit and then wait for the
 * loader lock itself, so neither ever ran again: the window froze. */
#define COBJMACROS
#include <windows.h>
#include <dcomp.h>
#include <stdio.h>

LONG WINAPI LdrLockLoaderLock(ULONG, ULONG *, ULONG_PTR *);
LONG WINAPI LdrUnlockLoaderLock(ULONG, ULONG_PTR);
static IDCompositionDevice *device;

static DWORD WINAPI quiet_thread(void *arg)
{
    ULONG_PTR cookie; ULONG state; int i;
    for (i = 0; i < 150; i++) { IDCompositionDevice_Commit(device); Sleep(2); }
    LdrLockLoaderLock(0, &state, &cookie);
    for (i = 0; i < 130; i++) Sleep(100);
    LdrUnlockLoaderLock(0, cookie);
    return 0;
}

int main(void)
{
    static const GUID iid = {0xc37ea93a, 0xe7aa, 0x450d, {0xb1, 0x6f, 0x97, 0x46, 0xcb, 0x04, 0x07, 0xf3}};
    IDCompositionTarget *target; IDCompositionVisual *visual; HANDLE thread; DWORD r; HWND hwnd; HRESULT hr;
    hwnd = CreateWindowA("static", "quiet", WS_POPUP | WS_VISIBLE, 0, 0, 100, 100, 0, 0, 0, 0);
    if (FAILED(hr = DCompositionCreateDevice(NULL, &iid, (void **)&device))
            || FAILED(hr = IDCompositionDevice_CreateTargetForHwnd(device, hwnd, TRUE, &target))
            || FAILED(hr = IDCompositionDevice_CreateVisual(device, &visual))
            || FAILED(hr = IDCompositionTarget_SetRoot(target, visual)))
    { printf("FAIL setup %#lx\n", hr); return 2; }
    thread = CreateThread(NULL, 0, quiet_thread, NULL, 0, NULL);
    r = WaitForSingleObject(thread, 25000);
    puts(r ? "FAIL the quiet thread never came back" : "CHECK OK");
    fflush(stdout);
    TerminateProcess(GetCurrentProcess(), r != 0);
}
