/* stubs.c — dc-ncaa2k2.
 * Undefined call targets from the generated tree plus the Linux
 * sh4_install_crash_handler no-op. Each stub prints once and returns. */
#include <stdio.h>
#include "stubs.h"

#define STUB_BODY(NAME) \
    void NAME(SH4CPU *cpu) { \
        static int warned = 0; \
        if (!warned) { \
            warned = 1; \
            fprintf(stderr, "[STUB] %s at pc=%08lx\n", #NAME, \
                    (unsigned long)(cpu ? cpu->pc : 0)); \
        } \
    }

STUB_BODY(func_0C2472FF)
STUB_BODY(func_8C00F572)
STUB_BODY(func_8C00F888)
STUB_BODY(func_8C00FF8A)
STUB_BODY(func_0C247303)
STUB_BODY(func_0C32E9C8)
STUB_BODY(func_0C44FD4E)
STUB_BODY(func_0C5372D4)
STUB_BODY(func_0C740E7F)
STUB_BODY(func_0C741639)
STUB_BODY(func_0C741A47)
STUB_BODY(func_0C741D90)
STUB_BODY(func_0C741E1C)
STUB_BODY(func_0C742021)
STUB_BODY(func_0C7B3F9A)
STUB_BODY(func_0C7B3FF2)

STUB_BODY(func_0C284CA8)
STUB_BODY(func_0C285A4E)
STUB_BODY(func_0C2870DC)

/* dcrecomp defines sh4_install_crash_handler only under #ifdef _WIN32
 * (src/recompiler/sh4_cpu.c) while sh4_init_ex calls it unconditionally
 * and sh4_cpu.h declares it for every platform. No-op so Linux links. */
void sh4_install_crash_handler(void) {}

/* glibc 2.43 gives sqrtf a GLIBC_2.43 symbol version, which would make the
 * binary refuse to start on Debian 12 / Ubuntu 22.04 (glibc 2.35).  The only
 * caller is the FPU scalar sqrt path in dcrecomp's sh4_cpu.c; provide a local
 * x86-64 SSE2 implementation so the release binary needs nothing newer than
 * glibc 2.34. */
float sqrtf(float x)
{
    double d = (double)x;
    double r;
    __asm__ ("sqrtsd %1, %0" : "=x"(r) : "x"(d));
    return (float)r;
}
