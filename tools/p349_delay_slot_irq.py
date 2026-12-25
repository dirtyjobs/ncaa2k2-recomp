#!/usr/bin/env python3
"""P349: defer interrupt delivery during delay-slot memory reads (loader intro).

Interrupts are polled inside sh4_read* / sh4_fmov_load*.  For an indirect
branch (jsr/jmp/braf/bsrf) the generated code sets cpu->pc to the branch target
before running the delay slot.  If a VBlank is delivered inside a delay-slot
load and the ISR is suspended/task-switched, its rte later resumes through the
run loop at that pc (the branch target), skipping the rest of the delay slot
(e.g. ``mov.l @r15+,r14; r15+=4``): r15 is left 4 bytes low and the epilogue
pops garbage -- the B-picture decoder eventually returns to ctx (0x8C2CA000).

Fix: guard every delay-slot line that contains a polling memory read with
sh4_delay_slot_guard; sh4_poll_irq (dcrecomp-0061) leaves the IRQ pending
until the next poll outside the delay slot.

Post-regen script: run after tools/loader_gen.py (+ p272/p348/p287).  Idempotent.
"""
import glob, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAT = re.compile(r"^(\s*)(.*?)(/\* delay slot[^*]*\*/)\s*$")

def patch_file(path):
    n = 0
    out = []
    for line in open(path):
        if ("/* delay slot" in line and
                ("sh4_read" in line or "sh4_fmov_load" in line) and
                "sh4_delay_slot_guard" not in line):
            m = PAT.match(line.rstrip("\n"))
            if m:
                indent, code, comment = m.groups()
                stmt = code.strip()
                if not stmt.endswith(";"):
                    stmt += ";"
                line = (f"{indent}{{ sh4_delay_slot_guard = 1; {stmt} "
                        f"sh4_delay_slot_guard = 0; }} {comment}\n")
                n += 1
        out.append(line)
    if n:
        open(path, "w").writelines(out)
    return n

def main():
    total = 0
    files = sorted(glob.glob(os.path.join(ROOT, "src/loader/game_code_*.c")))
    files += sorted(glob.glob(os.path.join(ROOT, "src/loader/snig_game_code_*.c")))
    for f in files:
        total += patch_file(f)
    print(f"p349_delay_slot_irq: guarded {total} delay-slot read lines")
    return 0

if __name__ == "__main__":
    sys.exit(main())
