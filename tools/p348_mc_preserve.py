#!/usr/bin/env python3
"""P348 permanent MC context-preservation workaround (NCAA 2K2 intro movie).

In src/loader/game_code_014.c the MC block-copy dispatch table at ctx+0xC4
holds the four copy-routine entry points used by func_8C057360's
func_8C05736E loop.  Entry 0x8C0583BC (and the same family 0x8C058344 /
0x8C058394) is called with r4 = ctx+0xC4 and copies 64 bytes of pixel data
over ctx+0xC4..ctx+0x103.  That range contains the live function-pointer
table ctx+0xC4..0xD0 (re-initialised once) and the block-plane pointer table
ctx+0xF8/+0xFC/+0x100 (initialised once to 0x8C2DBD80, 0x8C2CA2E0,
0x8C2CAC60).  The clobber makes the next MC call dispatch through garbage
and the reference planes collapse (~19,200 -> 576 nonzero; YUVF Ynz drops
from ~76,150 to ~1,500-15,000).

Fix: at entry to the copy routine(s), preserve the 7 live words
ctx+0xC4..0xD0 (function-pointer table) and ctx+0xF8/+0xFC/+0x100
(block-plane pointers), and restore them before every return.  The caller's
scratch fields ctx+0xDC/+0xE8/+0xEC are intentionally left alone so the
current MC invocation keeps its working state; restoring those too breaks
the next movie segment at ~8 s.  Re-apply after regenerating src/loader with
tools/loader_gen.py.  Marker: P348_MC_PRESERVE.
"""
import os, re, sys

P = os.path.expanduser('~/Projects/dc-ncaa2k2/src/loader/game_code_014.c')
MARK = '/* P348_MC_PRESERVE */'
# Copy-routine entry targets stored in ctx+0xC4..0xD0 (table values seen at
# runtime: C4=8C0583BC, C8=8C058344, CC=8C058394, D0=8C058344).
ENTRIES = ('entry == 0x8C0583BCu || entry == 0x8C058344u || '
           'entry == 0x8C058394u')
# Offsets relative to r4 = ctx+0xC4.
OFFS = [0x00, 0x04, 0x08, 0x0C, 0x34, 0x38, 0x3C]


def find_body_span(s, sig):
    start = s.find(sig)
    if start < 0:
        return None
    open_i = s.find('{', start)
    depth = 0
    i = open_i
    n = len(s)
    while i < n:
        c = s[i]
        if c == '/' and i + 1 < n and s[i + 1] == '/':
            j = s.find('\n', i)
            i = n if j < 0 else j + 1
            continue
        if c == '/' and i + 1 < n and s[i + 1] == '*':
            j = s.find('*/', i + 2)
            i = n if j < 0 else j + 2
            continue
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                return open_i + 1, i
        i += 1
    return None


def clean_probe_edits(s):
    """Drop earlier env-gated DC2K2_MCFIX probe edits if present."""
    s = re.sub(r'^static void mc_(?:save|restore)\(.*\n', '', s, flags=re.M)
    s = re.sub(
        r'void (func_8C057\w+)\(SH4CPU \*cpu\) \{ uint32_t b=cpu->r\[4\]&0xFFFFFFu; '
        r'uint8_t sv\[64\]; mc_save\(cpu,b,sv\); (impl_8C057\w+)\(cpu, (0x[0-9A-Fa-f]+u)\);; '
        r'mc_restore\(cpu,b,sv\); \}',
        r'void \1(SH4CPU *cpu) { \2(cpu, \3); }', s)
    old = (
        '    { uint8_t sv[64]; uint8_t *ram=sh4_get_ram_ptr(); uint32_t b=cpu->r[4]&0xFFFFFFu;\n'
        '      if (ram) memcpy(sv, ram+b+0xC4, 64);\n'
        '      func_8C05736E(cpu);\n'
        '      if (ram && getenv("DC2K2_MCFIX")) memcpy(ram+b+0xC4, sv, 64); return; }\n'
        '    func_8C05736E(cpu); /* fall-through */')
    s = s.replace(old, '    func_8C05736E(cpu); /* fall-through */')
    return s


def main():
    if not os.path.exists(P):
        print('missing', P)
        return 1
    s = open(P).read()
    if "#include <string.h>" not in s:
        s = s.replace("#include <math.h>", "#include <math.h>\n#include <string.h>", 1)
        open(P, 'w').write(s)
    if MARK in s:
        print('already applied P348_MC_PRESERVE')
        return 0
    s = clean_probe_edits(s)

    sig = 'static void impl_8C0580F8(SH4CPU *cpu, uint32_t entry) {'
    span = find_body_span(s, sig)
    if span is None:
        print('anchor not found: impl_8C0580F8')
        return 1
    a, b = span
    body = s[a:b]
    nret = body.count('return; /* rts */')
    if nret == 0:
        print('no return anchor in impl_8C0580F8')
        return 1

    save = [
        '\n    %s' % MARK,
        '    /* preserve live MC ctx fields across block copy writes */',
        '    uint8_t p348_sv[%d];' % (4 * len(OFFS)),
        '    uint32_t p348_addr = cpu->r[4] & 0x1FFFFFFFu;',
        '    uint32_t p348_off = p348_addr & cpu->ram_mask;',
        '    int p348_ok = ((%s) &&' % ENTRIES,
        '                    p348_addr == 0x0C2CA0C4u &&',
        '                    p348_off + 0x40u <= cpu->ram_mask + 1u);',
        '    if (p348_ok) {',
        '      uint8_t *rb = cpu->ram + p348_off;',
    ]
    for i, o in enumerate(OFFS):
        save.append('      memcpy(p348_sv + %d, rb + 0x%02X, 4);' % (4 * i, o))
    save.append('    }')
    save = '\n'.join(save) + '\n'

    rest = ['    if (p348_ok) {', '      uint8_t *rb = cpu->ram + p348_off;']
    for i, o in enumerate(OFFS):
        rest.append('      memcpy(rb + 0x%02X, p348_sv + %d, 4);' % (o, 4 * i))
    rest += ['    }', '    return; /* rts */']
    rest = '\n'.join(rest)

    body = save + body.replace('return; /* rts */', rest)
    s = s[:a] + body + s[b:]
    open(P, 'w').write(s)
    print('wrapped impl_8C0580F8 entries 8C0583BC/344/394 '
          '(%d return paths, %d fields)' % (nret, len(OFFS)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
