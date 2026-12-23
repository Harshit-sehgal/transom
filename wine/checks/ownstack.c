/* A thread that moves to a stack of its own, reserved without access and with one guard page, as Cygwin does. */
#include <windows.h>
#include <stdio.h>
#include <string.h>
static char *base; static int depth_ok;
static __attribute__((noinline)) int deep(int n) { volatile char b[3000]; b[0] = n; b[2999] = n; return n ? deep(n - 1) + (b[0] != (char)n) : 0; }
static void work(void) { depth_ok = deep(200) == 0; }           /* about 600 KB */
void run_on(void *stack, void (*fn)(void));
__asm__(".globl run_on\nrun_on:\n pushq %rbp\n movq %rsp,%rbp\n movq %rcx,%rsp\n subq $32,%rsp\n call *%rdx\n movq %rbp,%rsp\n popq %rbp\n ret\n");
int main(void)
{
    const SIZE_T size = 0x200000; NT_TIB *tib = (NT_TIB *)NtCurrentTeb(); void **dealloc = (void **)((char *)tib + 0x1478), *old[3];
    base = VirtualAlloc(NULL, size, MEM_RESERVE, PAGE_NOACCESS);
    if (!VirtualAlloc(base + size - 0x10000, 0x10000, MEM_COMMIT, PAGE_READWRITE)) return 99;
    if (!VirtualAlloc(base + size - 0x13000, 0x3000, MEM_COMMIT, PAGE_READWRITE | PAGE_GUARD)) return 98;
    old[0] = tib->StackBase; old[1] = tib->StackLimit; old[2] = *dealloc;
    tib->StackBase = base + size; tib->StackLimit = base + size - 0x10000; *dealloc = base;
    run_on(base + size - 256, work);
    tib->StackBase = old[0]; tib->StackLimit = old[1]; *dealloc = old[2];
    puts(depth_ok ? "CHECK OK" : "CHECK FAILED"); return !depth_ok;
}
