#!/usr/bin/env python3
"""0020: a branch landing on another branch's delay slot.

SH-4 lets a conditional branch (bt/bf) target the delay-slot instruction of a
following bra / bt-s / bf-s. Control then runs the slot instruction and
continues at the instruction after the slot -- the branch that owns the slot
is skipped.

The generator emitted the slot label on the owning branch's own copy
(slot code + goto target), so a branch to the slot silently took the owning
branch.  Seen in NCAA 2K2 0C03CDE0: `bf 0C03D194` targets the `add r9,r3`
delay slot of `bra 0C03CE50`; the game's vertex-stream walker then jumped
back to the loop head instead of the precompiled-packet path at 0C03D198.
"""
import os
import sys

import os as _os
_H = _os.path.dirname(_os.path.abspath(__file__))
G = _os.path.join(_os.environ.get('DC_DIR') or _os.path.join(_os.path.dirname(_H), 'dcrecomp'), 'tools', 'static_recompile.py')
s = open(G).read()
if 'slot_is_target' in s:
    print('0020: already applied')
    sys.exit(0)

old1 = (
    '                # Emit label at delay-slot position if needed\n'
    '                if delay_pc in local_labels and not slot_is_entry:\n'
    '                    lines.append(f"L_{delay_pc:08X}:;")\n'
    '                    emitted_labels.add(delay_pc)\n'
)
new1 = (
    '                # 0020: a branch landing on this slot runs the slot\n'
    '                # instruction and continues past the branch that owns\n'
    '                # it. Keep the owning branch\'s copy unlabelled and\n'
    '                # emit a labelled copy (slot + skip) below.\n'
    '                slot_is_target = (delay_pc in branch_targets\n'
    '                                  and not slot_is_entry)\n'
    '\n'
    '                # Emit label at delay-slot position if needed\n'
    '                if delay_pc in local_labels and not slot_is_entry and not slot_is_target:\n'
    '                    lines.append(f"L_{delay_pc:08X}:;")\n'
    '                    emitted_labels.add(delay_pc)\n'
)
if old1 not in s:
    print('0020: anchor 1 missing')
    sys.exit(1)
s = s.replace(old1, new1, 1)

old2 = (
    '                offset += 2 if slot_is_entry else 4\n'
    '                continue\n'
    '\n'
    '            # 0011 boundary delay-slot call: the slot lives in the next\n'
)
new2 = (
    '                # 0020: labelled copy of the slot for branches that\n'
    '                # jump straight to it. It must not take the owning\n'
    '                # branch: run the slot then continue after the slot.\n'
    '                if slot_is_target:\n'
    '                    _after_pc = self.offset_to_addr(offset + 4)\n'
    '                    lines.append(f"L_{delay_pc:08X}:;")\n'
    '                    emitted_labels.add(delay_pc)\n'
    '                    lines.append(f"    {delay_code} /* delay slot entry */")\n'
    '                    if _after_pc < func_info[\'end\']:\n'
    '                        lines.append(f"    goto L_SLOTEND_{_after_pc:08X};")\n'
    '                        slot_skip.add(_after_pc)\n'
    '\n'
    '                offset += 2 if slot_is_entry else 4\n'
    '                continue\n'
    '\n'
    '            # 0011 boundary delay-slot call: the slot lives in the next\n'
)
if old2 not in s:
    print('0020: anchor 2 missing')
    sys.exit(1)
s = s.replace(old2, new2, 1)

open(G, 'w').write(s)
print('0020: branch-into-delay-slot patch applied')
