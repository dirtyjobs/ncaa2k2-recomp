#!/usr/bin/env python3
"""Histogram pointer-like literals in a SH-4 image by 64KB page."""
import struct, sys, collections

path = sys.argv[1]
lo = int(sys.argv[2], 0)
hi = int(sys.argv[3], 0)
d = open(path, 'rb').read()
buckets = collections.Counter()
samples = {}
for o in range(0, len(d) - 3, 2):
    v = struct.unpack_from('<I', d, o)[0]
    if lo <= v < hi:
        b = v & ~0xFFFF
        buckets[b] += 1
        samples.setdefault(b, v)
print(f"{path}: {sum(buckets.values())} literals in [{lo:#x},{hi:#x})")
for b, n in buckets.most_common(25):
    print(f"  {b:#010x}  x{n:6d}   e.g. {samples[b]:#010x}")
