#!/usr/bin/env python3
"""Propose --entries addresses: targets of `mov.l @(disp,PC),Rn ; jsr @Rn` pairs
that are inside the image but absent from the function map.

Usage: find_entries.py <bin> <base> <functions.json> <lo> <hi>
"""
import json, struct, sys

path, base, mapfile = sys.argv[1], int(sys.argv[2], 0), sys.argv[3]
lo, hi = int(sys.argv[4], 0), int(sys.argv[5], 0)
d = open(path, 'rb').read()
n = len(d)

known = set()
m = json.load(open(mapfile))
funcs = m['functions'] if isinstance(m, dict) else m
if isinstance(funcs, dict):
    known = {int(k, 0) & 0xFFFFFFFF for k in funcs}
else:
    for f in funcs:
        if isinstance(f, dict):
            a = f.get('address') or f.get('addr') or f.get('start')
        else:
            a = f
        if isinstance(a, str):
            a = int(a, 0)
        known.add(a & 0xFFFFFFFF)

hits = {}
for pc in range(0, n - 6, 2):
    op = struct.unpack_from('<H', d, pc)[0]
    if (op & 0xF000) != 0xD000:
        continue
    rn = (op >> 8) & 0xF
    eff = ((base + pc + 4) & ~3) + (op & 0xFF) * 4
    off = eff - base
    if not (0 <= off + 4 <= n):
        continue
    target = struct.unpack_from('<I', d, off)[0]
    if not (lo <= target < hi):
        continue
    # look for `jsr @Rn` (0100 nnnn 0000 1011) within the next 128 instructions
    for k in range(2, 0x100, 2):
        if pc + k + 2 > n:
            break
        op2 = struct.unpack_from('<H', d, pc + k)[0]
        if (op2 & 0xF0FF) == 0x400B and ((op2 >> 8) & 0xF) == rn:
            if target not in known:
                hits.setdefault(target, []).append(base + pc)
            break

print(f"# {len(hits)} call targets missing from the map")
for t in sorted(hits):
    print(f"0x{t:08X}   # from {', '.join(f'0x{s:08X}' for s in hits[t][:3])}")
