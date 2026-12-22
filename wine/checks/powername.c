/* NtPowerInformation level 58: one stable, distinct notification name for each power setting. */
#include <windows.h>
#include <stdio.h>
LONG WINAPI NtPowerInformation(int, void *, ULONG, void *, ULONG);
static int bad;
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); bad++; } } while (0)
int main(void)
{
    BYTE in[20] = {1}; ULONGLONG a = 0, b = 0, c = 0, guard[2] = {0, 0x7e7e};
    CHECK(!NtPowerInformation(58, in, sizeof(in), &a, 8)); CHECK(a);
    CHECK(!NtPowerInformation(58, in, sizeof(in), &b, 8)); CHECK(a == b);
    in[19] = 1; CHECK(!NtPowerInformation(58, in, sizeof(in), &c, 8)); CHECK(a != c);
    CHECK(!NtPowerInformation(58, in, sizeof(in), guard, 16)); CHECK(guard[1] == 0x7e7e);
    CHECK(NtPowerInformation(58, in, sizeof(in), &c, 4) == (LONG)0xc0000023);
    {   /* level 59: current value of a power setting */
        GUID disp = {0x2b84c20e,0xad23,0x4ddf,{0x93,0xdb,0x05,0xff,0xbd,0x7e,0xfc,0xa5}}, other = {1};
        ULONG v[5] = {9,9,9,9,0x7e7e};
        CHECK(!NtPowerInformation(59, &disp, 16, v, 16)); CHECK(v[2] == 4 && v[3] == 1 && v[4] == 0x7e7e);
        CHECK(NtPowerInformation(59, &disp, 16, v, 12) == (LONG)0xc0000023);
        CHECK(NtPowerInformation(59, &disp, 8, v, 16) == (LONG)0xc000000d);
        CHECK(NtPowerInformation(59, &other, 16, v, 16) < 0);
    }
    puts(bad ? "CHECK FAILED" : "CHECK OK"); return bad;
}
