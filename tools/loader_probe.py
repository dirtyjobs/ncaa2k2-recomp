#!/usr/bin/env python3
"""Locate code that references a string/constant in a SH-4 image.

Usage: loader_probe.py <bin> <base> <file_offset> [<file_offset> ...]

For each file offset: hexdump around it, then find every 32-bit LE literal equal to its
virtual address, then find every `mov.l @(disp,PC),Rn` that loads that literal, printing
the referencing instruction and a few instructions after it.
"""
import struct, sys

def lits(data):
    return {i: struct.unpack_from('<I', data, i)[0]
            for i in range(0, len(data) - 3, 2)}

def xrefs(data, base, target_vaddr):
    """Return [(instr_vaddr, rn, literal_file_off)] referencing target_vaddr."""
    hits = []
    for off in range(0, len(data) - 3, 4):
        if struct.unpack_from('<I', data, off)[0] == target_vaddr:
            lit_vaddr = base + off
            # find mov.l @(disp,PC),Rn whose literal address is lit_vaddr
            for i0 in range(max(0, off - 4096), off, 2):
                op = struct.unpack_from('<H', data, i0)[0]
                if (op & 0xF000) != 0xD000:
                    continue
                disp = op & 0xFF
                rn = (op >> 8) & 0xF
                eff = ((base + i0 + 4) & ~3) + disp * 4
                if eff == lit_vaddr:
                    hits.append((base + i0, rn, off))
    return hits

def dump(data, off, before=0x60, after=0x80):
    s, e = max(0, off - before), min(len(data), off + after)
    b = data[s:e]
    for i in range(0, len(b), 16):
        row = b[i:i + 16]
        asc = ''.join(chr(c) if 32 <= c < 127 else '.' for c in row)
        print(f"  {s + i:08x}  {row.hex(' ')}  {asc}")

if __name__ == '__main__':
    path, base = sys.argv[1], int(sys.argv[2], 0)
    data = open(path, 'rb').read()
    for a in sys.argv[3:]:
        off = int(a, 0)
        v = base + off
        print(f"== file offset {off:#x}  vaddr {v:#010x} ==")
        dump(data, off)
        for instr, rn, litoff in xrefs(data, base, v):
            print(f"  code at {instr:#010x}: mov.l @(disp,PC),R{rn}  (literal at {base+litoff:#010x})")
            # show the next 12 instructions
            rel = instr - base + 2
            for k in range(12):
                if rel + 2 * k >= len(data):
                    break
                op = struct.unpack_from('<H', data, rel + 2 * k)[0]
                print(f"      {instr + 2*k:#010x}: {op:04x}")
