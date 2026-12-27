/* Real OLE drag source. Its data never goes through the system clipboard. */
#define COBJMACROS
#define UNICODE
#include <windows.h>
#include <ole2.h>
#include <shlobj.h>
#include <stdio.h>
#include <shellscalingapi.h>

static unsigned stage;

static HRESULT WINAPI get_data(IDataObject *obj, FORMATETC *fmt, STGMEDIUM *med)
{
    WCHAR names[4*MAX_PATH], *next = names;
    DROPFILES *files;
    static const WCHAR text[] = L"Transom\r\n\u2605";
    if (stage == 1)
    {
        if (fmt->cfFormat != CF_UNICODETEXT) return DV_E_FORMATETC;
        med->tymed = TYMED_HGLOBAL;
        med->hGlobal = GlobalAlloc(GMEM_MOVEABLE, sizeof(text));
        memcpy(GlobalLock(med->hGlobal), text, sizeof(text));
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
        if (stage < 2 && (hr != DRAGDROP_S_DROP || effect != DROPEFFECT_COPY)) PostQuitMessage(3);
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
    if (argc == 2 && !strcmp(argv[1], "--watch"))
    {
        FILE *file = fopen("Downloads/changes", "w");
        if (!file || FAILED(SetProcessDpiAwareness(PROCESS_PER_MONITOR_DPI_AWARE))) return 6;
        if (!RegisterClassW(&cls) || !CreateWindowW(cls.lpszClassName, L"Transom outputs",
                WS_OVERLAPPEDWINDOW | WS_VISIBLE, 40, 40, 300, 200, NULL, NULL, cls.hInstance, NULL)) return 2;
        while (GetFileAttributesA("Downloads/done") == INVALID_FILE_ATTRIBUTES)
        {
            while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) DispatchMessageW(&msg);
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
    if (FAILED(OleInitialize(NULL)) || !RegisterClassW(&cls)) return 1;
    if (!CreateWindowW(cls.lpszClassName, L"Transom drag", WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                       40, 40, 300, 200, NULL, NULL, cls.hInstance, NULL)) return 2;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) DispatchMessageW(&msg);
    OleUninitialize();
    return msg.wParam;
}
