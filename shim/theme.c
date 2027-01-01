/* Apply desktop preferences in this prefix and notify open Windows programs. */
#include <windows.h>
#include <wchar.h>

static int set_value(const WCHAR *key, const WCHAR *name, DWORD value)
{
    DWORD old, size = sizeof(old);
    if (!RegGetValueW(HKEY_CURRENT_USER, key, name, RRF_RT_REG_DWORD, NULL, &old, &size) && old == value) return 0;
    if (RegSetKeyValueW(HKEY_CURRENT_USER, key, name, REG_DWORD, &value, sizeof(value))) return -1;
    return 1;
}

int wmain(int argc, WCHAR **argv)
{
    static const WCHAR key[] = L"Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize";
    static const WCHAR dwm[] = L"Software\\Microsoft\\Windows\\DWM";
    DWORD_PTR result;
    DWORD color = 0;
    int a, b;
    BOOL changed = FALSE;
    if (argc < 2 || argc > 3) return 2;
    if (argc == 3)
    {
        if (wcslen(argv[2]) != 6 || wcsspn(argv[2], L"0123456789abcdefABCDEF") != 6) return 2;
        color = 0xff000000 | wcstoul(argv[2], NULL, 16);
    }
    if (lstrcmpW(argv[1], L"accent") || argc != 3)
    {
        DWORD light = !lstrcmpW(argv[1], L"light");
        if (!light && lstrcmpW(argv[1], L"dark")) return 2;
        a = set_value(key, L"AppsUseLightTheme", light);
        b = set_value(key, L"SystemUsesLightTheme", light);
        if (a < 0 || b < 0) return 1;
        changed = a || b;
    }
    if (argc == 3)
    {
        DWORD abgr = (color & 0xff00ff00) | ((color >> 16) & 255) | ((color & 255) << 16);
        a = set_value(dwm, L"ColorizationColor", color);
        b = set_value(dwm, L"AccentColor", abgr);
        if (a < 0 || b < 0) return 1;
        if (a || b)
        {
            SendMessageTimeoutW(HWND_BROADCAST, WM_DWMCOLORIZATIONCOLORCHANGED, color, 0, SMTO_ABORTIFHUNG, 500, &result);
            changed = TRUE;
        }
    }
    if (changed) SendMessageTimeoutW(HWND_BROADCAST, WM_SETTINGCHANGE, 0, (LPARAM)L"ImmersiveColorSet",
                                    SMTO_ABORTIFHUNG, 500, &result);
    return 0;
}
