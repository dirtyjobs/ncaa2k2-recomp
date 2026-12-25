#!/usr/bin/env python3
"""0029: a `bra` whose delay slot sits at the function boundary must still jump.

The emitter only handled a delay slot inside the function (offset+2 < func_end).
When the slot is the first instruction of the next chunk, the boundary path
emitted just the `/* bra 0xTARGET */` comment and let control fall through into
the slot's chunk instead of taking the branch: the slot then ran, and execution
continued linearly into whatever code happened to follow it.

NCAA 2K2 0C1D5EEC (inside 0C1D5A40, the next-play spot applier) is
`bra 0C1D5F9C` with its delay slot at 0C1D5EEE, and the chunk that follows the
slot is the mode-1/2 arm that hardcodes PO+4=1.  With the branch dropped, every
computed next down (PO+4 = 2) was immediately overwritten with 1 again, so the
game never left 1st down.  Fix: run the delay slot inline, then tail-jump to
the target (goto for a local label, func_TARGET for an entry or mid entry,
fall-through fallback for targets that are not emittable).
"""
import os, sys

import os as _os
_H = _os.path.dirname(_os.path.abspath(__file__))
G = _os.path.join(_os.environ.get('DC_DIR') or _os.path.join(_os.path.dirname(_H), 'dcrecomp'), 'tools', 'static_recompile.py')
s = open(G).read()
if '0029 boundary bra' in s:
    print('0029: already applied')
    sys.exit(0)

old = (
    '            if has_delay and ("jsr" in code or "bsrf" in code):\n'
    '                lines.append(f"    {code}")\n'
    '                lines.append("    sh4_call_indirect(cpu);")\n'
    '            else:\n'
    '                lines.append(f"    {code}")\n'
    '            offset += 2'
)
new = (
    '            if has_delay and ("jsr" in code or "bsrf" in code):\n'
    '                lines.append(f"    {code}")\n'
    '                lines.append("    sh4_call_indirect(cpu);")\n'
    '            elif (has_delay and is_branch and isinstance(target, int)\n'
    '                  and "bra" in code and "bsr" not in code):\n'
    '                # 0029 boundary bra: the delay slot lives in the next chunk,\n'
    '                # but the branch itself must still be taken.\n'
    '                delay_pc = self.offset_to_addr(offset + 2)\n'
    '                delay_code, _, _, _ = self.recompile_instruction(\n'
    '                    self.read_u16(offset + 2), delay_pc)\n'
    '                if "sh4_read" in delay_code or "sh4_fmov_load" in delay_code:\n'
    '                    delay_code = f"cpu->pc = 0x{delay_pc:08X}u; " + delay_code\n'
    '                if is_local:\n'
    '                    lines.append(f"    {delay_code} /* delay slot (boundary) */")\n'
    '                    lines.append(f"    goto L_{target:08X};")\n'
    '                elif (target % 2 == 0 and\n'
    '                      (target in self.functions or\n'
    '                       target in getattr(self, \'mid_entry_addrs\', ()))):\n'
    '                    lines.append(f"    {delay_code} /* delay slot (boundary) */")\n'
    '                    lines.append(f"    func_{target:08X}(cpu); return; /* bra tail (boundary) */")\n'
    '                else:\n'
    '                    # 0029: target is not an emittable entry (odd address or\n'
    '                    # outside every function): keep the old fall-through.\n'
    '                    lines.append(f"    {code}")\n'
    '            else:\n'
    '                lines.append(f"    {code}")\n'
    '            offset += 2'
)
if s.count(old) != 1:
    print('0029: anchor count %d != 1' % s.count(old))
    sys.exit(1)
s = s.replace(old, new, 1)
open(G, 'w').write(s)
print('0029: boundary bra now takes the branch (delay slot inline + tail jump)')
