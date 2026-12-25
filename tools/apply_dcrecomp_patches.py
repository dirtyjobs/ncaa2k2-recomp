#!/usr/bin/env python3
"""Re-apply the project's dcrecomp source patches (idempotent).

The dcrecomp working tree has been reset between sessions, which silently
drops patches 0002 and 0003 and produces a kernel that boots to the halt loop
or corrupts the interrupt stack.  Run this before every recompile.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
root = os.environ.get('DC_DIR') or os.path.join(os.path.dirname(HERE), 'dcrecomp')
gen = os.path.join(root, 'tools/static_recompile.py')
s = open(gen).read()
changed = False

# --- patch 0002 (in-generator half): P0-alias dispatch fallback ---------------
if 'find_function(cpu->pc)' not in s:
    old = '''            f.write("    uint32_t lookup = phys | 0x80000000;\\n")
            f.write("    void (*fn)(SH4CPU *cpu) = find_function(lookup);\\n")
'''
    if old in s:
        add = old + '''            f.write("    /* P0-alias images (0x0C010000) have 0x0C-form table entries. */\\n")
            f.write("    if (!fn) fn = find_function(cpu->pc);\\n")
            f.write("    if (!fn) fn = find_function(phys);\\n")
'''
        s = s.replace(old, add, 1)
        changed = True
        print('0002: dispatch P0-alias fallback added to generator')
    else:
        print('0002: anchor missing (generator changed?)')

# --- patch 0003: LDC.L / STC.L control-register forms ------------------------
if 'LDC.L @Rm+, GBR' not in s:
    anchor = '''        if (opcode & 0xF0FF) == 0x402E:  # LDC Rm, VBR
            return f"cpu->vbr = cpu->r[{n}];", False, None, False
'''
    add = anchor + '''
        # ---- STC.L / LDC.L (control registers through memory) ----
        if (opcode & 0xF0FF) == 0x4003:  # STC.L SR, @-Rn
            return f"cpu->r[{n}] -= 4; sh4_write32(cpu, cpu->r[{n}], cpu->sr);", False, None, False
        if (opcode & 0xF0FF) == 0x4013:  # STC.L GBR, @-Rn
            return f"cpu->r[{n}] -= 4; sh4_write32(cpu, cpu->r[{n}], cpu->gbr);", False, None, False
        if (opcode & 0xF0FF) == 0x4023:  # STC.L VBR, @-Rn
            return f"cpu->r[{n}] -= 4; sh4_write32(cpu, cpu->r[{n}], cpu->vbr);", False, None, False
        if (opcode & 0xF0FF) == 0x4007:  # LDC.L @Rm+, SR
            return f"cpu->sr = sh4_read32(cpu, cpu->r[{n}]); cpu->r[{n}] += 4;", False, None, False
        if (opcode & 0xF0FF) == 0x4017:  # LDC.L @Rm+, GBR
            return f"cpu->gbr = sh4_read32(cpu, cpu->r[{n}]); cpu->r[{n}] += 4;", False, None, False
        if (opcode & 0xF0FF) == 0x4027:  # LDC.L @Rm+, VBR
            return f"cpu->vbr = sh4_read32(cpu, cpu->r[{n}]); cpu->r[{n}] += 4;", False, None, False

        # ---- 0007: the same four forms for SSR and SPC. A game's exception
        # stub saves SSR/SPC with stc.l and restores them with ldc.l before
        # rte; dropping them misaligns every following stack pop.
        if (opcode & 0xF0FF) == 0x4033:  # STC.L SSR, @-Rn
            return f"cpu->r[{n}] -= 4; sh4_write32(cpu, cpu->r[{n}], cpu->ssr);", False, None, False
        if (opcode & 0xF0FF) == 0x4043:  # STC.L SPC, @-Rn
            return f"cpu->r[{n}] -= 4; sh4_write32(cpu, cpu->r[{n}], cpu->spc);", False, None, False
        if (opcode & 0xF0FF) == 0x4037:  # LDC.L @Rm+, SSR
            return f"cpu->ssr = sh4_read32(cpu, cpu->r[{n}]); cpu->r[{n}] += 4;", False, None, False
        if (opcode & 0xF0FF) == 0x4047:  # LDC.L @Rm+, SPC
            return f"cpu->spc = sh4_read32(cpu, cpu->r[{n}]); cpu->r[{n}] += 4;", False, None, False
'''
    if anchor in s:
        s = s.replace(anchor, add, 1)
        changed = True
        print('0003: LDC.L/STC.L control-register forms added to generator')
    else:
        print('0003: anchor missing (generator changed?)')


# --- patch 0005: jsr/bsr whose delay slot is an entry point ------------------
# Those sites emitted only `cpu->pr = ...; cpu->pc = ...;` with no
# sh4_call_indirect / func_X(cpu), so the call did not happen at all - 1,105
# `jsr @Rn` sites in an 8 MB image, each of which left r0 holding the previous
# value. The VCCD disc driver's completion poll below only runs its callback
# because of a GetDrvStat call that was being dropped this way.
if 'L_SLOTEND_' not in s:
    old = """                    # Control comes back here - bsr, bt/s, bf/s. An inline copy
                    # plus the labelled one would run the slot twice, which is
                    # worse than the branch this would have fixed. Leave those
                    # alone until they are worth a jump around the label.
                    lines.append(f"    {code}")
                    offset += 2
                    continue
"""
    add = """                    # Control comes back here after the slot. Emitting only
                    # `code` dropped the call (or the branch) outright: a jsr
                    # whose delay slot is an entry point lost its
                    # sh4_call_indirect. Run the slot inline, do the branch,
                    # then jump over the labelled copy the walk emits for the
                    # other entry, so the slot runs once per path.
                    after_pc = self.offset_to_addr(offset + 4)
                    if after_pc < func_info['end']:
                        lines.append(f"    {code}")
                        if "jsr" in code or "bsrf" in code:
                            lines.append(f"    {delay_code} /* delay slot (entry point) */")
                            lines.append("    sh4_call_indirect(cpu);")
                        elif "bsr" in code and isinstance(target, int):
                            lines.append(f"    {delay_code} /* delay slot (entry point) */")
                            lines.append(f"    func_{target:08X}(cpu); /* bsr */")
                        elif "bt/s" in code and is_local:
                            lines.append(f"    {{ int t = cpu->sr & SR_T;")
                            lines.append(f"    {delay_code} /* delay slot (entry point) */")
                            lines.append(f"    if (t) goto L_{target:08X}; }}")
                        elif "bf/s" in code and is_local:
                            lines.append(f"    {{ int t = cpu->sr & SR_T;")
                            lines.append(f"    {delay_code} /* delay slot (entry point) */")
                            lines.append(f"    if (!t) goto L_{target:08X}; }}")
                        else:
                            lines.append(f"    {delay_code} /* delay slot (entry point) */")
                        lines.append(f"    goto L_SLOTEND_{after_pc:08X};")
                        slot_skip.add(after_pc)
                        offset += 2
                        continue
                    lines.append(f"    {code}")
                    offset += 2
                    continue
"""
    if old in s:
        s = s.replace(old, add, 1)
        changed = True
        print('0005: dropped jsr/bsr calls with entry-point delay slots fixed in generator')
    else:
        print('0005: anchor missing (generator changed?)')

# the skip-label set and its emission
if 'slot_skip = set()' not in s:
    anchor = """        # Track which labels we've actually emitted
        emitted_labels = set()
"""
    if anchor in s:
        s = s.replace(anchor, anchor + """        slot_skip = set()   # addresses that need a L_SLOTEND_ label
""", 1)
        changed = True
    else:
        print('0005: loop anchor missing')

if 'L_SLOTEND_{pc:08X}' not in s:
    anchor = """            if pc in local_labels:
                lines.append(f"L_{pc:08X}:;")
                emitted_labels.add(pc)
"""
    if anchor in s:
        s = s.replace(anchor, anchor + """            if pc in slot_skip:
                lines.append(f"L_SLOTEND_{pc:08X}:;")
                slot_skip.discard(pc)
""", 1)
        changed = True
    else:
        print('0005: label anchor missing')


# --- patch 0005b: skip labels the walk never emitted ------------------------
if 'slot already ran inline' not in s:
    old = """        # Post-process: replace any goto to non-existent labels with function calls
        import re
"""
    add = """        # Post-process: replace any goto to non-existent labels with function calls
        import re
        # A L_SLOTEND_ target the walk never reached (the slot's own branch ate
        # that address) would not compile. Drop the goto; the labelled copy of
        # the slot then runs it a second time, which beats a lost call.
        _labels = {l.strip() for l in lines}
        for _i, _l in enumerate(lines):
            _m = re.search(r'goto L_SLOTEND_([0-9A-F]{8});', _l)
            if _m and ('L_SLOTEND_%s:;' % _m.group(1)) not in _labels:
                lines[_i] = '    /* slot already ran inline; no skip label emitted */'
"""
    if old in s:
        s = s.replace(old, add, 1)
        changed = True
        print('0005b: unreachable slot-skip labels sanitised')
    else:
        print('0005b: anchor missing')

if changed:
    open(gen, 'w').write(s)
    print('wrote', gen)
else:
    print('no generator change needed')

# --- patch 0010: a delay slot that is an entry point of any kind ------------
# _takes_delay_slot() only consulted entry_hints (mova / external-branch / jump
# table targets). A delay slot that is a *mid-function entry* - an address the
# pointer scan found, e.g. one the program branches to from another function -
# still counted as "consumed inline", so the walker emitted the branch, then a
# L_<slot>: label, and the fall-through path lost its call. On NCAA 2K2 that
# silently deleted the engine's thread yield (0x0C0360C6 jsr 0x0C033DA0, whose
# delay slot 0x0C0360C8 is branched to from 0x0C036724), so no task ever saved a
# context and the dispatcher restarted every task from its prepared entry
# context. Gated to jsr/bsrf: widening it to bt/s desynchronises the walk inside
# literal pools and grows a crop of phantom tail-call targets.
if '0010 local/mid delay-slot entry' not in s:
    old = "                slot_is_entry = not self._takes_delay_slot(offset, has_delay)\n"
    new = ("                # 0010 local/mid delay-slot entry (jsr/bsrf only)\n"
           "                _slot_known = (delay_pc in local_labels or\n"
           "                               delay_pc in getattr(self, 'mid_entry_addrs', ()))\n"
           "                slot_is_entry = (not self._takes_delay_slot(offset, has_delay)\n"
           "                                 or (_slot_known and\n"
           "                                     (\"jsr\" in code or \"bsrf\" in code)))\n")
    if s.count(old) == 1:
        s = s.replace(old, new, 1)
        print('0010: local/mid-entry delay slots count as entry points (jsr/bsrf)')
    else:
        print('0010: anchor missing (%d matches)' % s.count(old))

# --- patch 0011: boundary delay-slot call ------------------------------------
# Same class, other mechanism: when the delay slot is the last word of its
# function it belongs to the *next* function start, so `offset + 2 < func_end`
# is false and the walk emitted only the branch - the call was dropped and the
# fall-through (which runs the slot) happened without it. 200 sites on NCAA 2K2.
if '0011 boundary delay-slot call' not in s:
    old = ("            lines.append(f\"    {code}\")\n"
           "            offset += 2\n")
    new = ("            # 0011 boundary delay-slot call: the slot lives in the next\n"
           "            # function, so the fall-through runs it - but the call must\n"
           "            # still happen first or the branch disappears.\n"
           "            if has_delay and (\"jsr\" in code or \"bsrf\" in code):\n"
           "                lines.append(f\"    {code}\")\n"
           "                lines.append(\"    sh4_call_indirect(cpu);\")\n"
           "            else:\n"
           "                lines.append(f\"    {code}\")\n"
           "            offset += 2\n")
    if s.count(old) == 1:
        s = s.replace(old, new, 1)
        print('0011: boundary delay-slot calls emitted')
    else:
        print('0011: anchor missing (%d matches)' % s.count(old))

# --- patch 0012: DCRECOMP_PROBE in the generated sh4_call_indirect -----------
# Prints the call target, pr, caller address and r0/r4-r7/r15/sr. PROJECT probe,
# env-gated: the default run is unaffected. tools/patch_dispatch.py raises the
# hit cap from 20 to 4000 afterwards.
if 'static uint32_t probe = 0; static int probe_init = 0; static int probe_hits = 0' not in s:
    old = '            f.write("    if (sh4_bios_syscall(cpu)) return;\\n")\n'
    new = ('            f.write("    { static uint32_t probe = 0; static int probe_init = 0; static int probe_hits = 0;\\n")\n'
           '            f.write("      if (!probe_init) { const char *pe = getenv(\\"DCRECOMP_PROBE\\"); probe_init = 1;\\n")\n'
           '            f.write("                         if (pe) probe = (uint32_t)strtoul(pe, NULL, 0); }\\n")\n'
           '            f.write("      if (probe && ((cpu->pc & 0x1FFFFFFF) == (probe & 0x1FFFFFFF)) && probe_hits < 20) {\\n")\n'
           '            f.write("          probe_hits++;\\n")\n'
           '            f.write("          printf(\\"[PROBE] call 0x%08X pr=0x%08X from_native=%p r0=%08X r4=%08X r5=%08X r6=%08X r7=%08X r15=%08X sr=%08X\\\\n\\",\\n")\n'
           '            f.write("                 cpu->pc, cpu->pr, __builtin_return_address(0), cpu->r[0],\\n")\n'
           '            f.write("                 cpu->r[4], cpu->r[5], cpu->r[6], cpu->r[7], cpu->r[15], cpu->sr);\\n")\n'
           '            f.write("      } }\\n")\n' + old)
    if s.count(old) == 1:
        s = s.replace(old, new, 1)
        print('0012: DCRECOMP_PROBE restored in the generated dispatch')
    else:
        print('0012: anchor missing (%d matches)' % s.count(old))


# --- patch 0013: exact cpu->pc before every memory READ ----------------------
# Interrupts are only delivered from sh4_read* (sh4_poll_irq). cpu->pc is
# otherwise written only on indirect branches, so the spc the harness saves at
# delivery is a stale function address; an rte-switch then re-enters there with
# the interrupted r15 and leaves a callee frame on the stack (the enclosing
# epilogue pops a saved SR as pr). Emit the instruction address before the
# read so spc is the exact interrupted instruction.
if '0013 exact pc before reads' not in s:
    a1 = '            code, is_branch, target, has_delay = self.recompile_instruction(opcode, pc)\n'
    n1 = a1 + '            # 0013 exact pc before reads\n            if "sh4_read" in code:\n                code = f"cpu->pc = 0x{pc:08X}u; " + code\n'
    # Anchor on the rts-across-boundary site: the plain two-line form now
    # appears three times (rts, jmp/braf and 0029 boundary bra delay slots).
    a2 = ('            if (target == "rts" and has_delay\n'
          '                    and offset + 2 >= func_end and offset + 2 < self.size):\n'
          '                delay_pc = self.offset_to_addr(offset + 2)\n'
          '                delay_code, _, _, _ = self.recompile_instruction(\n'
          '                    self.read_u16(offset + 2), delay_pc)\n')
    n2 = a2 + '                # 0013 exact pc before reads\n                if "sh4_read" in delay_code:\n                    delay_code = f"cpu->pc = 0x{delay_pc:08X}u; " + delay_code\n'
    a3 = '                delay_code, _, _, _ = self.recompile_instruction(delay_opcode, delay_pc)\n'
    n3 = a3 + '                # 0013b delay indirect: a jsr/braf/bsrf/jmp delay\n                # slot must not overwrite the target the branch just set\n                if ("sh4_read" in delay_code and not any(k in code for k in ("jsr", "braf", "bsrf", "jmp"))):\n                    delay_code = f"cpu->pc = 0x{delay_pc:08X}u; " + delay_code\n'
    if s.count(a1) == 1 and s.count(a2) == 1 and s.count(a3) == 1:
        s = s.replace(a1, n1, 1).replace(a2, n2, 1).replace(a3, n3, 1)
        print("0013: exact pc emitted before every memory read")
    else:
        print("0013: anchor missing (%d/%d/%d)" % (s.count(a1), s.count(a2), s.count(a3)))


# --- patch 0013b: don't clobber an indirect branch target in its delay slot ---
# jsr/braf/bsrf/jmp set cpu->pc to the target, then run the delay slot, then
# sh4_call_indirect looks cpu->pc up. 0013's pc assignment inside that slot
# replaced the target (jsr 0C23E220 with delay-slot mov.l @r14,r4 became an
# unresolved call to 0x0C23D236).
if '0013b delay indirect' not in s:
    old = ('                delay_code, _, _, _ = self.recompile_instruction(delay_opcode, delay_pc)\n'
           '                # 0013 exact pc before reads\n'
           '                if "sh4_read" in delay_code:\n'
           '                    delay_code = f"cpu->pc = 0x{delay_pc:08X}u; " + delay_code\n')
    new = ('                delay_code, _, _, _ = self.recompile_instruction(delay_opcode, delay_pc)\n'
           '                # 0013b delay indirect: a jsr/braf/bsrf/jmp delay\n'
           '                # slot must not overwrite the target the branch just set\n'
           '                if ("sh4_read" in delay_code and not any(k in code for k in ("jsr", "braf", "bsrf", "jmp"))):\n'
           '                    delay_code = f"cpu->pc = 0x{delay_pc:08X}u; " + delay_code\n')
    if s.count(old) == 1:
        s = s.replace(old, new, 1)
        print('0013b: indirect-branch delay slots keep their target pc')
    else:
        print('0013b: anchor missing (%d)' % s.count(old))

# --- patch 0009: MOV.L @Rm+,Rn must not post-increment when m == n -----------
if 'MOV.L @Rm+,Rn self-load' not in s:
    old = ('        if (opcode & 0xF00F) == 0x6006:\n'
           '            if n == m:\n'
           '                return f"cpu->r[{n}] = sh4_read32(cpu, cpu->r[{m}]); cpu->r[{n}] += 4;", False, None, False\n')
    new = ('        if (opcode & 0xF00F) == 0x6006:\n'
           '            if n == m:  # MOV.L @Rm+,Rn self-load: no post-increment\n'
           '                return f"cpu->r[{n}] = sh4_read32(cpu, cpu->r[{m}]);", False, None, False\n')
    if old in s:
        s = s.replace(old, new, 1)
        print('0009: MOV.L @Rm+,Rn self-load no longer increments')
    else:
        print('0009: anchor missing (generator changed?)')


# --- patch 0017: exact cpu->pc before FPU memory reads too -------------------
# 0013 only prefixed code containing "sh4_read". FMOV loads call
# sh4_fmov_load / sh4_fmov_load_inc, which read via sh4_read_float ->
# sh4_read32 and poll interrupts inside the helper, but the helper never sets
# cpu->pc. An interrupt caught there saved the *previous* instruction's pc
# with r15 already advanced; resuming at that label re-ran the previous stack
# pop and loaded the next slot (an FR NaN from crt0, 0x7F800001) as pr, then
# the epilogue's rts jumped to 0x7F800001. Emit the FMOV instruction pc too.
if '0017 fmov read pc' not in s:
    a = ('            # 0013 exact pc before reads\n'
         '            if "sh4_read" in code:\n'
         '                code = f"cpu->pc = 0x{pc:08X}u; " + code\n')
    b = ('            # 0013 exact pc before reads\n'
         '            # 0017 fmov read pc: sh4_fmov_load* poll IRQs inside the helper\n'
         '            if ("sh4_read" in code or "sh4_fmov_load" in code):\n'
         '                code = f"cpu->pc = 0x{pc:08X}u; " + code\n')
    a2 = ('                # 0013 exact pc before reads\n'
          '                if "sh4_read" in delay_code:\n'
          '                    delay_code = f"cpu->pc = 0x{delay_pc:08X}u; " + delay_code\n')
    b2 = ('                # 0013 exact pc before reads\n'
          '                # 0017 fmov read pc\n'
          '                if ("sh4_read" in delay_code or "sh4_fmov_load" in delay_code):\n'
          '                    delay_code = f"cpu->pc = 0x{delay_pc:08X}u; " + delay_code\n')
    a3 = '                if ("sh4_read" in delay_code and not any(k in code for k in ("jsr", "braf", "bsrf", "jmp"))):\n'
    b3 = '                if (("sh4_read" in delay_code or "sh4_fmov_load" in delay_code) and not any(k in code for k in ("jsr", "braf", "bsrf", "jmp"))):\n'
    if s.count(a) == 1 and s.count(a2) == 1 and s.count(a3) == 1:
        s = s.replace(a, b, 1).replace(a2, b2, 1).replace(a3, b3, 1)
        print("0017: exact pc emitted before FMOV memory reads too")
    else:
        print("0017: anchor missing (%d/%d/%d)" % (s.count(a), s.count(a2), s.count(a3)))

# --- persist: the blocks above run after the main write ----------------------
open(gen, "w").write(s)
print("wrote", gen)
