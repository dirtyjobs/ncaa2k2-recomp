#!/usr/bin/env python3
"""Scan a SH-4 image for literal values pointing outside its own window (candidate module bases)."""
import struct, sys, collections

def scan(path, lo, hi, size):
    d = open(path, 'rb').read()
    hits = collections.Counter()
    for off in range(0, len(d) - 3, 4):
        v = struct.unpack_from('<I', d, off)[0]
        if lo <= v < hi:
            hits[v] += 1
    print(f"== {path}: values in [{lo:#x},{hi:#x}) ==")
    for v, n in hits.most_common(40):
        print(f"  {v:#010x}  x{n}")

def window_stats(path, base_hint):
    """For each candidate base, how many literals fall inside its own image window?"""
    d = open(path, 'rb').read()
    size = len(d)
    vals = [struct.unpack_from('<I', d, o)[0] for o in range(0, size - 3, 4)]
    cands = [0x8C010000, 0x8C020000, 0x8C040000, 0x8C100000, 0x8C110000, 0x8C120000,
             0x8C200000, 0x8C300000, 0x8C338000, 0x8C340000, 0x8C400000, 0x8C500000,
             0x8C600000, 0x8C700000, 0x8C800000, 0x0C020000, 0x0C100000, 0x0C400000]
    print(f"== {path} ({size:#x} bytes) self-reference score by base ==")
    for b in cands:
        n = sum(1 for v in vals if b <= v < b + size)
        print(f"  base {b:#010x}: {n:6d} literals inside own window")

if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'scan':
        scan(sys.argv[2], int(sys.argv[3], 0), int(sys.argv[4], 0), 0)
    elif cmd == 'score':
        window_stats(sys.argv[2], 0)
