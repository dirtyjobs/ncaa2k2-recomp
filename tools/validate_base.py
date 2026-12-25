#!/usr/bin/env python3
"""Validate a candidate link base using code-pointer tables.

Find runs of >=6 consecutive 32-bit values that all fall inside [B, B+size) and are
4-byte aligned; report how many of those targets begin with a common SH-4 prologue.
Also decode one table and show the first bytes at each target.
"""
import struct, sys, collections

path, B = sys.argv[1], int(sys.argv[2], 0)
d = open(path, 'rb').read()
n = len(d)
PROLOGUES = {b'\xe6\x2f', b'\x22\x4f', b'\xd6\x2f', b'\xc6\x2f', b'\x86\x2f', b'\x96\x2f',
             b'\xa6\x2f', b'\xb6\x2f', b'\x43\x6c', b'\x53\x6e', b'\x43\x2f', b'\xf3\x6e',
             b'\xe6\x6f', b'\xf6\x2f', b'\x22\x4f'}

tables = []
i = 0
while i + 4 * 6 <= n:
    run = []
    j = i
    while j + 4 <= n:
        v = struct.unpack_from('<I', d, j)[0]
        if B <= v < B + n and ((v - B) & 1) == 0:
            run.append((j, v))
            j += 4
        else:
            break
    if len(run) >= 6:
        tables.append(run)
        i = j
    else:
        i += 4

print(f"candidate base {B:#010x}: {len(tables)} runs of >=6 in-image pointers")
hits = tot = 0
for t in tables:
    for _, v in t:
        o = v - B
        tot += 1
        if d[o:o + 2] in PROLOGUES:
            hits += 1
print(f"  {hits}/{tot} targets start with a common SH-4 prologue ({100*hits/max(tot,1):.1f}%)")
tables.sort(key=len, reverse=True)
for t in tables[:3]:
    print(f"\n  table at {t[0][0]:#x} len {len(t)}:")
    for off, v in t[:6]:
        o = v - B
        print(f"    {v:#010x} -> file {o:#08x}  {d[o:o+8].hex(' ')}")
