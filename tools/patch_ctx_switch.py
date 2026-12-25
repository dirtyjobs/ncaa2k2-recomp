#!/usr/bin/env python3
"""Turn the engine's coroutine restore (0x0C03C7A0) into a real longjmp.

The engine keeps one full CPU context per thread in a structure:

    0   r15 (stack pointer)      4   r14          8   pr
   12   r13   16 r12   20 r11   24 r10   28 r9   32 r8
   36   r7    40 r6    44 r5    48 r4
   52   r3    56 r2    60 r1    64 r0    68 mach  72 macl  76 gbr
  +80   fr0..fr15, fpul, fpscr

`0x0C03C818` saves the current context and returns 0 (setjmp).
`0x0C03C7A0` loads a context (`mov.l @r0,r15`, `lds r0,pr`, ...) and ends in
`rts` - it never returns to its caller, it resumes the saved (pr, sp) pair
with r0 = 1. In generated C the `rts` is a plain `return`, so the native call
chain keeps unwinding with the restored r15: every caller pops its callee-saved
registers off the *other* thread's stack, which is why the frame walker came
back with r8-r14 = 0x34343434 (the 0x34 stack paint in the 0x0C02BFC8 pool)
and then called 0x34343434.

This applier rewrites that one `rts` into `sh4_ctx_switch_exit(cpu)`, which
longjmps to the run loop in main.c; the loop re-enters at the restored pr with
r15/pr/flags already loaded. Same shape as patch_rte.py, and it must run on
every recompile for the same reason. The save/restore pair appears exactly
once in MAIN.BIN (verified by scanning for the byte pattern).

Usage: python3 tools/patch_ctx_switch.py [--check]
"""
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUNC = 'void func_0C03C7A0(SH4CPU *cpu) {'
IMPL = 'static void impl_0C03C7A0(SH4CPU *cpu, uint32_t entry) {'
LABEL = 'L_0C03C80C:;'
OLD = '    return; /* rts */\n'
NEW = '    sh4_ctx_switch_exit(cpu); /* rts: coroutine restore = longjmp */\n    return; /* rts */\n'
MARK = 'sh4_ctx_switch_exit(cpu)'


def main():
    check = '--check' in sys.argv
    hits = 0
    for path in sorted(glob.glob(os.path.join(ROOT, 'src/game/*.c'))):
        text = open(path).read()
        start = text.find(IMPL)
        if start < 0:
            start = text.find(FUNC)
        if start < 0:
            continue
        label = text.find(LABEL, start)
        if label < 0:
            print(f'{path}: func_0C03C7A0 found but no L_0C03C80C label')
            continue
        ret = text.find(OLD, label)
        if ret < 0:
            if MARK in text[label:label + 400]:
                print(f'{path}: already patched')
                hits += 1
            else:
                print(f'{path}: no rts after L_0C03C80C')
            continue
        if check:
            print(f'{path}: would patch rts at offset {ret}')
            hits += 1
            continue
        text = text[:ret] + NEW + text[ret + len(OLD):]
        open(path, 'w').write(text)
        print(f'{path}: rts -> sh4_ctx_switch_exit')
        hits += 1

    if hits != 1:
        print(f'ERROR: expected exactly 1 restore routine, patched {hits}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
