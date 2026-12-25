#!/usr/bin/env python3
"""Find braf switch targets for 16-bit word tables (mov.w @(r0,rM),rN).

Some switches stage a WORD table instead of the byte table braf_scan.py handles:
  mova @(table),r0 ; add rM,rM ; mov.w @(r0,rM),rN ; ... ; braf rN
target = braf_pc + 4 + word. Also finds the read/mid-entry wrapper gap this
leaves (e.g. 0C1A7AD6 -> 0C1A8380/8400/8440, hit during pregame state flow).
Appends missing even targets to analysis/mid_entries.txt (never entries.txt:
a split at a switch arm breaks the containing function).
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
    table = None; found = False
    for k in range(1, 33):
        j = i - k
        if j < 0: break
        o = w(j)
        if (o & 0xF00F) == 0x000D and ((o >> 8) & 0xF) == rn:
            found = True
        if (o & 0xF000) == 0xC000:
            if found:
                table = ((base + j * 2) & ~3) + 4 + (o & 0xFF) * 4
            break
    if table is None:
        continue
    sites += 1
    off = table - base
    for e in range(0, 4096, 2):
        if off + e + 2 > len(d): break
        v = struct.unpack_from("<H", d, off + e)[0]
        t = pc + 4 + v
        if t <= pc or (t & 1) or not (base <= t < base + len(d)):
            break
        if t not in known:
            missing.setdefault(t, set()).add(pc)
print("sites %d, missing %d" % (sites, len(missing)))
out = os.path.join(ROOT, "analysis/word_braf_missing.txt")
with open(out, "w") as f:
    for t in sorted(missing):
        f.write("0x%08X  # word-table braf %s\n" % (t, ",".join("0x%08X" % s for s in sorted(missing[t]))))


# --- literal-offset braf targets (mov.w/mov.b @(disp,PC),rN ; braf rN) ------
# A single-target computed jump, not a table: the offset sits in a PC-relative
# literal (e.g. 0C0E76CE mov.w @(0C0E76D2),r12=0x1F02 ; braf r12 -> 0C0E95D4).
lit_missing = {}
lit_sites = 0
for i in range(n):
    op = w(i)
    if (op & 0xF0FF) != 0x0023:
        continue
    rn = (op >> 8) & 0xF
    pc = base + i * 2
    for k in range(1, 13):
        j = i - k
        if j < 0: break
        o = w(j)
        if (o & 0xF000) == 0x9000 and ((o >> 8) & 0xF) == rn:
            ad = ((base + j * 2) & ~3) + 4 + (o & 0xFF) * 2
            off = ad - base
            if 0 <= off <= len(d) - 2:
                v = struct.unpack_from("<H", d, off)[0]
                if v & 0x8000: v -= 0x10000
                t = pc + 4 + v; lit_sites += 1
                if base <= t < base + len(d) and (t & 1) == 0 and t not in known:
                    lit_missing.setdefault(t, set()).add(pc)
            break
        if (o & 0xFF00) == 0x8400 and rn == 0:
            ad = ((base + j * 2) & ~3) + 4 + (o & 0xFF)
            off = ad - base
            if 0 <= off < len(d):
                t = pc + 4 + d[off]; lit_sites += 1
                if base <= t < base + len(d) and (t & 1) == 0 and t not in known:
                    lit_missing.setdefault(t, set()).add(pc)
            break
print("literal braf sites %d, missing %d" % (lit_sites, len(lit_missing)))
out2 = os.path.join(ROOT, "analysis/lit_braf_missing.txt")
with open(out2, "w") as f:
    for t in sorted(lit_missing):
        f.write("0x%08X  # literal-offset braf %s\n" % (t, ",".join("0x%08X" % s for s in sorted(lit_missing[t]))))
