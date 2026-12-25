#!/usr/bin/env python3
"""Solve a SH-4 image's link base: match 32-bit literals against ASCII strings in the file.

For each candidate base B in a range, count literals P where (P - B) starts a printable string
preceded by NUL. The correct base wins by a wide margin.
"""
import struct, sys

path = sys.argv[1]
lo = int(sys.argv[2], 0)
hi = int(sys.argv[3], 0)
step = int(sys.argv[4], 0) if len(sys.argv) > 4 else 4
d = open(path, 'rb').read()
n = len(d)

vals = [struct.unpack_from('<I', d, o)[0] for o in range(0, n - 3, 2)]
vals = [v for v in vals if v >= 0x08000000]

def is_str_start(o):
    if o < 1 or o >= n - 6:
        return False
    if d[o - 1] != 0:
        return False
    c = d[o]
    if not (32 <= c < 127):
        return False
    k = 0
    while o + k < n and 32 <= d[o + k] < 127:
        k += 1
    return k >= 4

best = []
for B in range(lo, hi, step):
    hits = sum(1 for v in vals if is_str_start(v - B))
    best.append((hits, B))
best.sort(reverse=True)
for hits, B in best[:8]:
    print(f"  base {B:#010x}: {hits} literals point at string starts")
