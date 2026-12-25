#!/usr/bin/env python3
"""Remove stub bodies/declarations for functions now generated (dedupe_stubs).

Regenerating with changed entries can turn a previously missing function into
a generated one; a body left in stubs.c then fails the link with
`multiple definition of func_X`. Run after every recompile.
"""
import re

gen = set(re.findall(r'^void (func_[0-9A-Fa-f]+)\(', open('include/game/game_functions.h').read(), re.M))
p = 'stubs.c'
s = open(p).read()
removed = 0
out = []
for line in s.splitlines(True):
    m = re.match(r'\s*STUB_BODY\((func_[0-9A-Fa-f]+)\)\s*$', line)
    if m and m.group(1) in gen:
        removed += 1
        continue
    out.append(line)
if removed:
    open(p, 'w').write(''.join(out))
p = 'include/stubs.h'
s = open(p).read()
out = []
for line in s.splitlines(True):
    m = re.match(r'\s*void (func_[0-9A-Fa-f]+)\(SH4CPU \*cpu\);\s*(?:/\*.*)?$', line)
    if m and m.group(1) in gen:
        removed += 1
        continue
    out.append(line)
open(p, 'w').write(''.join(out))
print('dedupe_stubs: removed %d now-generated stubs' % removed)
