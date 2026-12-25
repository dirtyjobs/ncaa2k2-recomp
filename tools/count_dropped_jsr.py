import re, glob, collections
tot = 0; dropped = []
for f in sorted(glob.glob("src/game/*.c")):
    L = open(f, encoding="utf-8", errors="replace").read().split("\n")
    for i, ln in enumerate(L):
        if "cpu->pc = cpu->r[" in ln and "jsr" in ln or ("cpu->pc = cpu->r[" in ln and "jmp @r" in ln):
            tot += 1
            win = "\n".join(L[i:i+4])
            if "sh4_call_indirect" not in win and "sh4_jump_indirect" not in win:
                dropped.append((f, i+1, ln.strip()))
print("call/branch sites with an indirect target:", tot)
print("sites whose call is MISSING:", len(dropped))
for d in dropped[:15]: print("  %s:%d %s" % d)
