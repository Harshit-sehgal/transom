/* Lists the printers, and prints one page to the first one when an argument is given.
 * x86_64-w64-mingw32-gcc printers.c -o printers.exe -lwinspool -lgdi32 */
#include <windows.h>
#include <winspool.h>
#include <stdio.h>

int main(int argc, char **argv)
{
    static BYTE buffer[65536];
    PRINTER_INFO_4A *info = (void *)buffer;
    DOCINFOA doc = {sizeof(doc), "Transom check"};
    DWORD need, count = 0, i;
    HDC dc;

    if (!EnumPrintersA(PRINTER_ENUM_LOCAL, NULL, 4, buffer, sizeof(buffer), &need, &count)) return printf("error %lu\n", GetLastError()), 1;
    for (i = 0; i < count; i++) printf("%s\n", info[i].pPrinterName);
    if (argc < 2 || !count) return !count;
    dc = CreateDCA("WINSPOOL", argv[1], NULL, NULL);
    if (!dc) return printf("no dc\n"), 1;
    if (StartDocA(dc, &doc) <= 0 || StartPage(dc) <= 0) return printf("no job\n"), 1;
    TextOutA(dc, 300, 300, "Printed from a Windows program", 30);
    EndPage(dc);
    printf("job %s\n", EndDoc(dc) > 0 ? "sent" : "failed");
    return 0;
}
