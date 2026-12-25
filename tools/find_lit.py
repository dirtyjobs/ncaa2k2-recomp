#!/usr/bin/env python3
"""Find literals equal to a value, and the mov.l @(disp,PC) instructions that load them."""
import struct, sys, os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dcrecomp', 'tools'))
from sh4_disasm import decode_sh4

path, base, val = sys.argv[1], int(sys.argv[2], 0), int(sys.argv[3], 0)
d = open(path, 'rb').read()
locs = [o for o in range(0, len(d) - 3) if struct.unpack_from('<I', d, o)[0] == val]
print(f"{len(locs)} literal(s) equal to {val:#010x} in {path}")
for lo in locs:
    lva = base + lo
    print(f"\nliteral at file {lo:#x} vaddr {lva:#010x}")
    for i0 in range(max(0, lo - 8192), lo, 2):
        op = struct.unpack_from('<H', d, i0)[0]
        if (op & 0xF000) != 0xD000:
            continue
        eff = ((base + i0 + 4) & ~3) + (op & 0xFF) * 4
        if eff == lva:
            va = base + i0
            rn = (op >> 8) & 0xF
            print(f"  loaded at {va:#010x} -> R{rn}")
            for k in range(-8 * 2, 16 * 2, 2):
                o = i0 + k
                if o < 0 or o + 2 > len(d):
                    continue
                o2 = struct.unpack_from('<H', d, o)[0]
                mn, ops, br, tgt = decode_sh4(o2, base + o)
                mark = '>>' if k == 0 else '  '
                print(f"   {mark} {base + o:#010x}: {o2:04x} {mn} {ops}")
