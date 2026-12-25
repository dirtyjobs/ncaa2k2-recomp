#!/usr/bin/env python3
"""Re-apply the project's FPU double-precision + resume-entry patches (idempotent).

The dcrecomp working tree is reset between sessions. These four edits live
only in this game repo:

  0016  FPSCR.PR double-precision FPU (sh4_cpu.h / sh4_cpu.c helpers, and the
        generator emits sh4_f* calls instead of inline single-precision ops).
        The engine's 64-bit divide helper (0C237CC0) switches to double mode
        and loads 2^31 as FR4:FR5; without PR support it returned 1 for every
        quotient and the timer wait spun forever.
  0014  analysis/mid_entries.txt (every read-instruction resume pc) is fed
        into the generator's mid-function-entry candidates, so an rte-switch
        can resume at any interrupted instruction without a harvest round.
  0015  delay-slot instructions become emittable mid entries (an interrupt
        caught in an rts delay slot resumes there, e.g. 0C237CA0).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
root = os.environ.get('DC_DIR') or os.path.join(os.path.dirname(HERE), 'dcrecomp')
hdr = os.path.join(root, 'include/recompiler/sh4_cpu.h')
cpu = os.path.join(root, 'src/recompiler/sh4_cpu.c')
gen = os.path.join(root, 'tools/static_recompile.py')

DECLS = """void sh4_fmov_load_inc(SH4CPU *cpu, int n, int m);
void sh4_fmov_store_dec(SH4CPU *cpu, int m, int n);

/* Double-precision mode (FPSCR.PR=1): DRn = FRn (upper 32 bits) : FRn+1
 * (lower 32 bits). The SH-4 manual pairs the registers this way regardless of
 * endianness; the single-precision float array keeps the raw 32-bit words, so
 * these helpers bit-cast them. Every arithmetic/convert instruction goes
 * through these so PR is honoured at run time. */
void sh4_fadd(SH4CPU *cpu, int n, int m);
void sh4_fsub(SH4CPU *cpu, int n, int m);
void sh4_fmul(SH4CPU *cpu, int n, int m);
void sh4_fdiv(SH4CPU *cpu, int n, int m);
void sh4_fneg(SH4CPU *cpu, int n);
void sh4_fabs(SH4CPU *cpu, int n);
void sh4_fsqrt(SH4CPU *cpu, int n);
void sh4_fcmp_eq(SH4CPU *cpu, int n, int m);
void sh4_fcmp_gt(SH4CPU *cpu, int n, int m);
void sh4_float_fpul(SH4CPU *cpu, int n);
void sh4_ftrc_fpul(SH4CPU *cpu, int n);
void sh4_fldi0(SH4CPU *cpu, int n);
void sh4_fldi1(SH4CPU *cpu, int n);
"""

IMPL = """
/* 0016: double-precision (FPSCR.PR=1) arithmetic and conversion. */
static void sh4_dr_get_bytes(SH4CPU *cpu, int n, uint32_t *hi, uint32_t *lo) {
    n &= 0xE;
    memcpy(hi, &cpu->fr[n], 4);
    memcpy(lo, &cpu->fr[n + 1], 4);
}
static void sh4_dr_set_bytes(SH4CPU *cpu, int n, uint32_t hi, uint32_t lo) {
    n &= 0xE;
    memcpy(&cpu->fr[n], &hi, 4);
    memcpy(&cpu->fr[n + 1], &lo, 4);
}
static double sh4_dr_get(SH4CPU *cpu, int n) {
    uint32_t hi, lo;
    sh4_dr_get_bytes(cpu, n, &hi, &lo);
    uint64_t u = ((uint64_t)hi << 32) | lo;
    double d;
    memcpy(&d, &u, 8);
    return d;
}
static void sh4_dr_set(SH4CPU *cpu, int n, double d) {
    uint64_t u;
    memcpy(&u, &d, 8);
    sh4_dr_set_bytes(cpu, n, (uint32_t)(u >> 32), (uint32_t)u);
}
void sh4_fadd(SH4CPU *cpu, int n, int m) {
    if (sh4_get_pr(cpu)) sh4_dr_set(cpu, n, sh4_dr_get(cpu, n) + sh4_dr_get(cpu, m));
    else cpu->fr[n] += cpu->fr[m];
}
void sh4_fsub(SH4CPU *cpu, int n, int m) {
    if (sh4_get_pr(cpu)) sh4_dr_set(cpu, n, sh4_dr_get(cpu, n) - sh4_dr_get(cpu, m));
    else cpu->fr[n] -= cpu->fr[m];
}
void sh4_fmul(SH4CPU *cpu, int n, int m) {
    if (sh4_get_pr(cpu)) sh4_dr_set(cpu, n, sh4_dr_get(cpu, n) * sh4_dr_get(cpu, m));
    else cpu->fr[n] *= cpu->fr[m];
}
void sh4_fdiv(SH4CPU *cpu, int n, int m) {
    if (sh4_get_pr(cpu)) sh4_dr_set(cpu, n, sh4_dr_get(cpu, n) / sh4_dr_get(cpu, m));
    else cpu->fr[n] /= cpu->fr[m];
}
void sh4_fneg(SH4CPU *cpu, int n) {
    if (sh4_get_pr(cpu)) sh4_dr_set(cpu, n, -sh4_dr_get(cpu, n));
    else cpu->fr[n] = -cpu->fr[n];
}
void sh4_fabs(SH4CPU *cpu, int n) {
    if (sh4_get_pr(cpu)) sh4_dr_set(cpu, n, fabs(sh4_dr_get(cpu, n)));
    else cpu->fr[n] = fabsf(cpu->fr[n]);
}
void sh4_fsqrt(SH4CPU *cpu, int n) {
    if (sh4_get_pr(cpu)) sh4_dr_set(cpu, n, sqrt(sh4_dr_get(cpu, n)));
    else cpu->fr[n] = sqrtf(cpu->fr[n]);
}
void sh4_fcmp_eq(SH4CPU *cpu, int n, int m) {
    if (sh4_get_pr(cpu)) sh4_set_t(cpu, sh4_dr_get(cpu, n) == sh4_dr_get(cpu, m));
    else sh4_set_t(cpu, cpu->fr[n] == cpu->fr[m]);
}
void sh4_fcmp_gt(SH4CPU *cpu, int n, int m) {
    if (sh4_get_pr(cpu)) sh4_set_t(cpu, sh4_dr_get(cpu, n) > sh4_dr_get(cpu, m));
    else sh4_set_t(cpu, cpu->fr[n] > cpu->fr[m]);
}
void sh4_float_fpul(SH4CPU *cpu, int n) {
    if (sh4_get_pr(cpu)) sh4_dr_set(cpu, n, (double)(int32_t)cpu->fpul);
    else cpu->fr[n] = (float)(int32_t)cpu->fpul;
}
void sh4_ftrc_fpul(SH4CPU *cpu, int n) {
    if (sh4_get_pr(cpu)) cpu->fpul = (uint32_t)(int32_t)sh4_dr_get(cpu, n);
    else cpu->fpul = (uint32_t)(int32_t)cpu->fr[n];
}
void sh4_fldi0(SH4CPU *cpu, int n) {
    if (sh4_get_pr(cpu)) sh4_dr_set(cpu, n, 0.0);
    else cpu->fr[n] = 0.0f;
}
void sh4_fldi1(SH4CPU *cpu, int n) {
    if (sh4_get_pr(cpu)) sh4_dr_set(cpu, n, 1.0);
    else cpu->fr[n] = 1.0f;
}
"""

FP_REPLS = [
    ("        if (opcode & 0xF00F) == 0xF000:  # FADD\n            return f\"cpu->fr[{n}] += cpu->fr[{m}];\", False, None, False\n",
     "        if (opcode & 0xF00F) == 0xF000:  # FADD\n            return f\"sh4_fadd(cpu, {n}, {m});\", False, None, False\n"),
    ("        if (opcode & 0xF00F) == 0xF001:  # FSUB\n            return f\"cpu->fr[{n}] -= cpu->fr[{m}];\", False, None, False\n",
     "        if (opcode & 0xF00F) == 0xF001:  # FSUB\n            return f\"sh4_fsub(cpu, {n}, {m});\", False, None, False\n"),
    ("        if (opcode & 0xF00F) == 0xF002:  # FMUL\n            return f\"cpu->fr[{n}] *= cpu->fr[{m}];\", False, None, False\n",
     "        if (opcode & 0xF00F) == 0xF002:  # FMUL\n            return f\"sh4_fmul(cpu, {n}, {m});\", False, None, False\n"),
    ("        if (opcode & 0xF00F) == 0xF003:  # FDIV\n            return f\"cpu->fr[{n}] /= cpu->fr[{m}];\", False, None, False\n",
     "        if (opcode & 0xF00F) == 0xF003:  # FDIV\n            return f\"sh4_fdiv(cpu, {n}, {m});\", False, None, False\n"),
    ("        if (opcode & 0xF00F) == 0xF004:  # FCMP/EQ\n            return f\"sh4_set_t(cpu, cpu->fr[{n}] == cpu->fr[{m}]);\", False, None, False\n",
     "        if (opcode & 0xF00F) == 0xF004:  # FCMP/EQ\n            return f\"sh4_fcmp_eq(cpu, {n}, {m});\", False, None, False\n"),
    ("        if (opcode & 0xF00F) == 0xF005:  # FCMP/GT\n            return f\"sh4_set_t(cpu, cpu->fr[{n}] > cpu->fr[{m}]);\", False, None, False\n",
     "        if (opcode & 0xF00F) == 0xF005:  # FCMP/GT\n            return f\"sh4_fcmp_gt(cpu, {n}, {m});\", False, None, False\n"),
    ("        if (opcode & 0xF0FF) == 0xF02D:  # FLOAT FPUL, FRn\n            return (f\"{{ union {{ uint32_t u; float f; }} conv; conv.u = cpu->fpul;\\n\"\n                    f\"    cpu->fr[{n}] = (float)(int32_t)cpu->fpul; }}\"), False, None, False\n",
     "        if (opcode & 0xF0FF) == 0xF02D:  # FLOAT FPUL, FRn\n            return f\"sh4_float_fpul(cpu, {n});\", False, None, False\n"),
    ("        if (opcode & 0xF0FF) == 0xF03D:  # FTRC FRm, FPUL\n            return f\"cpu->fpul = (uint32_t)(int32_t)cpu->fr[{n}]; /* ftrc */\", False, None, False\n",
     "        if (opcode & 0xF0FF) == 0xF03D:  # FTRC FRm, FPUL\n            return f\"sh4_ftrc_fpul(cpu, {n});\", False, None, False\n"),
    ("        if (opcode & 0xF0FF) == 0xF04D:  # FNEG\n            return f\"cpu->fr[{n}] = -cpu->fr[{n}];\", False, None, False\n",
     "        if (opcode & 0xF0FF) == 0xF04D:  # FNEG\n            return f\"sh4_fneg(cpu, {n});\", False, None, False\n"),
    ("        if (opcode & 0xF0FF) == 0xF05D:  # FABS\n            return f\"cpu->fr[{n}] = fabsf(cpu->fr[{n}]);\", False, None, False\n",
     "        if (opcode & 0xF0FF) == 0xF05D:  # FABS\n            return f\"sh4_fabs(cpu, {n});\", False, None, False\n"),
    ("        if (opcode & 0xF0FF) == 0xF06D:  # FSQRT\n            return f\"cpu->fr[{n}] = sqrtf(cpu->fr[{n}]);\", False, None, False\n",
     "        if (opcode & 0xF0FF) == 0xF06D:  # FSQRT\n            return f\"sh4_fsqrt(cpu, {n});\", False, None, False\n"),
    ("        if (opcode & 0xF0FF) == 0xF08D:  # FLDI0 FRn\n            return f\"cpu->fr[{n}] = 0.0f;\", False, None, False\n",
     "        if (opcode & 0xF0FF) == 0xF08D:  # FLDI0 FRn\n            return f\"sh4_fldi0(cpu, {n});\", False, None, False\n"),
    ("        if (opcode & 0xF0FF) == 0xF09D:  # FLDI1 FRn\n            return f\"cpu->fr[{n}] = 1.0f;\", False, None, False\n",
     "        if (opcode & 0xF0FF) == 0xF09D:  # FLDI1 FRn\n            return f\"sh4_fldi1(cpu, {n});\", False, None, False\n"),
]


def main():
    # ---- 0016 runtime helpers ------------------------------------------------
    t = open(hdr).read()
    if 'sh4_fadd' not in t:
        a = ("void sh4_fmov_load_inc(SH4CPU *cpu, int n, int m);\n"
             "void sh4_fmov_store_dec(SH4CPU *cpu, int m, int n);\n")
        if a not in t:
            print('0016: sh4_cpu.h anchor missing'); return 1
        open(hdr, 'w').write(t.replace(a, DECLS, 1))
        print('0016: FPU double-precision declarations added')
    t = open(cpu).read()
    if 'sh4_fadd' not in t:
        a = ("void sh4_fmov_store_dec(SH4CPU *cpu, int m, int n) {\n"
             "    cpu->r[n] -= (cpu->fpscr & FPSCR_SZ) ? 8 : 4;\n"
             "    sh4_fmov_store(cpu, m, cpu->r[n]);\n}\n")
        if a not in t:
            print('0016: sh4_cpu.c anchor missing'); return 1
        if '#include <math.h>' not in t:
            t = t.replace('#include <string.h>\n', '#include <string.h>\n#include <math.h>\n', 1)
        open(cpu, 'w').write(t.replace(a, a + IMPL, 1))
        print('0016: FPU double-precision helpers added')

    # ---- 0016 generator FP emitters -----------------------------------------
    s = open(gen).read()
    if 'sh4_fadd(cpu,' not in s:
        done = 0
        for a, b in FP_REPLS:
            if s.count(a) == 1:
                s = s.replace(a, b, 1); done += 1
        print('0016: %d FP op emitters now call PR-aware helpers' % done)

    # ---- 0014 mid_entries.txt ----------------------------------------------
    if "'mid_entries.txt')" not in s:
        anchor = '        candidates |= self.entry_hints\n'
        if s.count(anchor) == 1:
            add = anchor + '''        # 0014: resume points - every instruction that reads guest memory can
        # receive an interrupt (sh4_read* polls), and an rte-switch then has to
        # re-enter at that exact instruction address. analysis/mid_entries.txt
        # lists them so a resume never needs a harvest round or a split.
        import os as _os
        _mf = _os.path.join(_os.getcwd(), 'analysis', 'mid_entries.txt')
        if _os.path.exists(_mf):
            for _line in open(_mf):
                _line = _line.split('#')[0].strip()
                if _line:
                    candidates.add(int(_line, 0))
'''
            s = s.replace(anchor, add, 1)
            print('0014: mid_entries.txt resume points included')
        else:
            print('0014: anchor missing')

    # ---- 0015 delay-slot mid entries ---------------------------------------
    if "0015: the delay-slot instruction" not in s and "0015 emittable delay slots" not in s:
        old = """        while offset < end - 1:
            out.add(self.offset_to_addr(offset))
            opcode = self.read_u16(offset)
            _, _, _, has_delay = self.recompile_instruction(opcode,
                                                           self.offset_to_addr(offset))
            offset += 4 if self._takes_delay_slot(offset, has_delay) else 2
        return out
"""
        new = """        while offset < end - 1:
            out.add(self.offset_to_addr(offset))
            opcode = self.read_u16(offset)
            _, _, _, has_delay = self.recompile_instruction(opcode,
                                                           self.offset_to_addr(offset))
            if self._takes_delay_slot(offset, has_delay):
                # 0015: the delay-slot instruction is emitted inline by
                # recompile_function, so a mid-entry label can sit on it (an
                # interrupt caught there resumes at that exact pc; e.g. an rts
                # delay-slot load). Make it emittable.
                if offset + 2 < end:
                    out.add(self.offset_to_addr(offset + 2))
                offset += 4
            else:
                offset += 2
        return out
"""
        if s.count(old) == 1:
            s = s.replace(old, new, 1)
            print('0015: delay-slot addresses emittable as mid entries')
        else:
            print('0015: anchor missing (%d)' % s.count(old))

    open(gen, 'w').write(s)
    print('wrote', gen)
    return 0


if __name__ == '__main__':
    sys.exit(main())
