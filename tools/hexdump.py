#!/usr/bin/env python3
"""Hexdump regions of a file: hexdump.py <file> <offset> [<offset> ...]"""
import sys

path = sys.argv[1]
d = open(path, 'rb').read()
for a in sys.argv[2:]:
    off = int(a, 0)
    print(f"--- {off:#x} ---")
    blk = d[off:off + 0x100]
    for i in range(0, len(blk), 16):
        row = blk[i:i + 16]
        asc = ''.join(chr(c) if 32 <= c < 127 else '.' for c in row)
        print(f"{off + i:08x}  {row.hex(' ')}  {asc}")
