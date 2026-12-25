#!/usr/bin/env python3
"""Insert the dropped indirect call at delay-slot-entry sites.

Shape (from the generator, patch 0010's target class):

    cpu->pr = 0xPPPPPPPPu; cpu->pc = cpu->r[N]; /* jsr @rN */
L_XXXXXXXX:;
    <delay-slot instruction>

The walker treats the delay slot as an entry point and emits it under its own
label, but the fall-through path never gets its sh4_call_indirect, so the call
is silently skipped. Inserting the call above the label restores it: pr/pc are
already set, and the label path (a branch into the slot) correctly skips it.

Idempotent. Run after patch_dispatch/patch_rte/patch_ctx_switch, before build.
"""
import glob, re, sys

LABEL = re.compile(r"^L_[0-9A-F]{8}:;$")
JSR = re.compile(r"cpu->pc = cpu->r\[\d+\]; /\* (jsr|bsrf) @r\d+ \*/")
total = 0
for f in sorted(glob.glob("src/game/*.c")):
    lines = open(f, encoding="utf-8", errors="replace").read().split("\n")
    out = []
    n = 0
    for i, ln in enumerate(lines):
        out.append(ln)
        if not JSR.search(ln):
            continue
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if LABEL.fullmatch(nxt):
            out.append("    sh4_call_indirect(cpu); /* dc-ncaa2k2: dropped by the walk */")
            n += 1
    if n:
        open(f, "w", encoding="utf-8").write("\n".join(out))
        print("%s: %d call(s) restored" % (f, n))
        total += n
print("total restored:", total)
