#!/usr/bin/env python3
"""Disassemble a range of a SH-4 image with dcrecomp's decoder (mnemonics + literal targets).

Usage: sh4_list.py <bin> <base> <start_vaddr> <end_vaddr>
"""
import os, struct, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dcrecomp', 'tools'))
from sh4_disasm import decode_sh4  # noqa: E402

path, base, start, end = sys.argv[1], int(sys.argv[2], 0), int(sys.argv[3], 0), int(sys.argv[4], 0)
data = open(path, 'rb').read()

for va in range(start, end, 2):
    off = va - base
    if off < 0 or off + 2 > len(data):
        continue
    op = struct.unpack_from('<H', data, off)[0]
    mn, ops, is_branch, tgt = decode_sh4(op, va)
    extra = ''
    # annotate PC-relative literal loads (mov.l @(disp,PC),Rn)
    if (op & 0xF000) == 0xD000:
        disp = op & 0xFF
        rn = (op >> 8) & 0xF
        eff = ((va + 4) & ~3) + disp * 4
        eoff = eff - base
        if 0 <= eoff + 4 <= len(data):
            val = struct.unpack_from('<I', data, eoff)[0]
            extra = f'   ; @{eff:#010x} = {val:#010x}'
    if tgt is not None and isinstance(tgt, int):
        extra += f'   ; -> {tgt:#010x}'
    if mn == 'unknown' or not mn:
        continue
    print(f"  {va:#010x}: {op:04x}  {mn} {ops}{extra}")
