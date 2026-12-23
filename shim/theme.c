/* theme dark|light: set the Windows colour theme, and tell the open programs when it changes. Started by transom. */
#include <windows.h>
int wmain( int argc, WCHAR **argv )
{
    static const WCHAR key[] = L"Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize";
    static const WCHAR *names[] = {L"AppsUseLightTheme", L"SystemUsesLightTheme"};
    DWORD light, old, size, i, changed = 0; DWORD_PTR r;

    if (argc != 2 || (lstrcmpW( argv[1], L"dark" ) && lstrcmpW( argv[1], L"light" ))) return 2;
    light = !lstrcmpW( argv[1], L"light" );
    for (i = 0; i < 2; i++)
    {
        size = sizeof(old);
        if (!RegGetValueW( HKEY_CURRENT_USER, key, names[i], RRF_RT_REG_DWORD, NULL, &old, &size ) && old == light) continue;
        if (RegSetKeyValueW( HKEY_CURRENT_USER, key, names[i], REG_DWORD, &light, sizeof(light) )) return 1;
        changed = 1;
    }
    if (changed) SendMessageTimeoutW( HWND_BROADCAST, WM_SETTINGCHANGE, 0, (LPARAM)L"ImmersiveColorSet", SMTO_ABORTIFHUNG, 500, &r );
    return 0;
}
