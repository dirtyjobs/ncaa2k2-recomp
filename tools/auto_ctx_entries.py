#!/usr/bin/env python3
"""Harvest coroutine resume addresses and re-translate until they all resolve.

A thread switch restored by 0x0C03C7A0 resumes the other thread at the pr
stored in its context block (see tools/patch_ctx_switch.py). That pr is a
mid-function return address - the instruction after the thread's `jsr` to the
thread-library call that yielded - so it needs an entry in analysis/entries.txt
before the dispatch can re-enter there. Exactly dc-nfl2k2's round-12 shape
(analysis/m12_thread_switch.md section 3).

This runs the harness, collects every `[CTX] coroutine switch -> resume pc=`
that the dispatch then reported unresolved, appends it to entries.txt, runs the
whole build pipeline and repeats. Stops when a pass adds nothing.

Usage: python3 tools/auto_ctx_entries.py [--max-rounds N] [--max-seconds S]
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENTRIES = os.path.join(ROOT, 'analysis/entries.txt')
DISC = ('/run/media/bigtrees/My Passport/roms/sega/Sega Dreamcast/'
        'NCAA College Football 2K2 - Road to the Rose Bowl (USA) (Sega Sports)/(2S)')
BIN = os.path.join(ROOT, 'build/ncaa2k2')

RUN_ENV = dict(os.environ, DCRECOMP_GDROM='1', DCRECOMP_SYSCALL='1', DCRECOMP_GDI_DIR=DISC)

PIPELINE = [
    ['python3', 'tools/apply_runtime_patches.py'],
    ['python3', os.path.expanduser('~/Projects/dcrecomp/tools/static_recompile.py'),
     'disc/MAIN.BIN', 'src/game', 'include/game', '--base', '0x0C010000',
     '--entries', 'analysis/entries.txt'],
    ['python3', 'tools/patch_dispatch.py'],
    ['python3', 'tools/patch_rte.py'],
    ['python3', 'tools/patch_ctx_switch.py'],
    ['python3', 'tools/patch_delay_calls.py'],
    ['cmake', '--build', 'build', '-j6'],
]


def known_entries():
    out = set()
    for line in open(ENTRIES):
        line = line.split('#')[0].strip()
        if line:
            out.add(int(line, 0))
    return out


def run_once(seconds, logpath):
    with open(logpath, 'wb') as f:
        subprocess.run(['./build/ncaa2k2', '--max-seconds', str(seconds)],
                       cwd=ROOT, env=RUN_ENV, stdout=f, stderr=subprocess.STDOUT)
    return open(logpath, errors='replace').read()


def harvest(text):
    resume = [int(m, 16) for m in re.findall(r'\[CTX\] coroutine switch -> resume pc=([0-9A-Fa-f]{8})', text)]
    # an rte-switch resumes at the interrupted spc (now the exact instruction
    # address, since generator patch 0013 writes cpu->pc before every read).
    spc = [int(m, 16) for m in re.findall(r'\[RTE\][^\n]*spc=([0-9A-Fa-f]{8})', text)]
    unresolved = [int(m, 16) for m in re.findall(r'\[DISPATCH\] unresolved call to 0x([0-9A-Fa-f]{8})', text)]
    # pr == target is a stale return address: the thread saved its context with
    # this pr and was resumed/jumped there later (dc-nfl2k2 m12 section 3).
    selfret = [int(a, 16) for a, p_ in re.findall(
        r'unresolved call to 0x([0-9A-Fa-f]{8}) [(]pr=0x([0-9A-Fa-f]{8})', text) if a.lower() == p_.lower()]
    # the [CHAIN] deliver line prints pc=, which with generator patch 0013 is the
    # exact interrupted instruction address (uncapped to 3000 lines); the [RTE]
    # print itself caps at 40, so later spc values only appear here.
    dpc = [int(m, 16) for m in re.findall(r'\[CHAIN\] deliver[^\n]*pc=([0-9A-Fa-f]{8})', text)]
    bad = set(unresolved)
    # keep only in-image, 2-byte-aligned addresses: a self-return of
    # 0xFFFFFFF4 (a smashed stack word) is not a code address.
    lo, hi = 0x0C010000, 0x0C010000 + 8011260
    # every [RTE] spc is an exact read-instruction address (generator 0013);
    # pre-seed all of them, not only the one that stalled - a run delivers
    # several and each suspended chain may need its resume point later.
    out = [a for a in resume if a in bad] + list(spc) + list(dpc) + [a for a in selfret if a in bad]
    return sorted(set(a for a in out if lo <= a < hi and (a & 1) == 0))


def build():
    for cmd in PIPELINE:
        r = subprocess.run(cmd, cwd=ROOT)
        if r.returncode != 0:
            print(f'FAILED: {" ".join(cmd)}', file=sys.stderr)
            return False
    return True


def main():
    rounds = 20
    seconds = 6
    for i, a in enumerate(sys.argv):
        if a == '--max-rounds':
            rounds = int(sys.argv[i + 1])
        if a == '--max-seconds':
            seconds = int(sys.argv[i + 1])

    for rnd in range(1, rounds + 1):
        # entries.txt newer than the binary means a previous pass appended an
        # entry but never got to build: build first, or this pass re-tests the
        # stale binary and wrongly reports clean.
        if (not os.path.exists(BIN)) or os.path.getmtime(BIN) < os.path.getmtime(ENTRIES):
            print('binary older than entries.txt -> building')
            if not build():
                return 1
        log = os.path.join(ROOT, f'logs/p5_ctx_auto{rnd}.log')
        text = run_once(seconds, log)
        todo = harvest(text)
        have = known_entries()
        new = sorted(set(a for a in todo if a not in have))
        ctx = text.count('[CTX]')
        unres = len(re.findall(r'unresolved call', text))
        print(f'round {rnd}: {log}  [CTX]={ctx} unresolved={unres} new resumes={[hex(a) for a in new]}')
        if not new:
            if unres:
                print('stalled: unresolved calls remain but none is a new in-image resume address')
                return 2
            print('clean: every resume address resolves')
            return 0
        with open(ENTRIES, 'a') as f:
            for a in new:
                f.write(f'0x{a:08X}   # thread resume from ctx[8] ([CTX] p5_ctx_auto{rnd}.log)\n')
        if not build():
            return 1
    print('gave up after max rounds', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
