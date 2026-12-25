#!/usr/bin/env python3
"""List braf switch-table targets that are not yet in mid_entries.txt.

For every `braf rN` (0x0n23) look back up to 40 instructions for the
`mova @(disp,PC),r0` that builds the table, read up to 48 table bytes, and
compute target = braf_pc + 4 + byte. Keep targets that land after the table
and before table+0x800, are even, and are not already function starts.
"""
import os, struct, sys

ROOT = os.path.expanduser("~/Projects/dc-ncaa2k2")
d = open(os.path.join(ROOT, "disc/MAIN.BIN"), "rb").read()
base = 0x0C010000
size = len(d)

mid = set()
for line in open(os.path.join(ROOT, "analysis/mid_entries.txt")):
    line = line.split('#')[0].strip()
    if line:
        mid.add(int(line, 0))
funcs = set()
hdr = open(os.path.join(ROOT, "include/game/game_functions.h")).read()
import re
for m in re.finditer(r"void func_([0-9A-F]{8})\(", hdr):
    funcs.add(int(m.group(1), 16))

def u16(off):
    return struct.unpack_from("<H", d, off)[0]

missing = {}
sites = 0
for off in range(0, size - 1, 2):
    op = u16(off)
    if (op & 0xF0FF) != 0x0023:
        continue
    braf_pc = base + off
    table = None
    for k in range(2, 84, 2):
        j = off - k
        if j < 0:
            break
        pop = u16(j)
        if (pop & 0xFF00) == 0xC700:  # mova @(disp,PC), r0
            table = ((base + j) & ~3) + 4 + (pop & 0xFF) * 4
            break
    if table is None or not (base <= table < base + size):
        continue
    sites += 1
    to = table - base
    for i in range(0, 48):
        if to + i >= size:
            break
        tgt = braf_pc + 4 + d[to + i]
        if tgt < table or tgt > table + 0x800 or (tgt & 1):
            continue
        if tgt >= base + size:
            continue
        if tgt in funcs or tgt in mid:
            continue
        missing.setdefault(tgt, set()).add(braf_pc)

print("braf sites with table: %d, distinct missing targets: %d" % (sites, len(missing)))
with open(os.path.join(ROOT, "analysis/braf_missing.txt"), "w") as f:
    for t in sorted(missing):
        f.write("0x%08X  # braf %s\n" % (t, ",".join("0x%08X" % s for s in sorted(missing[t]))))
for t in sorted(missing)[:40]:
    print("  0x%08X from %s" % (t, ",".join("0x%08X" % s for s in sorted(missing[t]))))
