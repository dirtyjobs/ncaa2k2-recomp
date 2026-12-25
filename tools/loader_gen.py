#!/usr/bin/env python3
"""Build the 1ST_READ.BIN (loader) stage from the disc image.

Steps (run from the repo root):
  1. python3 ../../dcrecomp/tools/static_recompile.py disc/1ST_READ.BIN \
         <tmp>/loader_gen <tmp>/loader_inc --base 0x8C010000   (~30 s)
  2. copy + rewrite the generated files into src/loader and include/loader
       - include "loader/loader_functions.h" instead of game/game_functions.h
       - indirect calls go to loader_call_indirect/loader_jump_indirect
  3. write src/loader/loader_dispatch.c: the loader's own function table plus
     the stage logic (hand-off to MAIN.BIN, low-RAM BIOS stub aliases, LTRACE)
  4. python3 tools/patch_rte.py "src/loader/game_code_*.c"   (rte -> sh4_rte_exit)

src/loader, include/loader are generated and gitignored; re-run this after a
recompile or after pulling a new loader_dispatch.c template.
"""
import glob, os, re, subprocess, sys, tempfile

# The loader reads a 5-sector chunk at FAD 545571 into 0x0CFD0000 (SNIG header
# with entry offset 0x2000) and calls 0x8CFD2000: the ginxfer stub that copies
# the staged MAIN.BIN (0x8C820000) onto the loader itself (0x8C010000), applies
# its relocations and rte's to 0xAC010000. Static code at a fixed RAM address,
# so it is recompiled at that base and dispatched by loader_call_indirect.
SNIG_FAD = 545571
SNIG_SECTORS = 5
SNIG_BASE = 0x8CFD0000
SNIG_ENTRY = "0x8CFD2000"
DEFAULT_GDI_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "disc")


def extract_snig():
    gdir = os.environ.get("DCRECOMP_GDI_DIR") or DEFAULT_GDI_DIR
    gdis = sorted(glob.glob(os.path.join(gdir, "*.gdi")))
    if not gdis:
        print("snig: no .gdi under", gdir)
        return None
    lba = SNIG_FAD - 150
    out = bytearray()
    with open(gdis[0], errors="replace") as gf:
        lines = gf.read().splitlines()[1:]
    for line in lines:
        q = line.split()
        if len(q) < 5:
            continue
        tlba, ssize, fname = int(q[1]), int(q[3]), q[4]
        path = os.path.join(os.path.dirname(gdis[0]), fname)
        if not os.path.exists(path):
            continue
        n = os.path.getsize(path) // ssize
        if not (tlba <= lba < tlba + n):
            continue
        with open(path, "rb") as f:
            f.seek((lba - tlba) * ssize)
            for _ in range(SNIG_SECTORS):
                raw = f.read(ssize)
                if ssize == 2352:
                    out += raw[16:16 + 2048]
                else:
                    out += raw[:2048]
        break
    if not out:
        print("snig: fad %d not found on disc" % SNIG_FAD)
        return None
    return bytes(out)


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src", "loader")
INC = os.path.join(ROOT, "include", "loader")

PREAMBLE = r"""/* Loader (1ST_READ.BIN) function table and indirect call handling.
 * Generated from the loader recompilation table; see tools/loader_gen.sh. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include "recompiler/sh4_cpu.h"
#include "hal/dc_bios.h"
#include "hal/dc_hardware.h"
#include "loader/loader_functions.h"
#include "loader/snig_functions.h"
#include "game/game_functions.h"

typedef struct {
    uint32_t addr;
    void (*func)(SH4CPU *cpu);
} LoaderFuncEntry;

"""

SUFFIX = r"""
#define LOADER_TABLE_SIZE @@SIZE@@

/* 1 while the loader stage runs, 0 after it hands over to MAIN.BIN. */
int g_boot_stage = 1;
/* set once the loader has actually done something (so the entry PC itself
 * is not mistaken for the final jump). */
static int loader_running;

static void (*loader_find_function(uint32_t addr))(SH4CPU *cpu) {
    int lo = 0, hi = LOADER_TABLE_SIZE - 1;
    while (lo <= hi) {
        int mid = (lo + hi) / 2;
        if (loader_table[mid].addr == addr) return loader_table[mid].func;
        if (loader_table[mid].addr < addr) lo = mid + 1;
        else hi = mid - 1;
    }
    return NULL;
}

void loader_call_indirect(SH4CPU *cpu) {
    uint32_t phys = cpu->pc & 0x1FFFFFFFu;
    static int ulog = 0;
    if (sh4_bios_syscall(cpu)) { loader_running = 1; return; }
    /* HAND-OFF: the loader loaded MAIN.BIN over itself and jumps to its base.
     * MAIN.BIN's entry stub at 0x0C010000 starts with 0xD001 0x402B; the
     * loader's own entry at the same address is six nops. */
    if (loader_running && (phys == 0x0C010000u) &&
        sh4_read16(cpu, 0x0C010000u) == 0xD001u && sh4_read16(cpu, 0x0C010002u) == 0x402Bu) {
        g_boot_stage = 0;
        dc_hw_padseq_restart();   /* PADSEQ t=0 at game start, not loader start */
        printf("[BOOT] loader hands off to MAIN.BIN (pc=%08X pr=%08X r4=%08X r15=%08X)\n",
               cpu->pc, cpu->pr, cpu->r[4], cpu->r[15]);
        fflush(stdout);
        func_0C010000(cpu);
        return;
    }
    /* The loader copies its own exception stubs into the BIOS low page
     * (general 0x0C000100, TLB 0x0C000400, interrupt 0x0C000600); their
     * source is the loader image, so map the copies back to recompiled code. */
    if (phys < 0x0C010000u) {
        static const struct { uint32_t lo, hi, src; } lowmap[] = {
            { 0x0C000100u, 0x0C000200u, 0x8C043934u },
            { 0x0C000400u, 0x0C000500u, 0x8C043934u },
            { 0x0C000600u, 0x0C000700u, 0x8C043968u },
        };
        for (unsigned i = 0; i < 3; i++) {
            if (phys >= lowmap[i].lo && phys < lowmap[i].hi) {
                cpu->pc = lowmap[i].src + (phys - lowmap[i].lo);
                phys = cpu->pc & 0x1FFFFFFFu;
                break;
            }
        }
    }
    static uint32_t lrange_lo, lrange_hi;
    static int lrange_init = -1;
    if (lrange_init < 0) {
        lrange_init = 0;
        const char *e = getenv("DCRECOMP_LRANGE");
        if (e) { char *ep; lrange_lo = (uint32_t)strtoul(e, &ep, 0);
                 if (*ep == ',') lrange_hi = (uint32_t)strtoul(ep + 1, NULL, 0);
                 lrange_init = 1; }
    }
    static uint32_t lpeek[8];
    static int lpeek_n = -1;
    if (lpeek_n < 0) {
        lpeek_n = 0;
        const char *e = getenv("DCRECOMP_LPEEK");
        if (e) while (*e && lpeek_n < 8) {
            while (*e == ',' || *e == ' ') e++;
            if (!*e) break;
            lpeek[lpeek_n++] = (uint32_t)strtoul(e, (char **)&e, 0);
        }
    }
    static uint32_t ltrace[16];
    static int ltrace_n = -1;
    if (ltrace_n < 0) {
        ltrace_n = 0;
        const char *e = getenv("DCRECOMP_LTRACE");
        if (e) while (*e && ltrace_n < 16) {
            while (*e == ',' || *e == ' ') e++;
            if (!*e) break;
            ltrace[ltrace_n++] = (uint32_t)strtoul(e, (char **)&e, 0);
        }
    }
    loader_running = 1;
    void (*fn)(SH4CPU *) = loader_find_function(cpu->pc);
    if (!fn) fn = loader_find_function(phys | 0x80000000u);   /* P2/P1 alias */
    if (!fn) fn = loader_find_function(phys);
    if (fn) {
        int ti = -1;
        uint32_t target = cpu->pc;
        for (int i = 0; i < ltrace_n; i++)
            if (ltrace[i] == target || ltrace[i] == (phys | 0x80000000u) || ltrace[i] == phys) { ti = i; break; }
        int irange = 0;
        if (lrange_init == 1 && (phys | 0x80000000u) >= lrange_lo && (phys | 0x80000000u) < lrange_hi) {
            static int rlogged = 0;
            if (rlogged < 1200) { rlogged++; irange = 1;
                printf("[LR] call %08X r4=%08X r5=%08X r6=%08X r7=%08X pr=%08X r15=%08X\n",
                       target, cpu->r[4], cpu->r[5], cpu->r[6], cpu->r[7], cpu->pr, cpu->r[15]);
            }
        }
        if (ti >= 0) {
            printf("[LT] call %08X r4=%08X r5=%08X r6=%08X r7=%08X r9=%08X r14=%08X r15=%08X pr=%08X\n",
                   target, cpu->r[4], cpu->r[5], cpu->r[6], cpu->r[7],
                   cpu->r[9], cpu->r[14], cpu->r[15], cpu->pr);
            for (int pi = 0; pi < lpeek_n; pi++)
                printf("     peek %08X = %08X\n", lpeek[pi], sh4_read32(cpu, lpeek[pi]));
        }
        fn(cpu);
        if (ti >= 0) {
            printf("[LT] ret  %08X r0=%08X r14=%08X r15=%08X\n", target, cpu->r[0], cpu->r[14], cpu->r[15]);
            fflush(stdout);
        }
        if (irange) {
            printf("[LR] ret  %08X r0=%08X\n", target, cpu->r[0]);
            fflush(stdout);
        }
        return;
    }
    if (ulog < 60) {
        ulog++;
        printf("[LDISPATCH] unresolved call 0x%08X (pr=0x%08X r15=%08X sr=%08X ret=%08X r0=%08X r1=%08X r2=%08X r3=%08X r4=%08X r5=%08X r6=%08X r7=%08X r14=%08X)\n",
               cpu->pc, cpu->pr, cpu->r[15], cpu->sr, sh4_read32(cpu, cpu->r[15]),
               cpu->r[0], cpu->r[1], cpu->r[2], cpu->r[3],
               cpu->r[4], cpu->r[5], cpu->r[6], cpu->r[7], cpu->r[14]);
        fflush(stdout);
    }
}

void loader_jump_indirect(SH4CPU *cpu) {
    loader_call_indirect(cpu);
}
"""


def main():
    recomp = os.path.join(ROOT, "dcrecomp", "tools", "static_recompile.py")
    with tempfile.TemporaryDirectory(prefix="loader_gen_") as td:
        gen = os.path.join(td, "gen")
        inc = os.path.join(td, "inc")
        os.makedirs(gen); os.makedirs(inc)
        print("recompiling 1ST_READ.BIN at 0x8C010000 ...")
        entries = os.path.join(ROOT, "analysis", "loader_entries.txt")
        cmd = [sys.executable, recomp,
               os.path.join(ROOT, "disc", "1ST_READ.BIN"),
               gen, inc, "--base", "0x8C010000"]
        if os.path.exists(entries):
            cmd += ["--entries", entries]
        subprocess.run(cmd, check=True)
        os.makedirs(SRC, exist_ok=True); os.makedirs(INC, exist_ok=True)
        # pc= in the comment (dcrecomp-0052) is the instruction's own address:
        # the folded load becomes a polling guest-memory read, so an interrupt
        # taken inside it must record that address rather than a stale pc.
        lit_rx = re.compile(
            r'cpu->r\[(\d+)\] = 0x([0-9A-Fa-f]{8})u; /\* @0x([0-9A-Fa-f]{8})(?: pc=0x([0-9A-Fa-f]{8}))? \*/')
        def _lit_sub(m):
            pre = ('cpu->pc = 0x%su; ' % m.group(4)) if m.group(4) else ''
            return '%scpu->r[%s] = sh4_read32(cpu, 0x%su); /* literal */' % (pre, m.group(1), m.group(3))
        for f in sorted(glob.glob(os.path.join(gen, "game_code_*.c"))):
            s = open(f).read()
            # The loader's SysQ runtime patches its own literal pool at run time
            # (0x8C043C68/0x8C043C6C hold the stack save slot and the SysQ stack
            # top). Reading literal-pool loads as constants from the image broke
            # the interrupt entry; read them from guest memory like the CPU does.
            s = lit_rx.sub(_lit_sub, s)
            s = s.replace('#include "game/game_functions.h"',
                          '#include "loader/loader_functions.h"')
            s = s.replace("sh4_call_indirect(", "loader_call_indirect(")
            s = s.replace("sh4_jump_indirect(", "loader_jump_indirect(")
            open(os.path.join(SRC, os.path.basename(f)), "w").write(s)
        h = open(os.path.join(inc, "game_functions.h")).read()
        h = h.replace("#ifndef GAME_FUNCTIONS_H", "#ifndef LOADER_FUNCTIONS_H")
        h = h.replace("#define GAME_FUNCTIONS_H", "#define LOADER_FUNCTIONS_H")
        h = h.replace("void sh4_call_indirect(SH4CPU *cpu);", "void loader_call_indirect(SH4CPU *cpu);")
        h = h.replace("void sh4_jump_indirect(SH4CPU *cpu);", "void loader_jump_indirect(SH4CPU *cpu);")
        open(os.path.join(INC, "loader_functions.h"), "w").write(h)
        d = open(os.path.join(gen, "dispatch_table.c")).read()
        a = d.index("static const FuncEntry func_table[] = {")
        b = d.index("};", a) + 2
        t_entries = [(int(m.group(1), 16), m.group(2)) for m in
                     re.finditer(r"\{\s*(0x[0-9A-Fa-f]+)u?,\s*(\w+)\s*\}", d[a:b])]
        # ginxfer stub (runtime-loaded chunk): recompiled at its fixed RAM base
        snig_h = ["/* Auto-generated - DO NOT EDIT */"]
        snig = extract_snig()
        snig_made = False
        if snig:
            sbin = os.path.join(td, "snig.bin")
            open(sbin, "wb").write(snig)
            sent = os.path.join(td, "snig_entries.txt")
            open(sent, "w").write(SNIG_ENTRY + "\n")
            sgen = os.path.join(td, "snig_gen"); sinc = os.path.join(td, "snig_inc")
            os.makedirs(sgen); os.makedirs(sinc)
            print("recompiling ginxfer stub (fad %d) at 0x%08X ..." % (SNIG_FAD, SNIG_BASE))
            subprocess.run([sys.executable, recomp, sbin, sgen, sinc,
                            "--base", "0x%08X" % SNIG_BASE, "--entries", sent], check=True)
            for f in sorted(glob.glob(os.path.join(sgen, "game_code_*.c"))):
                t = open(f).read()
                t = lit_rx.sub(_lit_sub, t)
                t = t.replace('#include "game/game_functions.h"',
                              '#include "loader/snig_functions.h"')
                t = t.replace("sh4_call_indirect(", "loader_call_indirect(")
                t = t.replace("sh4_jump_indirect(", "loader_jump_indirect(")
                open(os.path.join(SRC, "snig_" + os.path.basename(f)), "w").write(t)
            sh = open(os.path.join(sinc, "game_functions.h")).read()
            sh = sh.replace("#ifndef GAME_FUNCTIONS_H", "#ifndef SNIG_FUNCTIONS_H")
            sh = sh.replace("#define GAME_FUNCTIONS_H", "#define SNIG_FUNCTIONS_H")
            sh = sh.replace("void sh4_call_indirect(SH4CPU *cpu);",
                            "void loader_call_indirect(SH4CPU *cpu);")
            sh = sh.replace("void sh4_jump_indirect(SH4CPU *cpu);",
                            "void loader_jump_indirect(SH4CPU *cpu);")
            sh = sh.replace("/* Auto-generated SH-4 recompiled function declarations */", "")
            sh = sh.replace("#endif /* GAME_FUNCTIONS_H */", "#endif /* SNIG_FUNCTIONS_H */")
            snig_h.append(sh.strip())
            sd = open(os.path.join(sgen, "dispatch_table.c")).read()
            sa = sd.index("static const FuncEntry func_table[] = {")
            sb = sd.index("};", sa) + 2
            for m in re.finditer(r"\{\s*(0x[0-9A-Fa-f]+)u?,\s*(\w+)\s*\}",
                                 sd[sa:sb]):
                t_entries.append((int(m.group(1), 16), m.group(2)))
            snig_made = True
        open(os.path.join(INC, "snig_functions.h"), "w").write(
            "\n".join(snig_h) + "\n")
        t_entries = sorted(set(t_entries))
        body = ",\n".join("    { 0x%08Xu, %s }" % (ad, fn) for ad, fn in t_entries)
        table = ("static const LoaderFuncEntry loader_table[] = {\n"
                 + body + "\n};\n")
        out = PREAMBLE + table + SUFFIX.replace("@@SIZE@@", str(len(t_entries)))
        open(os.path.join(SRC, "loader_dispatch.c"), "w").write(out)
    subprocess.run([sys.executable, os.path.join(ROOT, "tools", "patch_rte.py"),
                    "src/loader/game_code_*.c"], cwd=ROOT, check=True)
    if snig_made and glob.glob(os.path.join(ROOT, "src/loader/snig_game_code_*.c")):
        subprocess.run([sys.executable, os.path.join(ROOT, "tools", "patch_rte.py"),
                        "src/loader/snig_game_code_*.c"], cwd=ROOT, check=True)
    print("loader tree rebuilt in", SRC)


if __name__ == "__main__":
    main()
