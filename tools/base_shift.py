#!/usr/bin/env python3
"""Histogram (literal & 0xFFFFFF) - string_start offsets, to find the base shift."""
import struct, sys, collections

path = sys.argv[1]
d = open(path, 'rb').read()
n = len(d)

# string starts: NUL followed by >=4 printable bytes
starts = set()
for o in range(1, n - 5):
    if d[o - 1] == 0 and 32 <= d[o] < 127 and 32 <= d[o + 1] < 127 and 32 <= d[o + 2] < 127:
        starts.add(o)

hist = collections.Counter()
total = 0
for o in range(0, n - 3, 2):
    P = struct.unpack_from('<I', d, o)[0]
    if not (0x0C000000 <= P < 0x0D000000):
        continue
    total += 1
    base_off = P & 0xFFFFFF
    for k in range(-256, 257, 1):
        if (base_off + k) in starts:
            hist[k] += 1
print(f"{total} literals in 0x0C range")
print("top base shifts (literal_off + shift = string start):")
for k, c in hist.most_common(10):
    print(f"  shift {k:+5d}: {c}")
