#!/usr/bin/env python3
"""Find braf switch targets for byte tables whose base is loaded via a LITERAL.

Form (seen at 0C06DD40, hit on the first live play snap):
    mov.l @(0C06DD70),r0   ; r0 = table address (0x0C06DD60)
    mov.b @(r0,r5),r1
    extu.b r1,r1
    braf r1                ; target = braf_pc + 4 + byte
braf_scan.py only recognizes `mova @(disp,PC),r0` as the table base, so this
class went missing.  Targets are mid entries (never entries.txt).
"""
import os, re, struct
ROOT = os.path.expanduser("~/Projects/dc-ncaa2k2")
d = open(os.path.join(ROOT, "disc/MAIN.BIN"), "rb").read()
base = 0x0C010000
n = len(d) // 2
def w(i): return struct.unpack_from("<H", d, i * 2)[0]
known = set()
for f in ("analysis/mid_entries.txt", "analysis/entries.txt"):
    for l in open(os.path.join(ROOT, f)):
        l = l.split("#")[0].strip()
        if l: known.add(int(l, 0))
hdr = open(os.path.join(ROOT, "include/game/game_functions.h")).read()
for m in re.finditer(r"void func_([0-9A-F]{8})\(", hdr):
    known.add(int(m.group(1), 16))

missing = {}
sites = 0
for i in range(n):
    op = w(i)
    if (op & 0xF0FF) != 0x0023:
        continue
    rn = (op >> 8) & 0xF
    pc = base + i * 2
    # find mov.b @(r0,rM),rN (0x0N46?) : opcode 0000 nnnn mmmm 1100? actual mov.b @(r0,Rm),Rn = 0x0004 | (n<<8) | (m<<4)
    load_idx = None
    for k in range(1, 10):
        j = i - k
        if j < 0: break
        o = w(j)
        if (o & 0xF00F) == 0x000C and ((o >> 8) & 0xF) == rn:   # mov.b @(r0,rM),rN
            load_idx = j
            break
    if load_idx is None:
        continue
    # table base: r0 set by mova (skip, braf_scan) or mov.l @(disp,PC),r0 literal
    table = None
    for dback in range(1, 24):
        j = load_idx - dback
        if j < 0: break
        o = w(j)
        if (o & 0xFF00) == 0xD000 and ((o >> 8) & 0xF) == 0:   # mov.l @(disp,PC),r0
            lit = ((base + j * 2) & ~3) + 4 + (o & 0xFF) * 4
            lo = lit - base
            if 0 <= lo + 4 <= len(d):
                table = struct.unpack_from("<I", d, lo)[0]
            break
        if (o & 0xFF00) == 0xC700:  # mova -> handled by braf_scan
            break
    if table is None or not (base <= table < base + len(d)):
        continue
    sites += 1
    to = table - base
    for e in range(0, 64):
        if to + e >= len(d): break
        tgt = pc + 4 + d[to + e]
        if tgt <= table or tgt > table + 0x4000 or (tgt & 1) or tgt >= base + len(d):
            break
        if tgt in known:
            continue
        missing.setdefault(tgt, set()).add(pc)

print("literal-ptr braf sites: %d, missing targets: %d" % (sites, len(missing)))
with open(os.path.join(ROOT, "analysis/litptr_braf_missing.txt"), "w") as f:
    for t in sorted(missing):
        f.write("0x%08X  # litptr-braf %s\n" % (t, ",".join("0x%08X" % s for s in sorted(missing[t]))))
if "--add" in os.sys.argv:
    with open(os.path.join(ROOT, "analysis/mid_entries.txt"), "a") as f:
        f.write("\n# literal-pointer byte-table braf targets (tools/litptr_braf_scan.py)\n")
        for t in sorted(missing):
            f.write("0x%08X\n" % t)
    print("appended %d to analysis/mid_entries.txt" % len(missing))
for t in sorted(missing)[:60]:
    print("  0x%08X from %s" % (t, ",".join("0x%08X" % s for s in sorted(missing[t]))))
