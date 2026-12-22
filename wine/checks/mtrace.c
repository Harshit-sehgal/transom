/* mtrace.so: LD_PRELOAD tracer of live glibc heap memory by calling code. Every 60 s it writes the stacks holding the
 * most live bytes to $MTRACE_OUT.<pid>. Only Linux-side code (drivers, Wine's unix half) uses glibc malloc. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <execinfo.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

extern void *__libc_malloc(size_t), *__libc_calloc(size_t, size_t), *__libc_realloc(void *, size_t), __libc_free(void *);
enum { DEPTH = 6, NPTR = 1 << 23, NSTK = 1 << 16 };
struct ent { void *p; size_t size; unsigned stk; };
struct stk { void *pc[DEPTH]; size_t live, count; };
static struct ent *tab; static struct stk *stks; static volatile int lock, ready; static __thread int busy; static time_t last;

static void take(void) { while (__sync_lock_test_and_set(&lock, 1)) ; }
static void give(void) { __sync_lock_release(&lock); }
static unsigned hp(void *p) { return ((unsigned long)p >> 4) * 2654435761u & (NPTR - 1); }

static unsigned stack_id(void *caller)
{
    unsigned h = ((unsigned long)caller * 2654435761u) & (NSTK - 1);
    for (;; h = (h + 1) & (NSTK - 1))
    {
        if (!stks[h].pc[0]) { stks[h].pc[0] = caller; return h; }
        if (stks[h].pc[0] == caller) return h;
    }
}

static void dump(void)
{
    char name[256]; int fd, i, j, k, top[30] = {0}; FILE *f;
    snprintf(name, sizeof(name), "%s.%d", getenv("MTRACE_OUT") ? getenv("MTRACE_OUT") : "/tmp/mtrace", getpid());
    for (k = 0; k < 30; k++) { top[k] = -1; for (i = 0; i < NSTK; i++) { for (j = 0; j < k; j++) if (top[j] == i) break;
        if (j == k && stks[i].live && (top[k] < 0 || stks[i].live > stks[top[k]].live)) top[k] = i; } }
    if ((fd = open(name, O_WRONLY | O_CREAT | O_APPEND, 0644)) < 0 || !(f = fdopen(fd, "a"))) return;
    fprintf(f, "== %ld\n", (long)time(NULL));
    for (k = 0; k < 30 && top[k] >= 0; k++)
    {
        fprintf(f, "%zu kB in %zu:", stks[top[k]].live >> 10, stks[top[k]].count);
        for (j = 0; j < DEPTH && stks[top[k]].pc[j]; j++)
        {
            Dl_info d; if (dladdr(stks[top[k]].pc[j], &d) && d.dli_fname)
                fprintf(f, " %s+%#lx%s%s", strrchr(d.dli_fname, '/') ? strrchr(d.dli_fname, '/') + 1 : d.dli_fname,
                        (unsigned long)((char *)stks[top[k]].pc[j] - (char *)d.dli_fbase), d.dli_sname ? ":" : "", d.dli_sname ? d.dli_sname : "");
            else fprintf(f, " %p", stks[top[k]].pc[j]);
        }
        fputc('\n', f);
    }
    fclose(f);
}

static void add(void *p, size_t size, void *caller)
{
    unsigned h; time_t now;
    if (!p || !ready || busy) return;
    busy = 1; take();
    for (h = hp(p); tab[h].p && tab[h].p != (void *)1; h = (h + 1) & (NPTR - 1)) ;
    tab[h].p = p; tab[h].size = size; tab[h].stk = stack_id(caller);
    stks[tab[h].stk].live += size; stks[tab[h].stk].count++;
    now = time(NULL); if (now - last >= 60) { last = now; dump(); }
    give(); busy = 0;
}

static void del(void *p)
{
    unsigned h;
    if (!p || !ready || busy) return;
    busy = 1; take();
    for (h = hp(p); tab[h].p; h = (h + 1) & (NPTR - 1))
        if (tab[h].p == p) { stks[tab[h].stk].live -= tab[h].size; stks[tab[h].stk].count--; tab[h].p = (void *)1; break; }
    give(); busy = 0;
}

__attribute__((constructor)) static void init(void)
{
    tab = mmap(NULL, sizeof(*tab) * NPTR, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
    stks = mmap(NULL, sizeof(*stks) * NSTK, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
    last = time(NULL); ready = 1;
}

void *malloc(size_t n) { void *p = __libc_malloc(n); add(p, n, __builtin_return_address(0)); return p; }
void *calloc(size_t a, size_t b) { void *p = __libc_calloc(a, b); add(p, a * b, __builtin_return_address(0)); return p; }
void *realloc(void *o, size_t n) { void *p; del(o); p = __libc_realloc(o, n); add(p, n, __builtin_return_address(0)); return p; }
void free(void *p) { del(p); __libc_free(p); }
