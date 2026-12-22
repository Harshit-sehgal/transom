/* httpsget HOST: GET https://HOST/ through WinHTTP (Schannel and crypt32); print the status and the cipher Schannel
 * reports. Windows never negotiates a TLS cipher it cannot name, so cipher 0 fails (apps like .NET drop the connection). */
#include <windows.h>
#include <winhttp.h>
#include <stdio.h>
#define SECURITY_WIN32
#include <sspi.h>
#include <schannel.h>
typedef struct { SecPkgContext_ConnectionInfo ConnectionInfo; SecPkgContext_CipherInfo CipherInfo; } SECINFO;
int main(int argc, char **argv)
{
    WCHAR host[256]; HINTERNET s, c, r; DWORD code = 0, len = sizeof(code);
    MultiByteToWideChar(CP_ACP, 0, argc > 1 ? argv[1] : "www.marticliment.com", -1, host, 256);
    s = WinHttpOpen(L"check", WINHTTP_ACCESS_TYPE_DEFAULT_PROXY, NULL, NULL, 0);
    c = WinHttpConnect(s, host, 443, 0);
    r = WinHttpOpenRequest(c, L"GET", L"/", NULL, NULL, NULL, WINHTTP_FLAG_SECURE);
    if (!WinHttpSendRequest(r, NULL, 0, NULL, 0, 0, 0) || !WinHttpReceiveResponse(r, NULL))
    { printf("FAIL %ls error %lu\n", host, GetLastError()); return 1; }
    WinHttpQueryHeaders(r, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, NULL, &code, &len, NULL);
    {
        SECINFO info; DWORD size = sizeof(info);
        if (!WinHttpQueryOption(r, 151 /* WINHTTP_OPTION_SECURITY_INFO */, &info, &size)) { printf("FAIL no security info %lu\n", GetLastError()); return 1; }
        printf("%s %ls status %lu cipher %#x (%ls) strength %lu hash %#x\n", info.ConnectionInfo.aiCipher ? "ok" : "FAIL", host, code,
               info.ConnectionInfo.aiCipher, info.CipherInfo.szCipher, info.ConnectionInfo.dwCipherStrength, info.ConnectionInfo.aiHash);
        return !info.ConnectionInfo.aiCipher;
    }
}
