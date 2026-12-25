#!/usr/bin/env python3
"""Solve a SH-4 image's link base from string-pointer literals.

For each known in-file offset S of a string, any literal V that points at it satisfies
base = V - S. Histogram V - S over the whole file.
"""
import struct, sys, collections

path = sys.argv[1]
offsets = [int(x, 0) for x in sys.argv[2:]]
d = open(path, 'rb').read()
vals = [(o, struct.unpack_from('<I', d, o)[0]) for o in range(0, len(d) - 3, 2)]

for S in offsets:
    hits = collections.Counter()
    for o, v in vals:
        for region in (0x8C000000, 0x0C000000, 0xAC000000):
            B = v - S
            if region <= B < region + 0x01000000 and (B & 3) == 0:
                hits[B] += 1
    print(f"== offset {S:#x} ==")
    for B, n in hits.most_common(8):
        print(f"  base {B:#010x}  x{n}")
