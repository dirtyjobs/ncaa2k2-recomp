#!/usr/bin/env python3
"""0023: analysis/no_split.txt — addresses that must NOT be function boundaries.

find_functions builds the map from base + every BSR target + every
`sts.l pr,@-r15` + --entries. Two things go wrong with that in a wait loop:

  * a literal-pool word that happens to decode as `bsr` becomes a "call
    target" function start (NCAA 2K2: 0C239DD8 = 0xB040 -> 0C239E5C,
    0C23A08A -> 0C239E64);
  * a return address / thread resume pc added to --entries splits there.

Either split turns a backward branch across the boundary into
`func_X(cpu); return;` (a nested C call). A busy-wait loop then grows the host
stack every iteration: 0C239E20's wait loop (bf 0C239E40) overflowed after one
frame of spinning. Addresses in analysis/no_split.txt stay *mid* entries
(switch labels + wrappers inside the containing function), so branches to them
remain local gotos.
"""
import os
import sys

import os as _os
_H = _os.path.dirname(_os.path.abspath(__file__))
G = _os.path.join(_os.environ.get('DC_DIR') or _os.path.join(_os.path.dirname(_H), 'dcrecomp'), 'tools', 'static_recompile.py')
s = open(G).read()
if '0023 no_split' in s:
    print('0023: already applied')
    sys.exit(0)

old = (
    '        # Combine entry points\n'
    '        all_entries = sorted(set([self.base]) | call_targets | prologue_addrs | forced_entries)\n'
    '\n'
    '        # Filter to valid range\n'
    '        all_entries = [a for a in all_entries if self.base <= a < self.base + self.size]\n'
)
new = (
    '        # Combine entry points\n'
    '        all_entries = sorted(set([self.base]) | call_targets | prologue_addrs | forced_entries)\n'
    '\n'
    '        # Filter to valid range\n'
    '        all_entries = [a for a in all_entries if self.base <= a < self.base + self.size]\n'
    '\n'
    '        # 0023 no_split: addresses listed in analysis/no_split.txt stay mid\n'
    '        # entries (switch labels) instead of splitting a loop. A branch\n'
    '        # across a split becomes a nested C call and a wait loop grows the\n'
    '        # host stack every iteration.\n'
    '        try:\n'
    '            _nsp = os.path.join(os.getcwd(), "analysis", "no_split.txt")\n'
    '            if os.path.exists(_nsp):\n'
    '                _nsset = set()\n'
    '                for _l in open(_nsp):\n'
    '                    _l = _l.split("#")[0].strip()\n'
    '                    if _l:\n'
    '                        _nsset.add(int(_l, 0))\n'
    '                if _nsset:\n'
    '                    _before = len(all_entries)\n'
    '                    all_entries = [a for a in all_entries if a not in _nsset]\n'
    '                    print(f"  no_split: {_before - len(all_entries)} function boundaries demoted to mid entries")\n'
    '        except Exception as _e:\n'
    '            print("  no_split: skipped (%s)" % _e)\n'
)
if old not in s:
    print('0023: anchor missing')
    sys.exit(1)
s = s.replace(old, new, 1)
open(G, 'w').write(s)
print('0023: no_split.txt support added to find_functions')
