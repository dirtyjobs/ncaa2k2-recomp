#ifndef NCAA2K2_STUBS_H
#define NCAA2K2_STUBS_H

#include "recompiler/sh4_cpu.h"
#include <stdlib.h>   /* getenv/strtoul in the generated dispatch probes */

/* Tail-call targets the generated tree references without a prototype.
 * None of them is defined anywhere in the generated tree (they are
 * branch targets inside data / mid-instruction addresses the sweeping
 * function map picked up). Declared here and force-included via
 * -include stubs.h so the generated sources compile unedited. */
void sh4_ctx_switch_exit(SH4CPU *cpu);
void sh4_jump_exit(SH4CPU *cpu);       /* jmp @Rn tail jump */  /* coroutine restore rts */
void func_0C2472FF(SH4CPU *cpu);
void func_8C00F572(SH4CPU *cpu);
void func_8C00F888(SH4CPU *cpu);
void func_8C00FF8A(SH4CPU *cpu);
void func_0C247303(SH4CPU *cpu);
void func_0C32E9C8(SH4CPU *cpu);
void func_0C44FD4E(SH4CPU *cpu);
void func_0C5372D4(SH4CPU *cpu);
void func_0C740E7F(SH4CPU *cpu);
void func_0C741639(SH4CPU *cpu);
void func_0C741A47(SH4CPU *cpu);
void func_0C741D90(SH4CPU *cpu);
void func_0C741E1C(SH4CPU *cpu);
void func_0C742021(SH4CPU *cpu);
void func_0C7B3F9A(SH4CPU *cpu);
void func_0C7B3FF2(SH4CPU *cpu);

/* bt/s tail targets inside a literal pool decoded as code (0x0C284xxx):
 * the bytes there read as UNKNOWN 0x0C1B / 0x08C2 - halves of pointer
 * literals - so the branch is unreachable on the real path. */
void func_0C284CA8(SH4CPU *cpu);
void func_0C285A4E(SH4CPU *cpu);
void func_0C2870DC(SH4CPU *cpu);

/* rte leaves its generated function and longjmps (see main.c). */
void sh4_rte_exit(SH4CPU *cpu);

#endif /* NCAA2K2_STUBS_H */
