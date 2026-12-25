#define _GNU_SOURCE 1
/*
 * main.c - NCAA College Football 2K2 headless harness (dc-ncaa2k2, P4).
 *
 * Round 4 adds stall instrumentation only (no IRQ/VBlank injection):
 *   - the emulated CPU is a file-scope global (g_cpu) so signal handlers can
 *     read it; cpu.pc alone is stale between indirect branches, so every
 *     sample also grabs a native backtrace() of the host call stack.
 *   - a single setitimer(ITIMER_REAL) fires at 20 Hz (50 ms). The SIGALRM
 *     handler appends {pc, pr, r15, frames[12]} to a fixed static buffer and,
 *     once --max-seconds have elapsed, writes one report with write(2) and
 *     _exit(0)s. No malloc, no stdio inside the handler.
 *
 * Native frame addresses are resolved AFTER the run with
 *   addr2line -f -e build/nfl2k2 <addr>
 * (backtrace_symbols is not async-signal-safe, so we store raw addresses).
 */

#include <setjmp.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <unistd.h>
#include <sys/time.h>
#include <execinfo.h>

#include "recompiler/sh4_cpu.h"
#include "hal/dc_hardware.h"
#include "hal/dc_bios.h"
#include "hal/pvr2.h"
#include "platform/platform.h"
#include "game/game_functions.h"
#include "loader/loader_functions.h"

extern int g_boot_stage;

/* The game installs its own IRQ entry at VBR+0x600 as a trampoline built at
 * run time (the image is zeros there):
 *     mov.l r0,@(0,GBR) ; mov r1,r0 ; mov.l r0,@(4,GBR) ; mov r4,r0
 *     mov.l r0,@(8,GBR) ; mov.l @(..),r0 ; mov.l @(..),r4 ; jmp @r0
 *     mov.l @r4,r4
 * Statically recompiled code has no exception path, so the host reproduces
 * exactly those five data moves and then calls the dispatcher through the
 * generated table. Registered with sh4_set_irq_handler(). */
/* ---- rte: the guest's own interrupt return ------------------------------
 * The engine's exception stubs restore r0-r15/pr/SSR/SPC from the frame and
 * end in rte. Generated C has no frame for the resumed context, so the rte
 * longjmps here instead of falling through into whatever function follows:
 *  - r15 back where the interrupt caught it: the guest restored the frame it
 *    saved, so we only have to leave the IRQ shim (whose caller is the
 *    interrupted generated function) and tell the runtime not to overwrite it;
 *  - anything else is a thread switch: re-enter at the restored spc.
 */
static jmp_buf g_rte_env;          /* set in dc_guest_irq */
static jmp_buf g_main_env;         /* set in the run loop */
static volatile int g_in_irq_call = 0;
static volatile uint32_t g_irq_sp = 0;
static volatile uint32_t g_irq_pc = 0;      /* interrupted pc (spc at delivery) */
static volatile int g_rte_env_live = 0;    /* g_rte_env setjmp frame is on this host stack */
/* Deliveries whose ISR chain is still suspended in the guest: the task was
 * switched out inside the handler and its epilogue rte will run later. The
 * single g_irq_pc/g_irq_sp pair is overwritten by any new delivery, so the
 * suspended ones keep their own (interrupted pc, interrupted sp) records. */
struct pend_irq { uint32_t pc, sp; };
static struct pend_irq g_pend[16];
static int g_pend_n = 0;
static void pend_push(uint32_t pc, uint32_t sp)
{
    if (g_pend_n >= 16) {
        memmove(&g_pend[0], &g_pend[1], 15 * sizeof(g_pend[0]));
        g_pend_n = 15;
    }
    g_pend[g_pend_n].pc = pc;
    g_pend[g_pend_n].sp = sp;
    g_pend_n++;
}
static void pend_del(int i)
{
    if (i < 0 || i >= g_pend_n) return;
    memmove(&g_pend[i], &g_pend[i + 1], (size_t)(g_pend_n - i - 1) * sizeof(g_pend[0]));
    g_pend_n--;
}
static int pend_find(uint32_t pc, uint32_t sp)
{
    for (int i = g_pend_n - 1; i >= 0; i--)
        if (g_pend[i].pc == pc && g_pend[i].sp == sp) return i;
    return -1;
}
static uint32_t g_irq_sr = 0;      /* guest sr at interrupt delivery */
static int g_irq_level = 11;       /* IRL level of the delivered interrupt */
/* ---- interrupt-chain accounting (DCRECOMP_IRQLOG, always counted) --------
 * Every delivery must end in exactly one of these, or the chain was abandoned
 * and the guest's ISR epilogue (ldc.l @r15+,sr + rte) never ran. */
static unsigned long g_n_deliver;
static unsigned long g_n_rte_resume;    /* rte landed back on the interrupted sp */
static unsigned long g_n_rte_switch;    /* rte resumed a different context       */
static unsigned long g_n_abandon_ctx;   /* coroutine switch out of a chain       */
static unsigned long g_n_abandon_jmp;   /* tail-jump unwind out of a chain       */
static unsigned long g_n_open;          /* chains opened and not yet closed      */
static unsigned long g_n_chain_lines;
static unsigned long g_n_guard_hold;    /* chains suspended by a task switch */
static unsigned long g_n_raise4;        /* VBlank-OUT bits our shim raised */

static void chain_note(const char *how, SH4CPU *cpu)
{
    g_n_chain_lines++;
    if (g_n_chain_lines <= 3000) {
        printf("[CHAIN] %-11s del=%lu open=%lu sp=%08X irq_sp=%08X sr=%08X pc=%08X pr=%08X\n",
               how, g_n_deliver, g_n_open, cpu->r[15], g_irq_sp, cpu->sr, cpu->pc, cpu->pr);
        fflush(stdout);
    }
}
int ncaa_in_irq_call(void) { return g_in_irq_call; }

extern void sh4_irq_keep_registers(void);
extern void sh4_irq_abort(void);   /* leaves the IRQ shim without its epilogue */

static int bad_guest_pc(uint32_t a) {
    return a < 0x0C000000u || a >= 0x8D000000u;
}

void sh4_rte_exit(SH4CPU *cpu)
{
    if (bad_guest_pc(cpu->spc) && cpu->spc != 0) {
        printf("[BAD-RTE] spc=%08X ssr=%08X sp=%08X irq_sp=%08X r15=%08X pc=%08X pr=%08X irq=%d\n",
               cpu->spc, cpu->ssr, cpu->r[15], g_irq_sp, cpu->r[15], cpu->pc, cpu->pr, g_in_irq_call);
        printf("[BAD-RTE] stack:"); 
        for (int si = -8; si < 24; si++)
            printf(" %08X", sh4_read32(cpu, cpu->r[15] + si * 4));
        printf("\n"); fflush(stdout);
    }
    { static int n = 0;
      if (n < 40) { n++;   /* RTE2DBG */
          printf("[RTE] #%d sp=%08X irq_sp=%08X spc=%08X ssr=%08X pc=%08X pr=%08X irq=%d\n",
                 n, cpu->r[15], g_irq_sp, cpu->spc, cpu->ssr, cpu->pc, cpu->pr, g_in_irq_call);
          fflush(stdout); } }
    /* Hardware rte pops SPC/SSR and adds 8 to sp; the SysQ interrupt entry
     * (0x8C043AE8) leaves r15 at the pushed exception frame (sp-8) when it
     * returns to the interrupted context, so accept that too and fold it back. */
    if (g_in_irq_call && g_rte_env_live && cpu->spc == g_irq_pc &&
        (cpu->r[15] == g_irq_sp || cpu->r[15] + 8u == g_irq_sp)) {
        cpu->r[15] = g_irq_sp;
        pend_del(pend_find(g_irq_pc, g_irq_sp));
        g_n_rte_resume++;
        if (g_n_open) g_n_open--;
        chain_note("rte-resume", cpu);
        sh4_irq_keep_registers();
        longjmp(g_rte_env, 1);
    }
    /* The ISR epilogue rte can run long after its delivery: the task was
     * switched out inside the handler, other deliveries may have come and
     * gone since, and its setjmp target on the host stack is dead. Match the
     * suspended delivery by (spc, interrupted sp) and re-enter the
     * interrupted instruction through the run loop. */
    if ((!g_rte_env_live || !g_in_irq_call) && g_pend_n > 0) {
        int pi = -1;
        for (int i = g_pend_n - 1; i >= 0; i--)
            if (g_pend[i].pc == cpu->spc &&
                (cpu->r[15] == g_pend[i].sp || cpu->r[15] + 8u == g_pend[i].sp)) {
                pi = i;
                break;
            }
        if (pi >= 0) {
            cpu->r[15] = g_pend[pi].sp;
            pend_del(pi);
            if (g_in_irq_call) sh4_irq_abort();
            g_in_irq_call = 0;
            g_irq_sp = 0;
            g_rte_env_live = 0;
            g_n_rte_resume++;
            chain_note("rte-reenter", cpu);
            longjmp(g_main_env, 1);
        }
    }
    { const char *e = getenv("DCRECOMP_RTELOG");
      if (e && *e != '0') {
          printf("[RTE] thread switch -> spc=%08X sp=%08X irq=%d\n",
                 cpu->spc, cpu->r[15], g_in_irq_call);
          fflush(stdout);
      } }
    g_n_rte_switch++;
    g_rte_env_live = 0;
    if (g_in_irq_call && g_n_open) g_n_open--;
    chain_note("rte-switch", cpu);
    { static int irqguard = -1;
      if (irqguard < 0) irqguard = getenv("DCRECOMP_IRQGUARD") ? 1 : 0;
      if (irqguard && g_in_irq_call) {
          /* this rte is the suspended chain's epilogue (its `ldc.l @r15+,sr`
           * has already run), so the runtime may deliver again */
          sh4_irq_abort();
          g_in_irq_call = 0;
          g_irq_sp = 0;
          g_n_guard_hold = g_n_guard_hold ? g_n_guard_hold : 0;
      } else if (g_in_irq_call) {
          /* longjmp out of the handler's C frames (task switch): the runtime
           * sets its in-handler flag around g_irq_handler and only clears it
           * when the handler returns normally, so without this every later
           * interrupt is refused as reentrant and the guest stops getting
           * VBlanks the moment it first task-switches inside an ISR. */
          sh4_irq_abort();
          g_in_irq_call = 0;
          g_irq_sp = 0;
      } }
    longjmp(g_main_env, 1);
}

/* ---- coroutine switch: the engine's own save/restore pair ---------------
 * 0x0C03C818 saves the whole CPU context (r15, r14, pr, r13..r0, mach/macl/
 * gbr, fpscr/fpul, fr0-fr15) into a per-thread block and returns 0;
 * 0x0C03C7A0 restores such a block and ends in `rts`. On hardware that rts
 * never comes back to its caller - it resumes the saved (pr, sp) pair, i.e. it
 * IS longjmp. Generated C has no frame for the resumed context, and letting
 * the native chain unwind with the restored r15 makes every caller pop its
 * callee-saved registers off the *other* thread's stack: that is where the
 * frame walker's r8-r14 = 0x34343434 (0x34 paint in the 0x0C02BFC8 pool) came
 * from, and the call to 0x34343434 after it. So the restore's rts longjmps to
 * the run loop, which re-enters at the restored pr with r15/pr/flags loaded.
 */
/* One-shot dump of the thread-context pool: every per-thread block holds
 * [0]=sp, [8]=pr (the resume address), [4]=r14. DCRECOMP_CTXDUMP=<start>:<len>
 * writes it raw so the resume addresses can be collected in one run instead
 * of one per re-translation. */
static void ctx_dump_once(SH4CPU *cpu)
{
    static int done = 0;
    const char *e;
    if (done) return;
    done = 1;
    e = getenv("DCRECOMP_CTXDUMP");
    if (e) {
        uint32_t lo = (uint32_t)strtoul(e, NULL, 0);
        uint32_t len = 0x4000;
        char path[256];
        const char *c = strchr(e, ':');
        FILE *f;
        if (c) { len = (uint32_t)strtoul(c + 1, NULL, 0); snprintf(path, sizeof path, "logs/ctxdump.bin"); }
        else snprintf(path, sizeof path, "logs/ctxdump.bin");
        f = fopen(path, "wb");
        if (f) {
            for (uint32_t a = 0; a < len; a += 4) {
                uint32_t v = sh4_read32(cpu, lo + a);
                fwrite(&v, 4, 1, f);
            }
            fclose(f);
            printf("[CTX] dumped 0x%08X..0x%08X to %s\n", lo, lo + len, path);
            fflush(stdout);
        }
    }
}

/* ---- IMASK watch (DCRECOMP_SRWATCH) -----------------------------------
 * sr is a register, so no store trap can see the guest raise IMASK, and a
 * 20 Hz sample only reports the level it settled at. Every indirect call is
 * a cheap sampling point, and this engine's mask/unmask helpers are a
 * stc sr / or 0xF0 / ldc sr pair wrapped around a jsr (0x0C0354E0 is one),
 * so the transition is caught within an instruction or two of the write.
 * Counts both directions: a level that never comes back is "raises=N drop=0".
 */
void sh4_sr_watch(SH4CPU *cpu)
{
    static int on = -1;
    static uint32_t last;
    static unsigned raises, drops, shown, tbits;
    unsigned a, b;

    if (on < 0) { on = getenv("DCRECOMP_SRWATCH") ? 1 : 0; last = cpu->sr; }
    if (!on || cpu->sr == last) return;
    a = (last >> 4) & 0xFu;
    b = (cpu->sr >> 4) & 0xFu;
    if (a == b) {                       /* T-bit churn: counted, not printed */
        tbits++;
        last = cpu->sr;
        return;
    }
    if (b > a) raises++; else drops++;
    if (shown < 500) {
        shown++;
        printf("[SR] #%u %08X -> %08X  imask %2u -> %2u  call pc=%08X pr=%08X r15=%08X\n",
               shown, last, cpu->sr, a, b, cpu->pc, cpu->pr, cpu->r[15]);
        fflush(stdout);
    } else if (((raises + drops) % 2000u) == 0u) {
        printf("[SR] ... imask raises=%u drops=%u (now %u), t-only=%u\n",
               raises, drops, b, tbits);
        fflush(stdout);
    }
    last = cpu->sr;
}

void sh4_ctx_switch_exit(SH4CPU *cpu)
{
    static unsigned nsw = 0;
    static long dump_at = -1;
    nsw++;
    if (dump_at < 0) { const char *e = getenv("DCRECOMP_CTXDUMPAT");
                       dump_at = e ? (long)strtol(e, NULL, 0) : 1; }
    { static int n = 0;
      if (n < 24) { n++;
          printf("[CTX] coroutine switch -> resume pc=%08X sp=%08X r0=%08X sr=%08X irq=%d "
                 "buf=%08X val=%08X\n",
                 cpu->pr, cpu->r[15], cpu->r[0], cpu->sr, g_in_irq_call,
                 cpu->r[4], cpu->r[5]);
          fflush(stdout); } }
    { static int log = -1; if (log < 0) log = getenv("DCRECOMP_CTXLOG") ? 1 : 0;
      if (log) { printf("[CTXLOG] resume pc=%08X sp=%08X pr=%08X sr=%08X irq=%d buf=%08X val=%08X t=%llu\n",
                        cpu->pr, cpu->r[15], cpu->pr, cpu->sr, g_in_irq_call,
                        cpu->r[4], cpu->r[5],
                        (unsigned long long)platform_get_ticks_ms());
                 fflush(stdout); } }
    if ((long)nsw == dump_at) ctx_dump_once(cpu);
    /* If this switch was raised from the interrupt chain (the engine yields
     * with the IST handlers still live), the longjmp abandons the IRQ shim's
     * C frames without passing its epilogue: clear the shim state or later
     * interrupts are refused as reentrant and the guest stops getting VBlanks.
     * The handler's sr restore also sits on the far side of the rte this
     * abandons, and the engine masks to IMASK=15 on entry (0x0C22AD60 ->
     * 0x0C21B20C), so the task that resumes would inherit 15 for ever: the
     * level never comes back down, vblank stops being deliverable, and every
     * scheduler thread spins in its >20-state yield loop. Put the delivery
     * IMASK back, as the interrupted context's sr would have had. */
    if (g_in_irq_call) {
        static int irqguard = -1;
        if (irqguard < 0) irqguard = getenv("DCRECOMP_IRQGUARD") ? 1 : 0;
        if (irqguard) {
            /* The engine runs its frame work inside the VBlank ISR and switches
             * tasks from there, so the chain is suspended, not dead: keep the
             * runtime's in-handler flag (later deliveries are refused) and let
             * the guest's own `ldc.l @r15+,sr` + rte close it and restore IMASK. */
            g_n_guard_hold++;
            chain_note("irq-guard", cpu);
            /* Keep the chain open but still reinstate the delivery IMASK, so the
             * guard is tested in isolation from the "IMASK stuck at 15" effect. */
            { static int nosrfix = -1;
              if (nosrfix < 0) nosrfix = getenv("DCRECOMP_SRFIX") ? 0 : 1;
              if (!nosrfix) {
                      uint32_t m = g_irq_sr & 0xF0u;
                      static int levfix = -1;
                      if (levfix < 0) levfix = getenv("DCRECOMP_NO_IRQLEVFIX") ? 0 : 1;
                      if (levfix && ((uint32_t)g_irq_level << 4) > m)
                          m = ((uint32_t)g_irq_level > 15u ? 15u : (uint32_t)g_irq_level) << 4;
                      cpu->sr = (cpu->sr & ~0xF0u) | m;
                  } }
            cpu->pc = cpu->pr;
            g_rte_env_live = 0;
            longjmp(g_main_env, 1);
        }
        g_n_abandon_ctx++;
        if (g_n_open) g_n_open--;
        chain_note("ctx-abandon", cpu);
        /* DCRECOMP_NOSRFIX=1 disables the restore for A/B: with it, a pending
         * VBlank is delivered the instant the task resumes, so the task is
         * preempted before it reaches its own setjmp and the dispatcher
         * restarts it from its entry every frame. */
        static int nosrfix = -1;
        if (nosrfix < 0) nosrfix = getenv("DCRECOMP_SRFIX") ? 0 : 1;
        if (!nosrfix) {
                uint32_t m = g_irq_sr & 0xF0u;
                static int levfix = -1;
                if (levfix < 0) levfix = getenv("DCRECOMP_NO_IRQLEVFIX") ? 0 : 1;
                if (levfix && ((uint32_t)g_irq_level << 4) > m)
                    m = ((uint32_t)g_irq_level > 15u ? 15u : (uint32_t)g_irq_level) << 4;
                cpu->sr = (cpu->sr & ~0xF0u) | m;
            }
        sh4_irq_abort();
        g_in_irq_call = 0;
        g_irq_sp = 0;
    }
    if (bad_guest_pc(cpu->pr)) {
        printf("[BAD-CTX] pr=%08X r15=%08X r4=%08X r5=%08X\n", cpu->pr, cpu->r[15], cpu->r[4], cpu->r[5]);
        fflush(stdout);
    }
    cpu->pc = cpu->pr;      /* the run loop re-enters through the dispatch */
    g_rte_env_live = 0;
    longjmp(g_main_env, 1);
}

/* ---- tail-jump trampoline ---------------------------------------------
 * The generator turns `jmp @Rn`/`braf` into a nested C call, so a guest loop
 * built from braf -> bra -> braf nests one native frame per iteration while
 * the guest stack does not move (r15 stays put). This engine's 0x0C0359xx
 * thread shims are exactly that shape, and the chain ran the host stack into
 * its guard page: si_addr lands on 0x7ffd..., guest r15 constant.
 * sh4_jump_indirect() bounds the chain: past the depth limit it unwinds here
 * and the run loop re-dispatches at the jump target, which is what hardware
 * does anyway (a jmp abandons the current position). Below the limit jumps
 * stay nested so ordinary vtables keep their normal return path.
 */
void sh4_jump_exit(SH4CPU *cpu)
{
    { static int n = 0;
      if (n < 12) { n++;
          printf("[JMP] unwound tail chain -> pc=%08X r15=%08X irq=%d\n",
                 cpu->pc, cpu->r[15], g_in_irq_call);
          fflush(stdout); } }
    if (g_in_irq_call) {
        g_n_abandon_jmp++;
        if (g_n_open) g_n_open--;
        chain_note("jmp-abandon", cpu);
        sh4_irq_abort();
        g_in_irq_call = 0;
        g_irq_sp = 0;
    }
    g_rte_env_live = 0;
    longjmp(g_main_env, 1);   /* cpu->pc already holds the jump target */
}

static DCHardware *g_hwdbg;

static void dc_guest_irq(SH4CPU *cpu)
{
    uint32_t stub   = cpu->vbr + 0x600u;
    uint32_t target = sh4_read32(cpu, stub + 0x14u);   /* literal after jmp @r0 */
    uint32_t argp   = sh4_read32(cpu, stub + 0x18u);   /* 0xFF000028 = INTEVT */
    /* The stub loads r4 with that address and then, in the jmp delay slot,
     * does mov.l @r4,r4 - a second dereference that yields the event code.
     * Loader stage has no such trampoline (the BIOS entry is ours), so read
     * nothing there and let the INTEVT fallback below derive the code. */
    uint32_t arg    = g_boot_stage ? 0u : sh4_read32(cpu, sh4_read32(cpu, argp));
    if (arg == 0) {
        /* INTEVT (0xFF000028) is not modelled by the runtime; derive the code
         * from the level the interrupt was routed to:
         * INTEVT = 0x200 + IRL*0x20  (9 -> 0x320, 11 -> 0x360, 13 -> 0x3A0). */
        uint32_t ist = dc_hw_get_istnrm(g_hwdbg);
        int level = 11;
        if (g_boot_stage) {
            /* Loader stage: 1ST_READ.BIN routes its normal interrupts through
             * the SB mask registers and installs a handler per level in
             * VBR+0x200+level*4 (its ISR indexes (INTEVT-0x200)>>3).
             * 0x8C028F20 puts the NRM handler (0x8C034C90, which acks
             * VBlank bit 3 and retires CH2-DMA bit 19) in the level-9 slot
             * VBR+0x224 and sets mask 0x2807EC in 0xA05F6930; the level-11
             * demuxer at VBR+0x22C masks ISTNRM with 0xA05F6920. So in this
             * SDK 0xA05F6930 (SB_IML6NRM name) is the IRL 9 route and
             * 0xA05F6910 the IRL 13 one - the opposite pairing to the PVR
             * register scheme the game stage below uses. */
            if (ist & dc_hw_read32(g_hwdbg, 0x005F6910)) level = 13;
            else if (ist & dc_hw_read32(g_hwdbg, 0x005F6920)) level = 11;
            else if (ist & dc_hw_read32(g_hwdbg, 0x005F6930)) level = 9;
        } else {
            if (ist & dc_hw_read32(g_hwdbg, 0x005F80C8)) level = 13;
            else if (ist & dc_hw_read32(g_hwdbg, 0x005F80CC)) level = 11;
            else if (ist & dc_hw_read32(g_hwdbg, 0x005F80C0)) level = 9;
        }
        arg = 0x200u + (uint32_t)level * 0x20u;
    }
    { const char *e = getenv("DCEV");
      if (e) arg = (uint32_t)strtoul(e, NULL, 0); }
    if (arg >= 0x200u && arg < 0x4E0u)
        g_irq_level = (int)((arg - 0x200u) >> 5);
    /* Loader stage: real hardware exception entry. The loader copied its own
     * exception stubs into the BIOS page (0x0C000100 / 0x400 / 0x600); the
     * interrupt stub reads INTEVT (0xFF000028) and runs the loader ISR, which
     * ends in rte. */
    if (g_boot_stage) {
        target = cpu->vbr + 0x600u;
        sh4_intevt_value = arg;
        /* The loader copies its interrupt stub into the BIOS page and patches
         * the jump literal at stub+0x30 to its runtime entry (SysQ 0x8C043AE8);
         * the port's low-page alias executes the *template* at 0x8C043968,
         * whose literal still points at the bare ISR 0x8C04399C. Honour the
         * live literal when it differs: the stub itself only stores INTEVT in
         * [0x8C043C70] and jumps (r0/r1 come back unchanged). */
        uint32_t live = sh4_read32(cpu, target + 0x30u);
        uint32_t sysq_stack = sh4_read32(cpu, 0x8C043C6Cu);
        if (sysq_stack != 0 && live >= 0x8C010000u && live < 0x8D000000u && live != 0x8C04399Cu) {
            sh4_write32(cpu, 0x8C043C70u, sh4_intevt_value);
            target = live;
        }
    }

    { static int dl = -1;
      if (dl < 0) dl = getenv("DCRECOMP_DUMPLOW") ? 1 : 0;
      if (dl == 1) { dl = 2; FILE *f = fopen("/tmp/p226/lowram.bin", "wb");
          if (f) { for (uint32_t a = 0; a < 0x1000; a += 4) {
              uint32_t v = sh4_read32(cpu, 0x0C000000u + a); fwrite(&v, 4, 1, f); }
              fclose(f); printf("[IRQ] dumped 0x0C000000..0x0C001000\n"); } } }
    { static int n = 0;
      if (n < 8) { n++;
          uint32_t idx = (arg >> 5) & 0x7Fu;
          printf("[IRQ] delivery #%d stub=%08x ev=%08x idx=%02x handler=%08x gbr=%08x r15=%08x\n",
                 n, target, arg, idx,
                 sh4_read32(cpu, cpu->vbr + 0x200u + idx * 4u),
                 cpu->gbr, cpu->r[15]);
          fflush(stdout); } }

    /* the trampoline spills r0/r1/r4 into the GBR block first */
    if (!g_boot_stage) {
        sh4_write32(cpu, cpu->gbr + 0u, cpu->r[0]);
        sh4_write32(cpu, cpu->gbr + 4u, cpu->r[1]);
        sh4_write32(cpu, cpu->gbr + 8u, cpu->r[4]);
    }
    /* VBlank-OUT (ISTNRM bit 4) is what the game's main loop counts: the
     * handler at 0x0C21D120 bumps the frame field r9+32 only on that bit.
     * The HAL raises only VBlank-IN (bit 3) in dc_pvr_wait_vblank, so raise
     * bit 4 here alongside the pending bit 3. */
    if (dc_hw_get_istnrm(g_hwdbg) & 0x08u) { dc_hw_raise_istnrm(4); g_n_raise4++; }
    /* Hardware exception entry: SSR/SPC hold the interrupted sr/pc, and the
     * game's stub saves them (stc.l) and restores them (ldc.l) around the
     * handler. The interrupt is delivered as a C call, so the rte at the end
     * of that stub longjmps back here and we simply return - the interrupted
     * generated function carries on after its memory access. */
    cpu->ssr = cpu->sr;
    cpu->spc = cpu->pc;
    g_irq_pc = cpu->pc;
    if (g_boot_stage) cpu->sr |= 0x10000000u;   /* BL=1 on exception entry */
    g_irq_sp = cpu->r[15];
    g_irq_sr = cpu->sr;
    g_in_irq_call = 1;
    g_n_deliver++;
    g_n_open++;
    if (g_n_deliver <= 3000) {
        printf("[CHAIN] deliver     #%lu ev=%08X sr=%08X sp=%08X pc=%08X handler=%08X"
               " PENDDBG nrm=%08X ext=%08X\n",
               g_n_deliver, arg, cpu->sr, cpu->r[15], cpu->pc,
               sh4_read32(cpu, cpu->vbr + 0x200u + (((arg >> 5) & 0x7Fu) * 4u)),
               dc_hw_get_istnrm(g_hwdbg), dc_hw_get_istext(g_hwdbg));
        fflush(stdout);
    }
    pend_push(g_irq_pc, g_irq_sp);
    g_rte_env_live = 1;
    if (setjmp(g_rte_env) == 0) {
        if (!g_boot_stage) cpu->r[4] = arg;   /* MAIN trampoline takes the code in r4 */
        /* Hardware exception entry pushes SSR then SPC on the guest stack. The
         * loader's SysQ interrupt entry (0x8C043AE8) uses those two slots as
         * scratch and restores sp from [0x8C043C68]; without the push its sp
         * arithmetic is 8 bytes off and the rte misclassifies as a switch. */
        if (g_boot_stage) {
            cpu->r[15] -= 4; sh4_write32(cpu, cpu->r[15], cpu->ssr);
            cpu->r[15] -= 4; sh4_write32(cpu, cpu->r[15], cpu->spc);
            /* the low-RAM stub we skip also does mov.l r1,@-r15 before the jmp */
            cpu->r[15] -= 4; sh4_write32(cpu, cpu->r[15], cpu->r[1]);
            sh4_write32(cpu, 0x0C00062Cu, cpu->r[0]);
        }
        /* Hardware does not touch pr on exception entry: SSR/SPC carry sr/pc
         * and the handler stub saves pr itself (sts.l pr,@-r15). Overwriting
         * it with a 0xFFFFFFF0 sentinel lost the interrupted function's return
         * address, so when the stub's rte resumed that function (0x0C230840,
         * the GD-ROM driver) its rts jumped to the sentinel. Keep pr. */
        cpu->pc = target;
        if (g_boot_stage) loader_call_indirect(cpu); else sh4_call_indirect(cpu);
    }
    g_in_irq_call = 0;
    g_rte_env_live = 0;
    pend_del(pend_find(g_irq_pc, g_irq_sp));
}

#define DEFAULT_BINARY      "disc/MAIN.BIN"
#define DEFAULT_MAX_SECONDS 10u

#define RAM_SIZE    (16u * 1024u * 1024u) /* 16 MB, as on the Dreamcast */
#define LOAD_OFFSET 0x00010000u           /* cpu.ram offset for 0x0C010000 */
#define ENTRY_PC    0x0C010000u           /* MAIN.BIN load base == entry   */

/* generated dispatch_table.c keeps the last 256 indirect-call targets */
extern void dcrecomp_dump_calltrace(int count);

#define SAMPLE_HZ   20      /* 20 Hz sampler                               */
#define FRAME_DEPTH  48     /* native backtrace depth                      */
#define MAX_SAMPLES  8192   /* fixed sample buffer, no allocation          */

static SH4CPU g_cpu;                        /* guest state, seen by handler */

static volatile sig_atomic_t g_nsamples = 0;
static int g_max_ticks = SAMPLE_HZ * (int)DEFAULT_MAX_SECONDS;

struct sample {
    uint32_t  pc;
    uint32_t  pr;
    uint32_t  r15;
    uintptr_t frames[FRAME_DEPTH];
    int       nframes;
};
static struct sample g_samples[MAX_SAMPLES];

/* ---- report formatting: build into a static buffer, emit with write(2) ---- */
static char g_rep[16384];
static int  g_rlen;

static void rep_reset(void) { g_rlen = 0; g_rep[0] = 0; }

static void rep_puts(const char *s)
{
    while (*s) {
        if (g_rlen >= (int)sizeof(g_rep) - 1) return;
        g_rep[g_rlen++] = *s++;
    }
    g_rep[g_rlen] = 0;
}

static void rep_u64(uint64_t v)
{
    char tmp[24], out[24];
    int n = 0, m = 0;
    if (v == 0) { rep_puts("0"); return; }
    while (v) { tmp[n++] = (char)('0' + (v % 10)); v /= 10; }
    while (n) out[m++] = tmp[--n];
    out[m] = 0;
    rep_puts(out);
}

static void rep_hex(uint64_t v, int digits)
{
    static const char H[] = "0123456789abcdef";
    char tmp[24];
    int n = 0;
    uint64_t t = v;
    if (t == 0) tmp[n++] = '0';
    while (t) { tmp[n++] = H[t & 15]; t >>= 4; }
    int pad = digits - n; if (pad < 0) pad = 0;
    rep_puts("0x");
    for (int i = 0; i < pad; i++)
        if (g_rlen < (int)sizeof(g_rep) - 1) g_rep[g_rlen++] = '0';
    if (g_rlen < (int)sizeof(g_rep)) g_rep[g_rlen] = 0;
    while (n)
        if (g_rlen < (int)sizeof(g_rep) - 1) g_rep[g_rlen++] = tmp[--n];
    if (g_rlen < (int)sizeof(g_rep)) g_rep[g_rlen] = 0;
}

static void rep_pct(uint64_t c, uint64_t t)
{
    uint64_t x = t ? (c * 10000ULL) / t : 0;   /* percent * 100 */
    rep_u64(x / 100);
    rep_puts(".");
    uint64_t f = x % 100;
    if (f < 10) rep_puts("0");
    rep_u64(f);
    rep_puts("%");
}

struct addr_count { uint64_t addr; int count; };
#define MAX_DISTINCT 512

/* A guest jump into garbage turns into a host fault. Report it like the
 * sampler does - guest pc/pr/r15/sr plus raw native frames for addr2line - and
 * exit, instead of dying with a bare "Segmentation fault". */
static void report_and_exit(void);

static void on_fault(int sig, siginfo_t *si, void *uc)
{
    static const char *names[] = { "", "SIGHUP", "SIGINT", "SIGQUIT", "SIGILL",
                                   "SIGTRAP", "SIGABRT", "SIGBUS", "SIGFPE",
                                   "", "SIGUSR1", "SIGSEGV" };
    char buf[512];
    int n;
    /* The report buffer is only flushed at the end, so a fault inside
     * backtrace() - unwinding a stack the guest has already switched under -
     * used to print nothing at all. Write this one straight to the log. */
    n = snprintf(buf, sizeof buf,
                 "=== CRASH: host fault (%s) while running guest code ===\n"
                 "si_addr=0x%08lX guest pc=%08X pr=%08X r15=%08X sr=%08X gbr=%08X\n",
                 sig >= 0 && sig <= 11 ? names[sig] : "signal",
                 (unsigned long)(si ? (uintptr_t)si->si_addr : 0ul),
                 g_cpu.pc, g_cpu.pr, g_cpu.r[15], g_cpu.sr, g_cpu.gbr);
    if (n > 0) { ssize_t w = write(1, buf, (size_t)n); (void)w; }
    void *bt[48];
    int k = backtrace(bt, 48);
    backtrace_symbols_fd(bt, k, 2);
    _exit(70);
}

static void report_and_exit(void)
{
    /* DCRECOMP_DUMPEND=<addr>[:<len>[:<path>]]: dump guest RAM when the
     * run ends (max-seconds timer), so a late state can be inspected
     * without guessing a coroutine-switch count. */
    { const char *e = getenv("DCRECOMP_DUMPEND");
      if (e) {
          uint32_t lo = (uint32_t)strtoul(e, NULL, 0);
          uint32_t len = 0x1000000u;
          char path[256] = "logs/enddump.bin";
          const char *c = strchr(e, ':');
          const char *c2 = c ? strchr(c + 1, ':') : NULL;
          FILE *f;
          if (c) len = (uint32_t)strtoul(c + 1, NULL, 0);
          if (c2) snprintf(path, sizeof path, "%s", c2 + 1);
          f = fopen(path, "wb");
          if (f) {
              uint32_t off = lo & g_cpu.ram_mask;
              if (len > (uint32_t)(g_cpu.ram_mask + 1u) - off)
                  len = (uint32_t)(g_cpu.ram_mask + 1u) - off;
              fwrite(g_cpu.ram + off, 1, len, f);
              fclose(f);
              printf("[DUMPEND] 0x%08X..0x%08X -> %s\n", lo, lo + len, path);
              fflush(stdout);
          }
      } }
    rep_reset();
    rep_puts("=== stall sample report (20 Hz setitimer) ===\n");
    rep_puts("total samples: ");
    rep_u64((uint64_t)g_nsamples);
    rep_puts("\n");

    if (g_nsamples > 0) {
        struct sample *s = &g_samples[g_nsamples - 1];
        rep_puts("last sample: pc="); rep_hex(s->pc, 8);
        rep_puts(" pr=");             rep_hex(s->pr, 8);
        rep_puts(" r15=");            rep_hex(s->r15, 8);
        rep_puts(" sr=");             rep_hex(g_cpu.sr, 8);
        rep_puts("\n");
    }

    /* top 10 sampled pc */
    rep_puts("-- top 10 sampled pc (count, pct) --\n");
    struct addr_count d[MAX_DISTINCT]; int nd = 0;
    for (int i = 0; i < g_nsamples; i++) {
        uint64_t a = g_samples[i].pc;
        int f = -1;
        for (int j = 0; j < nd; j++) if (d[j].addr == a) { f = j; break; }
        if (f < 0) { if (nd < MAX_DISTINCT) { d[nd].addr = a; d[nd].count = 1; nd++; } }
        else d[f].count++;
    }
    for (int k = 0; k < 10 && k < nd; k++) {
        int b = k;
        for (int j = k + 1; j < nd; j++) if (d[j].count > d[b].count) b = j;
        struct addr_count t = d[k]; d[k] = d[b]; d[b] = t;
        rep_puts("pc="); rep_hex(d[k].addr, 8);
        rep_puts(" count="); rep_u64((uint64_t)d[k].count);
        rep_puts(" ("); rep_pct((uint64_t)d[k].count, (uint64_t)g_nsamples); rep_puts(")\n");
    }

    /* top 5 frames[1] - the enclosing generated function */
    rep_puts("-- top 5 frames[1] (enclosing generated fn) --\n");
    struct addr_count f1[MAX_DISTINCT]; int nf = 0;
    for (int i = 0; i < g_nsamples; i++) {
        if (g_samples[i].nframes < 2) continue;
        uint64_t a = (uint64_t)g_samples[i].frames[1];
        int f = -1;
        for (int j = 0; j < nf; j++) if (f1[j].addr == a) { f = j; break; }
        if (f < 0) { if (nf < MAX_DISTINCT) { f1[nf].addr = a; f1[nf].count = 1; nf++; } }
        else f1[f].count++;
    }
    for (int k = 0; k < 5 && k < nf; k++) {
        int b = k;
        for (int j = k + 1; j < nf; j++) if (f1[j].count > f1[b].count) b = j;
        struct addr_count t = f1[k]; f1[k] = f1[b]; f1[b] = t;
        rep_hex(f1[k].addr, 16);
        rep_puts(" count="); rep_u64((uint64_t)f1[k].count); rep_puts("\n");
    }

    /* one full representative backtrace for the top pc (diagnostic) */
    if (nd > 0) {
        uint64_t top = d[0].addr;
        for (int i = 0; i < g_nsamples; i++) {
            if (g_samples[i].pc == top) {
                rep_puts("-- representative backtrace for top pc --\n");
                for (int f = 0; f < g_samples[i].nframes && f < FRAME_DEPTH; f++) {
                    rep_puts(" frame[");
                    rep_u64((uint64_t)f);
                    rep_puts("]=");
                    rep_hex((uint64_t)g_samples[i].frames[f], 16);
                    rep_puts("\n");
                }
                break;
            }
        }
    }

    /* last 16 samples as pc pr frames[0] */
    int start = (g_nsamples > 16) ? g_nsamples - 16 : 0;
    rep_puts("-- last 16 samples (pc pr frames[0]) --\n");
    for (int i = start; i < g_nsamples; i++) {
        struct sample *s = &g_samples[i];
        rep_puts("pc="); rep_hex(s->pc, 8);
        rep_puts(" pr="); rep_hex(s->pr, 8);
        rep_puts(" f0=");
        if (s->nframes > 0) rep_hex((uint64_t)s->frames[0], 16);
        else rep_puts("(none)");
        rep_puts("\n");
    }

    printf("[CHAIN] ==== deliveries=%lu rte_resume=%lu rte_switch=%lu abandon_ctx=%lu "
           "abandon_jmp=%lu open=%lu ====\n",
           g_n_deliver, g_n_rte_resume, g_n_rte_switch, g_n_abandon_ctx,
           g_n_abandon_jmp, g_n_open);
    printf("[CHAIN] guard_hold=%lu raise4=%lu\n", g_n_guard_hold, g_n_raise4);
    printf("[CHAIN] closed=%lu abandoned=%lu\n",
           g_n_rte_resume + g_n_rte_switch, g_n_abandon_ctx + g_n_abandon_jmp);
    printf("[DIAG] vbr=%08x sr=%08x pc=%08x gbr=%08x r15=%08x\n", g_cpu.vbr, g_cpu.sr, g_cpu.pc, g_cpu.gbr, g_cpu.r[15]);
    printf("[DIAG] istnrm=%08x istext=%08x iml6nrm=%08x iml4nrm=%08x iml2nrm=%08x\n",
           dc_hw_get_istnrm(g_hwdbg),
           dc_hw_get_istext(g_hwdbg),
           dc_hw_read32(g_hwdbg, 0x005F80C8), dc_hw_read32(g_hwdbg, 0x005F80CC),
           dc_hw_read32(g_hwdbg, 0x005F80C0));
    printf("[DIAG] word@0x0C8822E8=%08x word@0x0C8822E4=%08x\n",
           sh4_read32(&g_cpu, 0x0C8822E8u), sh4_read32(&g_cpu, 0x0C8822E4u));
    printf("[DIAG] timer: tmu=");
    for (int i = 0; i < 10; i++) printf(" %08x", g_cpu.tmu_regs[i]);
    printf("\n[DIAG] time globals: 0C741CD8=%08x 0C85F578=%08x 0C807478=%08x\n",
           sh4_read32(&g_cpu, 0x0C741CD8u), sh4_read32(&g_cpu, 0x0C85F578u),
           sh4_read32(&g_cpu, 0x0C807478u));
    printf("[DIAG] time obj 0C8844C0:");
    for (int i = 0; i < 8; i++) printf(" %08x", sh4_read32(&g_cpu, 0x0C8844C0u + (uint32_t)i * 4u));
    printf("\n");
    printf("[DIAG] tmu live read: TCNT0=%08x TCNT1=%08x TCNT2=%08x now_ms=%llu\n",
           sh4_read32(&g_cpu, 0xFFD8000Cu), sh4_read32(&g_cpu, 0xFFD80018u),
           sh4_read32(&g_cpu, 0xFFD80024u), (unsigned long long)platform_get_ticks_ms());
    for (int k = 0; k < 2; k++) {
        uint32_t a = k ? 0x0C935EA0u : 0x0C88E2C0u;
        printf("[DIAG] dma buf %08x:", a);
        for (int i = 0; i < 16; i++) printf(" %08x", sh4_read32(&g_cpu, a + (uint32_t)i * 4u));
        printf("\n");
    }
    printf("[DIAG] words at vbr+0x600:");
    for (int i = 0; i < 12; i++) printf(" %04x", sh4_read16(&g_cpu, g_cpu.vbr + 0x600 + i * 2));
    { printf("[DIAG] ist handlers @0x0C862648 (i<128 ISTNRM, 128.. ISTEXT, 256.. ISTERR):");
      for (int i = 0; i < 384; i++) { uint32_t v = sh4_read32(&g_cpu, 0x0C862648u + (uint32_t)i * 4u);
        if (v) printf(" [%03d]=%08x", i, v); }
      printf("\n[DIAG] drv state 0x0C862EE8: f44=%08x f98=%08x e44=%08x f40=%08x\n",
             sh4_read32(&g_cpu, 0x0C862F44u), sh4_read32(&g_cpu, 0x0C862F98u),
             sh4_read32(&g_cpu, 0x0C862F2Cu), sh4_read32(&g_cpu, 0x0C862F40u)); }
    printf("[DIAG] vbr+0x200 handler table:");
    for (int i = 0; i < 128; i++) {
        uint32_t v = sh4_read32(&g_cpu, g_cpu.vbr + 0x200u + (uint32_t)i * 4u);
        if (v) printf(" [%02x]=%08x", i, v);
    }
    printf("\n");
    printf("[DIAG] 0x8C0010F0:");
    for (int i = 0; i < 12; i++) printf(" %08x", sh4_read32(&g_cpu, 0x8C0010F0u + (uint32_t)i * 4u));
    printf("\n");
    printf("\n[DIAG] lowpage 0x8C000000:");
    for (int i = 0; i < 20; i++) printf(" %04x", sh4_read16(&g_cpu, 0x8C000000u + i * 2));
    printf("\n[DIAG] words at 0x8C000600:");
    for (int i = 0; i < 12; i++) printf(" %04x", sh4_read16(&g_cpu, 0x8C000600 + i * 2));
    /* CBDBG: the 32-entry callback table the frame dispatcher walks at
     * 0x0C02F2A0 (r9 = literal 0x0C02BB10, r8 = 32). Print it twice - once
     * through the guest (MMU + alias) and once straight out of RAM at the
     * physical address - then say which UTLB entry, if any, remaps the page.
     * If guest != physical, the table is fine and the read is misdirected. */
    printf("[CBDBG] table via guest read32 @0x0C02BB10:");
    for (int i = 0; i < 32; i++) printf(" %08x", sh4_read32(&g_cpu, 0x0C02BB10u + (uint32_t)i * 4u));
    printf("\n[CBDBG] table via raw RAM  @0x0C02BB10:");
    for (int i = 0; i < 32; i++)
        printf(" %08x", *(uint32_t *)(g_cpu.ram + ((0x0C02BB10u + (uint32_t)i * 4u) & g_cpu.ram_mask)));
    printf("\n[CBDBG] mmucr=%08x at=%d\n", g_cpu.mmucr, g_cpu.mmucr & 1);
    { uint32_t probe = 0x0C02BB10u;
      printf("[CBDBG] utlb valid entries (V=1):");
      for (int i = 0; i < 64; i++) {
          uint32_t a = g_cpu.utlb_addr[i];
          if (!(a & 0x100)) continue;
          uint32_t d = g_cpu.utlb_data1[i];
          int sz = ((d >> 6) & 2) | ((d >> 4) & 1);
          uint32_t mask = (sz == 0) ? 0xFFFFFC00u : (sz == 1) ? 0xFFFFF000u
                        : (sz == 2) ? 0xFFFF0000u : 0xFFF00000u;
          int hit = ((probe & mask) == (a & mask));
          printf(" [%02d]vpn=%08x sz=%d ppn=%08x%s", i, a & mask, sz, d & 0x1FFFFC00u,
                 hit ? " <<MATCH" : "");
      }
      printf("\n"); }
    /* RTE2DBG: where does the 0x34343434 pattern in r8-r14 come from? */
    { int hits = 0;
      printf("[CBDBG] RAM scan for 0x34343434:");
      for (uint32_t off = 0; off + 4 <= 16u * 1024u * 1024u && hits < 20; off += 4) {
          if (*(uint32_t *)(g_cpu.ram + off) == 0x34343434u) {
              printf(" %08X", 0x0C000000u + off); hits++;
          }
      }
      printf("\n[CBDBG] raw 0x0C02C000:");
      for (int i = 0; i < 16; i++)
          printf(" %08x", *(uint32_t *)(g_cpu.ram + ((0x0C02C000u + (uint32_t)i * 4u) & g_cpu.ram_mask)));
      printf("\n"); }
    printf("\n[DIAG] vectors 0x8C000620..0x8C000660:");
    for (int i = 0; i < 16; i++) printf(" %08x", sh4_read32(&g_cpu, 0x8C000620 + i * 4));
    printf("\n");
    fflush(stdout);
    dcrecomp_dump_calltrace(64);
    fflush(stdout);
    if (g_rlen > 0) {
        ssize_t w = write(STDOUT_FILENO, g_rep, (size_t)g_rlen);
        (void)w;
    }
    _exit(0);
}

static void on_timer(int sig)
{
    (void)sig;
    /* DCRECOMP_POKE="sec:addr:val[;sec:addr:val...]": write guest RAM once
     * at a sim time (sampler clock), for A/B experiments on game state. */
    { static int pokeload = -1;
      static struct { double t; uint32_t addr, val; int done; } pk[160];
      static int npk = 0;
      if (pokeload < 0) {
          const char *e = getenv("DCRECOMP_POKE");
          pokeload = 1;
          if (e) while (*e && npk < 160) {
              char *end = NULL;
              pk[npk].t = strtod(e, &end);
              if (!end || *end != ':') break;
              e = end + 1;
              pk[npk].addr = (uint32_t)strtoul(e, &end, 0);
              if (!end || *end != ':') break;
              e = end + 1;
              pk[npk].val = (uint32_t)strtoul(e, &end, 0);
              if (!end) break;
              e = end;
              pk[npk].done = 0; npk++;
              if (*e == ';') e++;
          }
      }
      for (int i = 0; i < npk; i++) {
          if (!pk[i].done && (double)g_nsamples / (double)SAMPLE_HZ >= pk[i].t) {
              *(uint32_t *)(g_cpu.ram + (pk[i].addr & g_cpu.ram_mask)) = pk[i].val;
              pk[i].done = 1;
              printf("[POKE] t=%.2fs 0x%08X = 0x%08X\n", (double)g_nsamples / (double)SAMPLE_HZ, pk[i].addr, pk[i].val);
              fflush(stdout);
          }
      } }
    if (g_nsamples < MAX_SAMPLES) {
        struct sample *s = &g_samples[g_nsamples];
        s->pc  = g_cpu.pc;
        s->pr  = g_cpu.pr;
        s->r15 = g_cpu.r[15];
        s->nframes = backtrace((void **)s->frames, FRAME_DEPTH);
        g_nsamples++;
    }
    /* DCRECOMP_SAMPLE="addr,addr,...": 1 Hz readout of guest words. */
    { static int nsa = -1; static uint32_t sa[16];
      if (nsa < 0) {
          nsa = 0;
          const char *e = getenv("DCRECOMP_SAMPLE");
          if (e) while (*e && nsa < 16) {
              char *end = NULL;
              uint32_t v = (uint32_t)strtoul(e, &end, 0);
              if (end == e) break;
              sa[nsa++] = v;
              e = end;
              if (*e == ',') e++;
          }
      }
      if (nsa > 0 && g_nsamples > 0 && (g_nsamples % SAMPLE_HZ) == 0) {
          char buf[512]; int n = snprintf(buf, sizeof buf, "[SAMPLE] t=%.0fs", (double)g_nsamples / (double)SAMPLE_HZ);
          for (int i = 0; i < nsa && n < 460; i++)
              n += snprintf(buf + n, sizeof buf - (size_t)n, " %08X", *(uint32_t *)(g_cpu.ram + (sa[i] & g_cpu.ram_mask)));
          buf[n++] = '\n';
          (void)!write(1, buf, (size_t)n);
      } }
    { static int on = -1; static uint32_t last = 0;
      if (on < 0) on = getenv("DCRECOMP_SCREENTRACE") ? 1 : 0;
      if (on) {
          uint32_t sp = *(uint32_t *)(g_cpu.ram + ((0x0C7C23B4u) & g_cpu.ram_mask));
          if (sp != last) {
              char buf[192]; int n = 0;
              uint32_t nm = 0;
              if (sp >= 0x0C000000u && sp < 0x0C7C0000u)
                  nm = *(uint32_t *)(g_cpu.ram + ((sp + 4) & g_cpu.ram_mask));
              n = snprintf(buf, sizeof buf, "[SCREEN] t=%.2fs sp=%08X name=%08X '",
                           (double)g_nsamples / (double)SAMPLE_HZ, sp, nm);
              if (nm >= 0x0C010000u && nm < 0x0C7B0000u) {
                  const char *cs = (const char *)(g_cpu.ram + (nm & g_cpu.ram_mask));
                  for (int i = 0; i < 24 && cs[i] && n < 180; i++) buf[n++] = cs[i];
              }
              buf[n++] = '\''; buf[n++] = '\n';
              (void)!write(1, buf, (size_t)n);
              last = sp;
          }
      } }
    /* DCRECOMP_CHANGE="addr,addr,...": 20 Hz change trace of guest words. */
    { static int nch = -1; static uint32_t ca[16], cv[16];
      if (nch < 0) {
          nch = 0;
          const char *e = getenv("DCRECOMP_CHANGE");
          if (e) while (*e && nch < 16) {
              char *end = NULL;
              uint32_t v = (uint32_t)strtoul(e, &end, 0);
              if (end == e) break;
              ca[nch] = v;
              cv[nch] = *(uint32_t *)(g_cpu.ram + (v & g_cpu.ram_mask));
              nch++;
              e = end;
              if (*e == ',') e++;
          }
      }
      if (nch > 0) {
          char buf[512]; int n = 0; int any = 0;
          for (int i = 0; i < nch; i++) {
              uint32_t v = *(uint32_t *)(g_cpu.ram + (ca[i] & g_cpu.ram_mask));
              if (v != cv[i]) {
                  if (!any)
                      n += snprintf(buf + n, sizeof buf - (size_t)n, "[CHANGE] t=%.2fs",
                                    (double)g_nsamples / (double)SAMPLE_HZ);
                  n += snprintf(buf + n, sizeof buf - (size_t)n, " %08X=%08X", ca[i], v);
                  cv[i] = v; any = 1;
                  if (n > 420) break;
              }
          }
          if (any) { buf[n++] = '\n'; (void)!write(1, buf, (size_t)n); }
      } }
    if (g_nsamples >= g_max_ticks)
        report_and_exit();
}

int main(int argc, char **argv)
{
    const char *binpath = DEFAULT_BINARY;
    unsigned max_seconds = DEFAULT_MAX_SECONDS;
    int max_seconds_set = 0;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--max-seconds") == 0 && i + 1 < argc) {
            max_seconds = (unsigned)strtoul(argv[++i], NULL, 10);
            max_seconds_set = 1;
        } else {
            binpath = argv[i];
        }
    }
    if (max_seconds == 0u)
        max_seconds = DEFAULT_MAX_SECONDS;
    {
        int windowed = getenv("DCRECOMP_WINDOW") != NULL;
        if (windowed && !max_seconds_set) max_seconds = 3600u;
    }

    int boot_loader = getenv("DCRECOMP_BOOT_LOADER") != NULL;
    if (!boot_loader) g_boot_stage = 0;   /* plain mode: MAIN.BIN from the start */
    if (boot_loader && strcmp(binpath, DEFAULT_BINARY) == 0)
        binpath = "disc/1ST_READ.BIN";

    SH4CPU *cpu = &g_cpu;
    sh4_init_ex(cpu, RAM_SIZE);
    /* dcrecomp's sh4_init_ex sets SR = 0x700000F0 (BL=1, exceptions blocked);
     * the real SH-4 reset value is 0x600000F0 - MD=1, RB=1, BL=0, IMASK=15.
     * This game only ever reprograms IMASK, never BL, so with BL=1 no IRQ is
     * ever deliverable and its frame-wait spin at 0x0C21D986 never ends. */
    cpu->sr = 0x600000F0u;
    if (boot_loader) {
        /* Post-BIOS state the loader expects (Flycast reios_setup_state):
         * stack at the top of RAM, VBR on the BIOS low page, cached area.
         * The loader stages the next program file at 0x0C820000 (up to
         * 0x0CFC4000), so its stack must sit above that (0x0CC00000 put the
         * stack inside the 8 MB GD-ROM DMA and the file read overwrote the
         * live frames). */
        cpu->r[15] = 0x0CFFFE00u;
        cpu->vbr = 0x0C000000u;
        cpu->sr = 0x60000000u;
        cpu->pr = 0x0C000000u;
    }

    FILE *f = fopen(binpath, "rb");
    if (!f) {
        fprintf(stderr, "error: cannot open %s\n", binpath);
        return 1;
    }
    if (fseek(f, 0, SEEK_END) != 0) {
        perror("fseek");
        fclose(f);
        return 1;
    }
    long fsize = ftell(f);
    rewind(f);
    if (fsize < 0 || (unsigned long)fsize > (unsigned long)(RAM_SIZE - LOAD_OFFSET)) {
        fprintf(stderr,
                "error: %s is %ld bytes; max is %u bytes (RAM %u - offset 0x%X)\n",
                binpath, fsize, RAM_SIZE - LOAD_OFFSET, RAM_SIZE, LOAD_OFFSET);
        fclose(f);
        return 1;
    }

    size_t nread = fread(cpu->ram + LOAD_OFFSET, 1, (size_t)fsize, f);
    fclose(f);
    if (nread != (size_t)fsize) {
        fprintf(stderr, "error: short read on %s (%zu of %ld bytes)\n",
                binpath, nread, fsize);
        return 1;
    }
    printf("loaded %zu bytes from %s into cpu.ram + 0x%08X\n",
           nread, binpath, LOAD_OFFSET);
    fflush(stdout);

    DCHardware *hw = dc_hw_init();
    g_hwdbg = hw;
    if (!hw) {
        fprintf(stderr, "error: dc_hw_init() returned NULL\n");
        return 1;
    }
    dc_pvr_init(hw);
    dc_maple_init(hw);
    dc_aica_init(hw);
    dc_gdrom_init(hw);
    /* Wire the disc's data track into the BIOS GD-ROM syscall so sector reads
     * return the game's own data.  GDI geometry: track01 LBA 0, track03 (data,
     * high density) LBA 45000.  Override the directory with DCRECOMP_GDI_DIR. */
    { const char *dir = getenv("DCRECOMP_GDI_DIR");
      if (!dir) dir = "disc";
      char p[1024];
      snprintf(p, sizeof p, "%s/track01.bin", dir);
      sh4_bios_set_gdrom_track_ctrl(p, 0, 4);
      snprintf(p, sizeof p, "%s/track02.raw", dir);
      sh4_bios_set_gdrom_track_ctrl(p, 756, 0);
      snprintf(p, sizeof p, "%s/track03.bin", dir);
      sh4_bios_set_gdrom_track_ctrl(p, 45000, 4);
      snprintf(p, sizeof p, "%s/track04.raw", dir);
      sh4_bios_set_gdrom_track_ctrl(p, 144680, 0);
      snprintf(p, sizeof p, "%s/track05.bin", dir);
      sh4_bios_set_gdrom_track_ctrl(p, 145281, 4);
    }


    /* The runtime does not wire itself: the host publishes both handles. */
    sh4_set_hardware(hw);
    sh4_set_cpu_ref(cpu);

    sh4_bios_install_vectors(cpu);
    sh4_set_irq_handler(dc_guest_irq);

    /* Optional SDL2 + OpenGL window (requires a build with HAS_SDL2/HAS_OPENGL):
     * DCRECOMP_WINDOW=1 opens a 640x480 window; the HAL presents and renders
     * from its PVR hooks and platform_sdl2.c maps the keyboard to the pad
     * (arrows, Z=A X=B A=X S=Y, Return=START, Q/W triggers). */
    if (getenv("DCRECOMP_WINDOW")) {
        pvr2_ta_init();
        if (platform_init(DC_SCREEN_W, DC_SCREEN_H, "NCAA College Football 2K2") == 0)
            pvr2_render_init(DC_SCREEN_W, DC_SCREEN_H);
    }

    int sampler_on = !getenv("DCRECOMP_WINDOW") || getenv("DCRECOMP_KEEP_SAMPLER");

    /* Arm the 20 Hz sampler before the generated code starts running. */
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    if (sampler_on) {
    sa.sa_handler = on_timer;
    sigemptyset(&sa.sa_mask);
    sa.sa_flags = 0;
    if (sigaction(SIGALRM, &sa, NULL) != 0) {
        perror("sigaction");
        return 1;
    }
    }

    /* A runaway guest recursion exhausts the host stack, and a handler that
     * runs on that same stack cannot report. Give faults their own stack. */
    static char g_altstack[SIGSTKSZ * 8];
    stack_t ss;
    memset(&ss, 0, sizeof ss);
    ss.ss_sp = g_altstack;
    ss.ss_size = sizeof g_altstack;
    sigaltstack(&ss, NULL);

    /* Host faults get the same treatment as a stall. */
    memset(&sa, 0, sizeof(sa));
    sa.sa_sigaction = on_fault;
    sa.sa_flags = SA_ONSTACK | SA_SIGINFO;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGBUS,  &sa, NULL);
    sigaction(SIGILL,  &sa, NULL);

    if (sampler_on) {
        g_max_ticks = (int)max_seconds * SAMPLE_HZ;

        struct itimerval itv;
        itv.it_interval.tv_sec = 0;
        itv.it_interval.tv_usec = 1000000 / SAMPLE_HZ;   /* 50 ms -> 20 Hz */
        itv.it_value = itv.it_interval;
        if (setitimer(ITIMER_REAL, &itv, NULL) != 0) {
            perror("setitimer");
            return 1;
        }
    }

    cpu->pc = boot_loader ? 0x8C010000u : ENTRY_PC;
    {
        volatile uint32_t pc = boot_loader ? 0x8C010000u : ENTRY_PC;
        static int first = 1;
        for (;;) {
            g_cpu.pc = pc;
            if (setjmp(g_main_env) == 0) {
                if (first) { first = 0;
                    if (boot_loader) func_8C010000(&g_cpu);
                    else             func_0C010000(&g_cpu);
                }
                else if (boot_loader && g_boot_stage) { loader_call_indirect(&g_cpu); }
                else { sh4_call_indirect(&g_cpu); }
                { static int wild_ret = 0;
                  uint32_t npc = g_cpu.pr;
                  if (!wild_ret && (npc < 0x0C000000u || npc >= 0x8D000000u)) {
                      wild_ret = 1;
                      printf("[WILD-RET] entry=%08X lastpc=%08X pr=%08X r15=%08X r0=%08X r1=%08X r8=%08X r9=%08X\n",
                             pc, g_cpu.pc, npc, g_cpu.r[15], g_cpu.r[0], g_cpu.r[1], g_cpu.r[8], g_cpu.r[9]);
                      printf("[WILD-RET] stack:"); 
                      for (int si = 0; si < 24; si++)
                          printf(" %08X", sh4_read32(&g_cpu, g_cpu.r[15] + si * 4));
                      printf("\n"); fflush(stdout);
                  }
                  pc = npc; }
                /* rts: continue at pr */
            } else {
                pc = g_cpu.pc;          /* rte: continue at the restored spc */
            }
        }
    }

    /* If the entry ever returns, disarm the sampler and report normally. */
    struct itimerval off;
    memset(&off, 0, sizeof(off));
    setitimer(ITIMER_REAL, &off, NULL);
    printf("returned normally\n");
    return 0;
}