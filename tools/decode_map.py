#!/usr/bin/env python3
"""Per-64KB decode density of a SH-4 image with dcrecomp's decoder."""
import os, struct, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dcrecomp', 'tools'))
from sh4_disasm import decode_sh4  # noqa: E402

path, base = sys.argv[1], int(sys.argv[2], 0)
d = open(path, 'rb').read()
CH = 0x10000
print(f"{path} @ {base:#010x}")
print("  off        vaddr      decoded  total   pct   note")
for off in range(0, len(d), CH):
    blk = d[off:off + CH]
    good = tot = 0
    zeros = blk.count(0) / len(blk)
    for i in range(0, len(blk) - 1, 2):
        tot += 1
        op = struct.unpack_from('<H', blk, i)[0]
        mn, ops, br, tgt = decode_sh4(op, base + off + i)
        if mn and mn not in ('unknown', '.word'):
            good += 1
    note = ''
    if zeros > 0.9:
        note = 'zero fill'
    elif blk.count(0x4E) / len(blk) > 0.5:
        note = '0x4E fill'
    pct = 100 * good / tot if tot else 0
    if pct >= 60 or note:
        print(f"  {off:#08x}  {base+off:#010x}  {good:7d} {tot:6d}  {pct:5.1f}%  {note}")
