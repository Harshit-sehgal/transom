/* A pipe or a named event without a security descriptor of its own still has an owner and a group. */
#include <windows.h>
#include <stdio.h>
int main(void)
{
    HANDLE r, w, h[3]; char buf[1000]; DWORD n; PSID owner, group; BOOL def, bad = FALSE; int i;
    CreatePipe(&r, &w, NULL, 0); h[0] = r; h[1] = w; h[2] = CreateEventA(NULL, FALSE, FALSE, "some event");
    for (i = 0; i < 3; i++)
    {
        owner = group = NULL;
        if (!GetKernelObjectSecurity(h[i], OWNER_SECURITY_INFORMATION | GROUP_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION, buf, sizeof(buf), &n)) { printf("error %lu\n", GetLastError()); bad = TRUE; continue; }
        GetSecurityDescriptorOwner(buf, &owner, &def); GetSecurityDescriptorGroup(buf, &group, &def);
        if (!owner || !group || !IsValidSid(owner) || !IsValidSid(group)) { printf("FAIL %d: owner %p group %p\n", i, owner, group); bad = TRUE; }
    }
    puts(bad ? "CHECK FAILED" : "CHECK OK"); return bad;
}
