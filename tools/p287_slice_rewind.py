#!/usr/bin/env python3
"""P287: fix loader intro stopping at picture 192 of TITLE.SFD.

The loader's ES-window finder linearises a ring wrap into the scratch buffer at
0x8CE04F00 and sets the segment limit to the byte just AFTER the next picture
start code (0x8CE06A2C for the first wrap).  The MFEP picture decoder's slice
parser (0x8C021B58 via 0x8C021A3E) consumes the full supplied window length,
including that trailing 4-byte start code, and leaves position == window end
(0x8CE06A2C) with remaining length 0.  The next call to the start-code finder
0x8C021AAA classifies the bytes at that position (not a start code), its scan
path is disabled because [ctx+0x17C] == 0, and it returns -2.  That propagates
as decode error 0xFF000F06 from 0x8C01A3A6, class 2 op2 returns non-zero and
the client's SFD slot goes to error state -> loader boots MAIN.BIN at picture192.

Fix: in 0x8C021AAA (impl_8C021AB0 at L_8C021AC2), when the classifier at the
current position finds no start code and the remaining length is 0, check the
4 bytes immediately before the position; if they are a picture/slice start
code (00 00 01 xx), rewind the position by 4 and report "found" so 0x8C021A3E
re-classifies it and stops cleanly at the next picture start.

Game-side, so applied post-regen to the generated loader source (like
tools/p272_fov_fix.py).  Run after tools/loader_gen.py; idempotent.
"""
import os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "src", "loader", "game_code_002.c")
MARK = "P287_WRAP_STARTCODE_REWIND"

ANCHOR = (
    "L_8C021AC2:;\n"
    "    cpu->pc = 0x8C021AC2u; cpu->r[2] = sh4_read32(cpu, cpu->r[15] + 4);\n"
    "    sh4_set_t(cpu, (cpu->r[0] & cpu->r[2]) == 0);\n"
)
INSERT = (
    "    /* %s: slice parser consumed the next 4-byte start code at the\n"
    "     * ring-wrap window end (pos == end, remaining len == 0); step back\n"
    "     * over it so the classifier sees the picture start code. */\n"
    "    if (cpu->sr & SR_T) {\n"
    "        uint8_t *p287m = sh4_get_ram_ptr(); uint32_t p287pos = 0, p287len = 0;\n"
    "        if (p287m) {\n"
    "            memcpy(&p287pos, p287m + (cpu->r[14] & 0xFFFFFFu), 4);\n"
    "            memcpy(&p287len, p287m + (cpu->r[13] & 0xFFFFFFu), 4);\n"
    "            if (p287len == 0 && p287pos >= 4 &&\n"
    "                p287m[(p287pos - 4) & 0xFFFFFFu] == 0 &&\n"
    "                p287m[(p287pos - 3) & 0xFFFFFFu] == 0 &&\n"
    "                p287m[(p287pos - 2) & 0xFFFFFFu] == 1) {\n"
    "                p287pos -= 4;\n"
    "                memcpy(p287m + (cpu->r[14] & 0xFFFFFFu), &p287pos, 4);\n"
    "                cpu->r[0] = 0;\n"
    "                goto L_8C021B2E;\n"
    "            }\n"
    "        }\n"
    "    }\n"
) % MARK

def main():
    s = open(PATH).read()
    if MARK in s:
        print("p287_slice_rewind: already applied")
        return
    if ANCHOR not in s:
        print("p287_slice_rewind: ANCHOR NOT FOUND in", PATH)
        sys.exit(1)
    if "#include <string.h>" not in s:
        s = s.replace("#include <math.h>\n", "#include <math.h>\n#include <string.h>\n", 1)
    s = s.replace(ANCHOR, ANCHOR + INSERT, 1)
    open(PATH, "w").write(s)
    print("p287_slice_rewind: applied to", PATH)

if __name__ == "__main__":
    main()
