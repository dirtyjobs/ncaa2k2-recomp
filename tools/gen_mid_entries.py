#!/usr/bin/env python3
"""Rebuild analysis/mid_entries.txt (resume points) from the generated tree.

Every instruction that performs a guest memory read (including FMOV loads,
which poll via sh4_read_float inside the helper) can be interrupted
(interrupts are polled inside sh4_read*), and an rte-switch then has to
re-enter at that exact pc. The generator (patch 0014) reads this file and
turns each address into a mid-function entry label + wrapper.

Loader tree: an rte-reenter resumes a loader instruction through the run
loop, and an rts from that re-entered tail returns to the run loop at the
saved pr, so the loader's memory-access pcs and every bsr/jsr return address
also need wrappers. They are emitted only when in the loader image range.

Run after a translate+patching pass:  python3 tools/gen_mid_entries.py
It unions the fresh read-pc sites with any existing entries so nothing is
lost when the generated tree shrinks.
"""
import glob, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'analysis/mid_entries.txt')
PAT = re.compile(r"cpu->pc = 0x([0-9A-F]{8})u; [^\n]*sh4_(?:read|fmov_load)")
PAT_LDR_ACC = re.compile(r"cpu->pc = 0x([8][C][0-9A-F]{6})u; [^\n]*sh4_(?:read|write|fmov_load)")
PAT_LDR_RET = re.compile(r"cpu->pr = 0x([8][C][0-9A-F]{6})u;")

def main():
    pcs = set()
    if os.path.exists(OUT):
        for line in open(OUT):
            line = line.split('#')[0].strip()
            if line:
                pcs.add(int(line, 0))
    before = len(pcs)
    for f in glob.glob(os.path.join(ROOT, 'src/game/game_code_*.c')):
        for m in PAT.finditer(open(f, errors='replace').read()):
            pcs.add(int(m.group(1), 16))
    n_ldr = 0
    for f in glob.glob(os.path.join(ROOT, 'src/loader/game_code_*.c')):
        txt = open(f, errors='replace').read()
        for rx in (PAT_LDR_ACC, PAT_LDR_RET):
            for m in rx.finditer(txt):
                a = int(m.group(1), 16)
                if 0x8C010000 <= a < 0x8C400000 and (a & 1) == 0:
                    if a not in pcs:
                        pcs.add(a); n_ldr += 1
    with open(OUT, 'w') as fh:
        for a in sorted(pcs):
            fh.write('0x%08X\n' % a)
    print('mid_entries: %d -> %d (+%d loader) -> %s' % (before, len(pcs), n_ldr, OUT))
    return 0

if __name__ == '__main__':
    sys.exit(main())
