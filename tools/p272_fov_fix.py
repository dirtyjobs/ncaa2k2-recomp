#!/usr/bin/env python3
"""P437 generalized FOV gate fix (supersedes P272's mode==4-only block).

In the camera tick (game_code_006.c, L_0C043902) the desired-FOV field [0C7B41B4]
selects the FOV-lerp path (>0) vs the FOV solver (<=0). The rig updater zeroes
0C7B41B4 every frame; the solver with b8=bc=0 computes tan(0)=0 and writes +inf
into 0C6EF1B0 (projection scale), so every projected x,y becomes inf/NaN (opaque
3D dropped -> black background with HUD only). P272 restored the record FOV for
camera mode 4 only; this restores it for every fixed-FOV mode (record +0x10 > 0:
modes 0,2,4,5,18,19) and heals a latched non-finite current-FOV 0C7B4198.
Marker: P272_FOV_GATE. Re-apply after regenerating src/game/*.c."""
import os, sys

P = os.path.expanduser('~/Projects/dc-ncaa2k2/src/game/game_code_006.c')
ANCHOR = 'L_0C043902:;\n'
MARK = '/* P272_FOV_GATE */'
BLOCK = MARK + r'''
    { unsigned char *ram = (unsigned char *)cpu->ram; uint32_t mask = cpu->ram_mask;
      uint32_t mode = *(uint32_t *)(ram + (((0x0C7B4178u) & 0x1FFFFFFFu) & mask));
      uint32_t idx  = *(uint32_t *)(ram + (((0x0C7B4170u) & 0x1FFFFFFFu) & mask));
      uint32_t rec  = 0x0C6E2178u + idx * 2392u + mode * 92u;
      float rf  = *(float *)(ram + (((rec + 0x10u) & 0x1FFFFFFFu) & mask));
      float *fov = (float *)(ram + (((0x0C7B41B4u) & 0x1FFFFFFFu) & mask));
      float *cur = (float *)(ram + (((0x0C7B4198u) & 0x1FFFFFFFu) & mask));
      if (rf > 0.0f && rf < 1e8f) {
        if (!(*fov > 0.0f && *fov < 1e8f)) *fov = rf;
        if (!(*cur > 0.0f && *cur < 1e8f)) *cur = rf;
      } }
'''


def main():
    s = open(P).read()
    if MARK in s:
        print('already applied')
        return 0
    if s.count(ANCHOR) != 1:
        print('ANCHOR count', s.count(ANCHOR))
        return 1
    s = s.replace(ANCHOR, ANCHOR + BLOCK, 1)
    open(P, 'w').write(s)
    print('applied P272_FOV_GATE (P437)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
