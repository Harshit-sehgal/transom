/* A pseudo console that inherits the cursor position (Cygwin, MSYS2 and Git Bash create theirs
   this way) asks its terminal for the position, starts there, and follows ResizePseudoConsole:
   without touching the lines above that it does not know, while a line is typed at the bottom, and
   while another screen buffer is shown. */
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <stdio.h>
#include <string.h>

#ifndef PSEUDOCONSOLE_INHERIT_CURSOR
#define PSEUDOCONSOLE_INHERIT_CURSOR 1
#endif
#ifndef PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE
#define PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE 0x00020016
#endif

static char seen[65536];
static volatile LONG seen_len;
static HANDLE from_console, to_console;

static DWORD WINAPI reader(void *arg)
{
    DWORD n;
    (void)arg;
    while (seen_len < (LONG)sizeof(seen) - 1 &&
           ReadFile(from_console, seen + seen_len, sizeof(seen) - 1 - seen_len, &n, NULL) && n)
        InterlockedExchangeAdd(&seen_len, n);
    return 0;
}

static int wait_for(const char *text)
{
    for (int i = 0; i < 100; i++) {
        if (strstr(seen, text)) return 1;
        Sleep(100);
    }
    printf("not seen: %s\n", text);
    return 0;
}

static int child(void)
{
    CONSOLE_SCREEN_BUFFER_INFO info;
    HANDLE out = CreateFileW(L"CONOUT$", GENERIC_READ | GENERIC_WRITE,
                             FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL);
    char buf[100];
    DWORD n;

    if (!GetConsoleScreenBufferInfo(out, &info)) return 1;
    sprintf(buf, "at-%d-%d.", info.dwCursorPosition.X, info.dwCursorPosition.Y);
    WriteFile(out, buf, strlen(buf), &n, NULL);
    for (int i = 0; i < 100; i++) {
        if (!GetConsoleScreenBufferInfo(out, &info)) return 1;
        if (info.dwSize.X != 80) break;
        Sleep(100);
    }
    sprintf(buf, "\r\nsize-%d-%d.", info.dwSize.X, info.dwSize.Y);
    WriteFile(out, buf, strlen(buf), &n, NULL);

    /* read a line on the last row; the parent makes the console smaller meanwhile */
    HANDLE in = CreateFileW(L"CONIN$", GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
                            NULL, OPEN_EXISTING, 0, NULL);
    COORD last = {0, info.dwSize.Y - 1};
    SetConsoleCursorPosition(out, last);
    WriteFile(out, "prompt>", 7, &n, NULL);
    char line[200] = "";
    if (!ReadConsoleA(in, line, sizeof(line) - 1, &n, NULL)) return 1;
    line[n] = 0;
    GetConsoleScreenBufferInfo(out, &info);
    line[strcspn(line, "\r\n")] = 0;
    sprintf(buf, "\r\nread-%d-%s-%d.", (int)strlen(line), line + strlen(line) - 3, info.dwSize.Y);
    WriteFile(out, buf, strlen(buf), &n, NULL);

    /* show a second buffer during a change */
    HANDLE other = CreateConsoleScreenBuffer(GENERIC_READ | GENERIC_WRITE, 0, NULL, CONSOLE_TEXTMODE_BUFFER, NULL);
    SetConsoleActiveScreenBuffer(other);
    WriteFile(other, "second.", 7, &n, NULL);
    for (int i = 0; i < 100; i++) {
        if (!GetConsoleScreenBufferInfo(other, &info)) return 1;
        if (info.dwSize.X == 50) break;
        Sleep(100);
    }
    SetConsoleActiveScreenBuffer(out);
    GetConsoleScreenBufferInfo(out, &info);
    sprintf(buf, "\r\nback-%d-%d.", info.dwSize.X, info.dwSize.Y);
    WriteFile(out, buf, strlen(buf), &n, NULL);
    return 0;
}

int main(int argc, char **argv)
{
    HRESULT (WINAPI *create)(COORD, HANDLE, HANDLE, DWORD, void **);
    HRESULT (WINAPI *resize)(void *, COORD);
    void (WINAPI *destroy)(void *);
    HMODULE k32 = GetModuleHandleW(L"kernel32.dll");
    HANDLE in_read, out_write;
    STARTUPINFOEXA si = {{sizeof(si)}};
    PROCESS_INFORMATION pi;
    COORD size = {80, 25};
    SIZE_T attr_size = 0;
    char cmd[MAX_PATH + 20];
    int ok = 0;
    DWORD n;
    void *pc;

    if (argc > 1) return child();

    create = (void *)GetProcAddress(k32, "CreatePseudoConsole");
    resize = (void *)GetProcAddress(k32, "ResizePseudoConsole");
    destroy = (void *)GetProcAddress(k32, "ClosePseudoConsole");
    CreatePipe(&in_read, &to_console, NULL, 0);
    CreatePipe(&from_console, &out_write, NULL, 0);
    if (create(size, in_read, out_write, PSEUDOCONSOLE_INHERIT_CURSOR, &pc)) {
        printf("CHECK FAILED: no pseudo console\n");
        return 1;
    }
    CreateThread(NULL, 0, reader, NULL, 0, NULL);

    InitializeProcThreadAttributeList(NULL, 1, 0, &attr_size);
    si.lpAttributeList = HeapAlloc(GetProcessHeap(), 0, attr_size);
    InitializeProcThreadAttributeList(si.lpAttributeList, 1, 0, &attr_size);
    UpdateProcThreadAttribute(si.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE,
                              pc, sizeof(pc), NULL, NULL);
    si.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    strcpy(cmd, "\"");
    GetModuleFileNameA(NULL, cmd + 1, MAX_PATH);
    strcat(cmd, "\" child");
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, EXTENDED_STARTUPINFO_PRESENT, NULL, NULL,
                        &si.StartupInfo, &pi)) {
        printf("CHECK FAILED: no child, error %lu\n", GetLastError());
        return 1;
    }

    if (wait_for("\x1b[6n")) {
        WriteFile(to_console, "\x1b[5;3R", 6, &n, NULL);
        if (wait_for("at-2-4.")) {
            COORD bigger = {100, 30};
            ok = !resize(pc, bigger) && wait_for("size-100-30.");
            if (strstr(seen, "\x1b[H\x1b[K")) {
                printf("the lines above were cleared\n");
                ok = 0;
            }
            if (ok && (ok = wait_for("prompt>"))) {
                COORD small = {40, 8}, narrow = {50, 9};
                char typed[62];
                memset(typed, 'x', sizeof(typed));
                WriteFile(to_console, typed, 50, &n, NULL);
                Sleep(500);
                resize(pc, small);
                Sleep(500);
                WriteFile(to_console, "yyyyyyyyyend\r", 13, &n, NULL);
                ok = wait_for("read-62-end-8.") && wait_for("second.");
                if (ok) ok = !resize(pc, narrow) && wait_for("back-50-9.");
            }
        }
    }
    WaitForSingleObject(pi.hProcess, 15000);
    destroy(pc);
    if (strstr(seen, "\x1b[2J")) {
        printf("the screen was cleared\n");
        ok = 0;
    }
    printf(ok ? "CHECK OK\n" : "CHECK FAILED\n");
    return !ok;
}
