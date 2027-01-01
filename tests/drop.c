/* Real OLE drag source and target, independent of clipboard contents. */
#define INITGUID
#define COBJMACROS
#define UNICODE
#include <windows.h>
#include <ole2.h>
#include <shlobj.h>
#include <stdio.h>
#include <shellscalingapi.h>

static unsigned stage;
static UINT changed_dpi;
static BOOL returning;
/* More than one pipeful, so the sender must progress while reading. */
static WCHAR return_text[90001];

/* OLE only, without the WM_DROPFILES fallback. */
static HRESULT WINAPI target_query(IDropTarget *target, REFIID iid, void **out)
{
    *out = NULL;
    if (!IsEqualIID(iid, &IID_IUnknown) && !IsEqualIID(iid, &IID_IDropTarget)) return E_NOINTERFACE;
    *out = target;
    IDropTarget_AddRef(target);
    return S_OK;
}

static ULONG WINAPI target_ref(IDropTarget *target) { return 2; } /* static lifetime */

static HRESULT WINAPI target_enter(IDropTarget *target, IDataObject *obj, DWORD keys, POINTL pt, DWORD *effect)
{
    *effect &= DROPEFFECT_COPY;
    return S_OK;
}

static HRESULT WINAPI target_over(IDropTarget *target, DWORD keys, POINTL pt, DWORD *effect)
{
    *effect &= DROPEFFECT_COPY;
    return S_OK;
}

static HRESULT WINAPI target_leave(IDropTarget *target) { return S_OK; }

static HRESULT WINAPI target_drop(IDropTarget *target, IDataObject *obj, DWORD keys, POINTL pt, DWORD *effect)
{
    FORMATETC fmt = {stage ? CF_HDROP : CF_UNICODETEXT, NULL, DVASPECT_CONTENT, -1, TYMED_HGLOBAL};
    STGMEDIUM med = {0};
    BOOL ok = FALSE;
    if (SUCCEEDED(IDataObject_GetData(obj, &fmt, &med)))
    {
        if (!stage)
        {
            static const WCHAR expected[] = L"Transom\r\n\u2605";
            void *text = GlobalLock(med.hGlobal);
            SIZE_T size = returning ? sizeof(return_text) : sizeof(expected);
            ok = text && GlobalSize(med.hGlobal) >= size && !memcmp(text, returning ? return_text : expected, size);
            if (text) GlobalUnlock(med.hGlobal);
        }
        else
        {
            WCHAR path[MAX_PATH], expected[MAX_PATH];
            DWORD len = GetFullPathNameW(L"Downloads\\M\u00e9lanie #1.txt", MAX_PATH, expected, NULL);
            ok = len && len < MAX_PATH && DragQueryFileW(med.hGlobal, 0xffffffff, NULL, 0) == 1 &&
                 DragQueryFileW(med.hGlobal, 0, path, MAX_PATH) && !lstrcmpiW(path, expected);
        }
        ReleaseStgMedium(&med);
    }
    *effect &= DROPEFFECT_COPY;
    if (!ok || !*effect)
    {
        *effect = DROPEFFECT_NONE;
        PostQuitMessage(10 + stage);
    }
    else if (++stage == 2) PostQuitMessage(0);
    else
    {
        FILE *f = fopen("Downloads/text-ok", "w");
        if (f) fclose(f);
        else PostQuitMessage(12);
    }
    return S_OK;
}

static IDropTargetVtbl target_vtbl = {target_query, target_ref, target_ref, target_enter, target_over,
                                      target_leave, target_drop};
static IDropTarget target = {&target_vtbl};

static HRESULT WINAPI get_data(IDataObject *obj, FORMATETC *fmt, STGMEDIUM *med)
{
    WCHAR names[4*MAX_PATH], *next = names;
    DROPFILES *files;
    static const WCHAR text[] = L"Transom\r\n\u2605";
    if (stage == 1 || returning)
    {
        SIZE_T size = returning ? sizeof(return_text) : sizeof(text);
        if (fmt->cfFormat != CF_UNICODETEXT) return DV_E_FORMATETC;
        med->tymed = TYMED_HGLOBAL;
        med->pUnkForRelease = NULL;
        if (!(med->hGlobal = GlobalAlloc(GMEM_MOVEABLE, size))) return E_OUTOFMEMORY;
        memcpy(GlobalLock(med->hGlobal), returning ? return_text : text, size);
        GlobalUnlock(med->hGlobal);
        return S_OK;
    }
    if (fmt->cfFormat != CF_HDROP) return DV_E_FORMATETC;
    if (stage != 3) next += GetFullPathNameW(L"Downloads\\M\u00e9lanie #1.txt", MAX_PATH, next, NULL) + 1;
    next += GetFullPathNameW(L"private.txt", MAX_PATH, next, NULL) + 1;
    next += GetFullPathNameW(L"Downloads\\escape.txt", MAX_PATH, next, NULL) + 1;
    *next++ = 0;
    med->tymed = TYMED_HGLOBAL;
    med->hGlobal = GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, sizeof(*files) + (next - names)*sizeof(WCHAR));
    files = GlobalLock(med->hGlobal);
    files->pFiles = sizeof(*files);
    files->fWide = TRUE;
    memcpy(files + 1, names, (next - names)*sizeof(WCHAR));
    GlobalUnlock(med->hGlobal);
    return S_OK;
}

static HRESULT WINAPI query(IDropSource *source, BOOL escape, DWORD keys)
{
    return escape ? DRAGDROP_S_CANCEL : keys & MK_LBUTTON ? S_OK : DRAGDROP_S_DROP;
}

static HRESULT WINAPI feedback(IDropSource *source, DWORD effect)
{
    return DRAGDROP_S_USEDEFAULTCURSORS;
}

static LRESULT CALLBACK proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp)
{
    if (msg == WM_DPICHANGED)
    {
        RECT *rect = (RECT *)lp;
        changed_dpi = LOWORD(wp);
        SetWindowPos(hwnd, NULL, rect->left, rect->top, rect->right - rect->left,
                     rect->bottom - rect->top, SWP_NOZORDER | SWP_NOACTIVATE);
        return 0;
    }
    if (msg == WM_LBUTTONDOWN)
    {
        static IDropSourceVtbl source_vtbl = {.QueryContinueDrag = query, .GiveFeedback = feedback};
        static IDataObjectVtbl object_vtbl = {.GetData = get_data};
        IDropSource source = {&source_vtbl};
        IDataObject object = {&object_vtbl};
        DWORD effect = 0;
        HRESULT hr = DoDragDrop(&object, &source, stage == 4 ? DROPEFFECT_MOVE : DROPEFFECT_COPY | DROPEFFECT_MOVE, &effect);
        FILE *f = fopen("Downloads/result", "a");
        fprintf(f, "%lx %lu\n", hr, effect);
        fclose(f);
        if (returning) PostQuitMessage(stage == 1 && hr == DRAGDROP_S_DROP && effect == DROPEFFECT_COPY ? 0 : 13);
        else if (stage < 2 && (hr != DRAGDROP_S_DROP || effect != DROPEFFECT_COPY)) PostQuitMessage(3);
        else if (stage == 2 && (hr != DRAGDROP_S_CANCEL || effect)) PostQuitMessage(4);
        else if (stage >= 3 && effect) PostQuitMessage(5);
        else if (++stage == 5) PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

static BOOL CALLBACK monitor(HMONITOR handle, HDC dc, LPRECT rect, LPARAM param)
{
    UINT x = 0, y = 0;
    if (FAILED(GetDpiForMonitor(handle, MDT_EFFECTIVE_DPI, &x, &y))) return FALSE;
    fprintf((FILE *)param, "%u %u\n", x, y);
    return TRUE;
}

int main(int argc, char **argv)
{
    WNDCLASSW cls = {.lpfnWndProc = proc, .lpszClassName = L"TransomDrop",
                     .hbrBackground = CreateSolidBrush(RGB(247, 23, 83)),
                     .hInstance = GetModuleHandleW(NULL)};
    MSG msg;
    HWND hwnd;
    BOOL receiving = argc == 2 && !strcmp(argv[1], "--receive");
    returning = argc == 2 && !strcmp(argv[1], "--return");
    if (returning)
        for (unsigned i = 0; i < ARRAYSIZE(return_text) - 1; i++) return_text[i] = 'a' + i % 26;
    if (argc == 2 && !strcmp(argv[1], "--watch"))
    {
        FILE *file = fopen("Downloads/changes", "w");
        if (!file || FAILED(SetProcessDpiAwareness(PROCESS_PER_MONITOR_DPI_AWARE))) return 6;
        if (!RegisterClassW(&cls) || !(hwnd = CreateWindowW(cls.lpszClassName, L"Transom outputs",
                WS_OVERLAPPEDWINDOW | WS_VISIBLE, 40, 40, 300, 200, NULL, NULL, cls.hInstance, NULL))) return 2;
        while (GetFileAttributesA("Downloads/done") == INVALID_FILE_ATTRIBUTES)
        {
            UINT x = 0, y = 0;
            while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) DispatchMessageW(&msg);
            GetDpiForMonitor(MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), MDT_EFFECTIVE_DPI, &x, &y);
            fprintf(file, "%u %u %u %u\n", GetDpiForWindow(hwnd), x, y, changed_dpi);
            if (!EnumDisplayMonitors(NULL, NULL, monitor, (LPARAM)file)) return 7;
            fputc('\n', file);
            fflush(file);
            Sleep(100);
        }
        fclose(file);
        return 0;
    }
    if (argc == 2 && !strcmp(argv[1], "--dpi"))
    {
        FILE *file = fopen("Downloads/dpi", "w");
        if (!file || FAILED(SetProcessDpiAwareness(PROCESS_PER_MONITOR_DPI_AWARE))) return 6;
        if (!EnumDisplayMonitors(NULL, NULL, monitor, (LPARAM)file)) return 7;
        fclose(file);
        return 0;
    }
    if (receiving) cls.lpfnWndProc = DefWindowProcW;
    if (FAILED(OleInitialize(NULL)) || !RegisterClassW(&cls)) return 1;
    hwnd = CreateWindowW(cls.lpszClassName, L"Transom drag", WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                         40, 40, 300, 200, NULL, NULL, cls.hInstance, NULL);
    if (!hwnd || ((receiving || returning) && FAILED(RegisterDragDrop(hwnd, &target)))) return 2;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) DispatchMessageW(&msg);
    if (receiving || returning) RevokeDragDrop(hwnd);
    OleUninitialize();
    return msg.wParam;
}
