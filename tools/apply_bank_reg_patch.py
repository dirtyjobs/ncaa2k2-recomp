#!/usr/bin/env python3
"""0022: SH-4 register-bank transfers (R0_BANK..R7_BANK) are missing.

The emitter never decoded the four bank-register forms, so the generated code
had `/* UNKNOWN */` placeholders for them:

    stc  Rm_BANK, Rn        0000 nnnn 1mmm 0010   (mask 0xF08F == 0x0082)
    stc  Rm_BANK, @-Rn      0100 nnnn 1mmm 0011   (mask 0xF08F == 0x4083)
    ldc.l @Rn+, Rm_BANK     0100 nnnn 1mmm 0111   (mask 0xF08F == 0x4087)
    ldc  Rn, Rm_BANK        0100 nnnn 1mmm 1110   (mask 0xF08F == 0x408E)

(Mask is 0xF08F, not 0xF0FF: bit 7 is set for bank forms. Masking 0xF0FF also
collides with nothing here, but 0xF08F is the right predicate.)

The VC engine uses the banks as extra callback/spill registers: 0C03E220's
sprite-list renderer keeps its two TA-packet emit callbacks and its buffer
pointers in R0_BANK..R7_BANK and reloads them per strip. With the bank ops
dropped the registers came back as stale `r`s and the strip walker read
0x98000000-ish pointers (`[E246] ... r7=98000000 r11=8BF78CB4`), looping over
wild addresses at 0C03E26A. cpu->r_bank[8] already exists in SH4CPU.
"""
import os
import sys

import os as _os
_H = _os.path.dirname(_os.path.abspath(__file__))
G = _os.path.join(_os.environ.get('DC_DIR') or _os.path.join(_os.path.dirname(_H), 'dcrecomp'), 'tools', 'static_recompile.py')
s = open(G).read()
if '0022 bank registers' in s:
    print('0022: already applied')
    sys.exit(0)

anchor = (
    '        if (opcode & 0xF0FF) == 0x4047:  # LDC.L @Rm+, SPC\n'
    '            return f"cpu->spc = sh4_read32(cpu, cpu->r[{n}]); cpu->r[{n}] += 4;", False, None, False\n'
    '\n'
    '        # ---- DT Rn (decrement and test) ----\n'
)
add = (
    '        if (opcode & 0xF0FF) == 0x4047:  # LDC.L @Rm+, SPC\n'
    '            return f"cpu->spc = sh4_read32(cpu, cpu->r[{n}]); cpu->r[{n}] += 4;", False, None, False\n'
    '\n'
    '        # ---- 0022 bank registers (R0_BANK..R7_BANK); bit 7 set selects\n'
    '        # the bank form, mmm (bits 6-4) is the bank number ----\n'
    '        if (opcode & 0xF08F) == 0x0082:  # STC Rm_BANK, Rn\n'
    '            return f"cpu->r[{n}] = cpu->r_bank[{m & 7}];", False, None, False\n'
    '        if (opcode & 0xF08F) == 0x4083:  # STC.L Rm_BANK, @-Rn\n'
    '            return f"cpu->r[{n}] -= 4; sh4_write32(cpu, cpu->r[{n}], cpu->r_bank[{m & 7}]);", False, None, False\n'
    '        if (opcode & 0xF08F) == 0x4087:  # LDC.L @Rn+, Rm_BANK\n'
    '            return f"cpu->r_bank[{m & 7}] = sh4_read32(cpu, cpu->r[{n}]); cpu->r[{n}] += 4;", False, None, False\n'
    '        if (opcode & 0xF08F) == 0x408E:  # LDC Rn, Rm_BANK\n'
    '            return f"cpu->r_bank[{m & 7}] = cpu->r[{n}];", False, None, False\n'
    '\n'
    '        # ---- DT Rn (decrement and test) ----\n'
)
if anchor not in s:
    print('0022: anchor missing')
    sys.exit(1)
s = s.replace(anchor, add, 1)
open(G, 'w').write(s)
print('0022: bank register transfers (stc/ldc Rm_BANK) added to the generator')
