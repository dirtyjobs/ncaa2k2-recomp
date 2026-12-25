#!/usr/bin/env python3
"""Give every generated `rte` an exit.

The game's exception stub ends in `rte`; the translator emits it inline
(`cpu->sr = cpu->ssr; cpu->pc = cpu->spc;`) and lets execution fall through into
whichever function the recompiler put next - for this image that is 0x0C21B5A0,
a *second* restore stub, so a garbage frame gets popped. Emit
`sh4_rte_exit(cpu); return;` after the delay slot instead; the harness decides
where to go (back out of the IRQ shim, or re-enter at the restored spc).

Run after every recompile, like patch_dispatch.py.
"""
import glob, re, sys

INSERT = "    sh4_rte_exit(cpu);\n    return; /* rte */\n"


def stmt_end(lines, i):
    """Index of the last line of the statement starting at lines[i]."""
    depth = 0
    for j in range(i, min(i + 12, len(lines))):
        depth += lines[j].count("(") + lines[j].count("{")
        depth -= lines[j].count(")") + lines[j].count("}")
        if depth <= 0:
            return j
    return i


def main():
    pat = sys.argv[1] if len(sys.argv) > 1 else "src/game/game_code_*.c"
    files = sorted(glob.glob(pat))
    if not files:
        sys.exit("patch_rte: no generated files (cwd?)")
    total = 0
    for path in files:
        lines = open(path).readlines()
        out, i, changed = [], 0, False
        while i < len(lines):
            out.append(lines[i])
            if lines[i].strip() == "/* rte */" and i + 1 < len(lines) \
                    and "cpu->sr = cpu->ssr; cpu->pc = cpu->spc;" in lines[i + 1]:
                out.append(lines[i + 1])
                j = i + 1
                # the delay slot, if the generator emitted it inline
                if j + 1 < len(lines) and "delay slot" in lines[j + 1]:
                    end = stmt_end(lines, j + 1)
                    out.extend(lines[j + 1:end + 1])
                    j = end
                out.append(INSERT)
                total += 1
                changed = True
                i = j + 1
                continue
            i += 1
        if changed:
            open(path, "w").writelines(out)
    print("patch_rte: %d rte sites now leave their function" % total)


if __name__ == "__main__":
    main()
