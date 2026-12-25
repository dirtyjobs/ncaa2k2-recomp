#!/usr/bin/env python3
"""0021: `bsr` must write PR (pc+4) before its delay slot runs.

recompile_instruction already returns `cpu->pr = 0x<ret>u; /* bsr 0x<target> */`
for BSR, but the emitter dropped that string in both bsr arms: it only wrote
the delay slot and `func_<target>(cpu); /* bsr */`. The C call returns to the
fall-through on its own, so nothing noticed until code *reads* PR.

NCAA 2K2 0C21ACE0 (recursive matrix-stack vertex transform) does
`sts pr,r1 ; cmp/eq r1,r0` (r0 = 0x0C21AD1E, the address after its inner
`bsr 0C21AD00`) to tell its own recursive frame from the outer call and pick
the matching epilogue. With PR stale the frame took the wrong epilogue: it
popped 32 bytes too few, restored garbage, and left FPSCR.SZ=1 behind. The
next renderer call (0C03D2C0) then read the global vertex template at
0C6F928C with 8-byte fmov loads (SZ=1) -> r14/r11/r12 came out rotated
(0C7C6754 / 0 / 6), the copy loop ran 209M times, and the TA write clobbered
the IRQ vector at 0C21B4B4.
"""
import os
import sys

import os as _os
_H = _os.path.dirname(_os.path.abspath(__file__))
G = _os.path.join(_os.environ.get('DC_DIR') or _os.path.join(_os.path.dirname(_H), 'dcrecomp'), 'tools', 'static_recompile.py')
s = open(G).read()
if '0021 bsr sets PR' in s:
    print('0021: already applied')
    sys.exit(0)

# main (in-function) bsr arm
old1 = (
    '                    lines.append(f"    {delay_code} /* delay slot */")\n'
    '                    lines.append(f"    func_{target:08X}(cpu); /* bsr */")\n'
)
new1 = (
    '                    lines.append(f"    {code} /* 0021 bsr sets PR */")\n'
    '                    lines.append(f"    {delay_code} /* delay slot */")\n'
    '                    lines.append(f"    func_{target:08X}(cpu); /* bsr */")\n'
)
n = s.count(old1)
if n != 1:
    print('0021: anchor 1 count %d != 1' % n)
    sys.exit(1)
s = s.replace(old1, new1, 1)

# external bsr arm
old2 = (
    '                    elif "bsr" in code or "bra" not in code:\n'
    '                        # BSR external\n'
    '                        lines.append(f"    {delay_code} /* delay slot */")\n'
    '                        lines.append(f"    func_{target:08X}(cpu);")\n'
)
new2 = (
    '                    elif "bsr" in code or "bra" not in code:\n'
    '                        # BSR external\n'
    '                        lines.append(f"    {code} /* 0021 bsr sets PR */")\n'
    '                        lines.append(f"    {delay_code} /* delay slot */")\n'
    '                        lines.append(f"    func_{target:08X}(cpu);")\n'
)
if old2 not in s:
    print('0021: anchor 2 missing')
    sys.exit(1)
s = s.replace(old2, new2, 1)

open(G, 'w').write(s)
print('0021: bsr now sets PR in both emission arms')
