#!/usr/bin/env python3
"""Add the P0-alias dispatch fallbacks to a generated dispatch_table.c.

`static_recompile.py` normalises indirect-call targets to the P1 form
(phys|0x80000000); an image linked at the P0 alias 0x0C010000 has its table
entries in 0x0C form, so every lookup misses.  Run this right after a
recompile (recompiles regenerate the file).
"""
import sys

path = sys.argv[1] if len(sys.argv) > 1 else 'src/game/dispatch_table.c'
s = open(path).read()
anchor = '    void (*fn)(SH4CPU *cpu) = find_function(lookup);\n'
add = ('    /* P0-alias images (0x0C010000) have 0x0C-form table entries; the P1\n'
       '     * lookup above misses them. */\n'
       '    if (!fn) fn = find_function(cpu->pc);\n'
       '    if (!fn) fn = find_function(phys);\n')
if 'find_function(cpu->pc)' in s:
    print('patch_dispatch: already present')
elif anchor not in s:
    sys.exit('patch_dispatch: anchor not found in ' + path)
else:
    s = s.replace(anchor, anchor + add, 1)
    open(path, 'w').write(s)
    print('patch_dispatch: added P0-alias fallbacks')

# --- register context on unresolved calls (dc-ncaa2k2) ---------------------
# "unresolved call to 0x2017E602 (pr=0x0C02F2AA)" says a callback table walk
# called garbage but not *which* base it walked. r8/r9 are the loop's count
# and pointer in that shape, so print them.
OLD_PRINT = ('            printf("[DISPATCH] unresolved call to 0x%08X (pr=0x%08X)\\n",\n'
             '                   cpu->pc, cpu->pr);\n')
NEW_PRINT = ('            printf("[DISPATCH] unresolved call to 0x%08X (pr=0x%08X r1=%08X '
             'r8=%08X r9=%08X r15=%08X sr=%08X)\\n",\n'
             '                   cpu->pc, cpu->pr, cpu->r[1], cpu->r[8], cpu->r[9],\n'
             '                   cpu->r[15], cpu->sr);\n')
s2 = open(path).read()
if OLD_PRINT in s2:
    s2 = s2.replace(OLD_PRINT, NEW_PRINT, 1)
    open(path, "w").write(s2)
    print("patch_dispatch: unresolved calls now print r1/r8/r9/r15/sr")
else:
    print("patch_dispatch: unresolved print anchor not found (skipped)")

# --- native chain on the first wild indirect call (dc-ncaa2k2) -------------
# A wild call means the *caller's* register state is already wrong, so the
# guest register dump names the symptom. backtrace() names the recompiled
# functions that got there (resolve with addr2line -f -e build/ncaa2k2).
BT_INCLUDE = "#include <execinfo.h>\n"
BT_HOOK = """        /* dc-ncaa2k2: first wild indirect call gets a native call chain. */
        { static int wtrace = 0;
          if (!wtrace && (cpu->pc < 0x0C000000u || cpu->pc >= 0x0C7B4000u)) {
              void *fr[32]; int k; int i;
              wtrace = 1;
              k = backtrace(fr, 32);
              printf("[DISPATCH] first wild call -> native chain:");
              for (i = 0; i < k && i < 30; i++) printf(" %p", fr[i]);
              printf("\\n");
              fflush(stdout);
          } }
"""
s2 = open(path).read()
changed = False
if BT_INCLUDE not in s2:
    idx = s2.find("#include")
    if idx >= 0:
        s2 = s2[:idx] + BT_INCLUDE + s2[idx:]
        changed = True
if BT_HOOK not in s2:
    anchor = '            printf("[DISPATCH] unresolved call to 0x%08X (pr=0x%08X r1=%08X r8=%08X r9=%08X r15=%08X sr=%08X)\\n",\n' \
             '                   cpu->pc, cpu->pr, cpu->r[1], cpu->r[8], cpu->r[9],\n' \
             '                   cpu->r[15], cpu->sr);\n'
    if anchor in s2:
        s2 = s2.replace(anchor, anchor + BT_HOOK, 1)
        changed = True
    else:
        print("patch_dispatch: backtrace anchor not found")
if changed:
    open(path, "w").write(s2)
    print("patch_dispatch: native chain on first wild indirect call")


# --- bound jmp/braf tail chains (dc-ncaa2k2) ------------------------------
# `jmp @Rn` compiles to a nested call: a braf -> bra -> braf loop nests one
# native frame per iteration while the guest stack never moves, and the chain
# runs the host stack into its guard page. Past a depth limit, unwind to the
# run loop and re-dispatch at the target (what a jmp does on hardware).
OLD_JMP = 'void sh4_jump_indirect(SH4CPU *cpu) {\n    sh4_call_indirect(cpu);\n}'
NEW_JMP = ('void sh4_jump_indirect(SH4CPU *cpu) {\n'
           '    static int tail_chains = 0;   /* nested jmp/braf chain depth */\n'
           '    if (tail_chains > 400) { tail_chains = 0; sh4_jump_exit(cpu); }\n'
           '    tail_chains++;\n'
           '    sh4_call_indirect(cpu);\n'
           '    tail_chains--;\n'
           '}')
s4 = open(path).read()
if NEW_JMP in s4:
    print('patch_dispatch: trampoline already present')
elif OLD_JMP in s4:
    open(path, 'w').write(s4.replace(OLD_JMP, NEW_JMP, 1))
    print('patch_dispatch: jmp chains bounded at 400')
else:
    print('patch_dispatch: jmp anchor not found (skipped)')


# --- IMASK watch hook (dc-ncaa2k2) ----------------------------------------
# SR is a guest register, so no store trap can see IMASK being raised: the
# engine's mask helpers do stc sr/or 0xF0/ldc sr around a jsr, and only a
# sampling point sees it. sh4_call_indirect() runs on every jsr @Rn/braf, and
# the mask helpers jsr immediately after the ldc, so this catches the raise
# with the guest pc/pr of the call it was raised for. Implemented in main.c
# behind DCRECOMP_SRWATCH, so the hook is inert without the env var.
SR_PROTO = 'extern void sh4_sr_watch(SH4CPU *cpu);\n'
SR_CALL = '    sh4_sr_watch(cpu);\n'
s5 = open(path).read()
changed = False
if SR_PROTO not in s5:
    idx = s5.find('typedef struct {')
    if idx < 0:
        idx = s5.find('void sh4_call_indirect')
    if idx >= 0:
        s5 = s5[:idx] + SR_PROTO + s5[idx:]
        changed = True
OLD_CALL = 'void sh4_call_indirect(SH4CPU *cpu) {\n'
if SR_CALL not in s5 and OLD_CALL in s5:
    s5 = s5.replace(OLD_CALL, OLD_CALL + SR_CALL, 1)
    changed = True
if changed:
    open(path, 'w').write(s5)
    print('patch_dispatch: IMASK watch hook installed (DCRECOMP_SRWATCH)')
else:
    print('patch_dispatch: IMASK watch hook already present')

# --- raise the PROBE hit cap (dc-ncaa2k2) ----------------------------------
# The generator stops a DCRECOMP_PROBE after 20 hits, which is not enough to
# see whether a *second* call site to the same function is ever reached (e.g.
# the two longjmp users: the yield and the resume). Raise it for tracing runs;
# the probe is env-gated so a default run is unaffected.
s6 = open(path).read()
if 'probe_hits < 4000' in s6:
    print('patch_dispatch: probe cap already raised')
elif 'probe_hits < 20' in s6:
    open(path, 'w').write(s6.replace('probe_hits < 20', 'probe_hits < 4000'))
    print('patch_dispatch: PROBE hit cap 20 -> 4000')
else:
    print('patch_dispatch: PROBE cap anchor not found (skipped)')


# --- bound host stack growth from jsr spin loops (dc-ncaa2k2) ---------------
# A guest spin loop shaped `jsr f; tst r0,r0; bt back` becomes a nested C call
# per iteration (the bt-tail calls the function again), so while the guest
# polls a flag in RAM between VBlanks the host stack grows without bound (a
# host SIGSEGV with si_addr on the stack; seen at 0C23080E/0C230812). Watch
# the distance from the first dispatch frame; past 3 MB unwind to the run loop
# and re-dispatch at the call target, exactly like the jmp-chain guard. The
# return chain then follows cpu->pr through the seeded return-address entries.
GUARD = ('    { static uintptr_t stack_hi = 0; char probe;  /* host stack guard */\n'
         '      uintptr_t here = (uintptr_t)&probe;\n'
         '      if (here > stack_hi) stack_hi = here;  /* shallowest frame seen */\n'
         '      if (stack_hi - here > 3u * 1024u * 1024u)\n'
         '          sh4_jump_exit(cpu); }\n')
s7 = open(path).read()
if 'host stack guard' in s7:
    print('patch_dispatch: host stack guard already present')
else:
    anchor = '    sh4_sr_watch(cpu);\n'
    if anchor in s7:
        s7 = s7.replace(anchor, anchor + GUARD, 1)
        open(path, 'w').write(s7)
        print('patch_dispatch: host stack guard installed in sh4_call_indirect')
    else:
        print('patch_dispatch: host stack guard anchor not found (skipped)')
