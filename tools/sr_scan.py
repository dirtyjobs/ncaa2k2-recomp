#!/usr/bin/env python3
"""Find every SR access (stc SR,Rn / ldc Rn,SR / stc.l / ldc.l) in an SH-4 image.

The engine keeps SR in a register, so a store trap cannot see the IMASK write
that parks a thread. This lists the sites statically so they can be bracketed
with a runtime trace or disassembled directly.

usage: sr_scan.py <bin> <base> [lo hi] [--pages]
"""
import sys
import struct
import collections

def main(argv):
    if len(argv) < 3:
        print(__doc__); return 1
    path, base = argv[1], int(argv[2], 0)
    rest = argv[3:]
    pages = '--pages' in rest
    rest = [a for a in rest if a != '--pages']
    lo = int(rest[0], 0) if len(rest) > 0 else base
    hi = int(rest[1], 0) if len(rest) > 1 else base + 0x100000000

    data = open(path, 'rb').read()
    n = len(data) // 2
    words = struct.unpack_from('<%dH' % n, data, 0)

    kinds = {
        0x0002: 'stc  SR,Rn',
        0x4007: 'ldc.l @Rn+,SR',
        0x4003: 'stc.l SR,@-Rn',
        0x400E: 'ldc  Rn,SR',
    }
    hist = collections.Counter()
    sites = []
    for i, w in enumerate(words):
        k = w & 0xF0FF
        if k in kinds:
            addr = base + i * 2
            hist[addr >> 12] += 1
            sites.append((addr, kinds[k], w, (w >> 8) & 0xF))

    if pages:
        print('--- SR sites per 4 KB page (addr: count) ---')
        for p in sorted(hist):
            print('0x%08X: %d' % (p << 12, hist[p]))
        print('total %d' % len(sites))

    sel = [s for s in sites if lo <= s[0] < hi]
    print('--- %d site(s) in 0x%08X..0x%08X ---' % (len(sel), lo, hi))
    for addr, name, w, rn in sel:
        print('0x%08X: %04X  %-14s r%d' % (addr, w, name, rn))
    return 0

if __name__ == '__main__':
    sys.exit(main(sys.argv))
