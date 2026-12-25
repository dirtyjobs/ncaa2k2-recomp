#!/usr/bin/env python3
"""Summarise a dciso.py walk log (lines: '- <size> lba <lba> <path>')."""
import sys, collections

path = sys.argv[1]
rows = []
for line in open(path, errors='replace'):
    p = line.split()
    if len(p) < 4 or p[0] != '-':
        continue
    try:
        rows.append((int(p[1]), int(p[3]), p[4]))
    except (ValueError, IndexError):
        continue

def ext(name):
    base = name.rsplit('/', 1)[-1]
    return base.rsplit('.', 1)[-1].rstrip(';1').upper() if '.' in base else '(none)'

print(f"files: {len(rows)}")
print(f"total: {sum(r[0] for r in rows)/1048576:.1f} MB")
print()
print("by extension:")
agg = collections.defaultdict(lambda: [0, 0])
for size, lba, name in rows:
    a = agg[ext(name)]
    a[0] += 1
    a[1] += size
for e, (n, s) in sorted(agg.items(), key=lambda kv: -kv[1][1]):
    print(f"  {e:<8} {n:5} files {s/1048576:9.1f} MB")
print()
print("largest 15:")
for size, lba, name in sorted(rows, reverse=True)[:15]:
    print(f"  {size/1048576:8.2f} MB  lba {lba:<7} {name}")
print()
print("code-ish modules (non-IFF):")
for size, lba, name in sorted(rows):
    if not name.upper().endswith('.IFF;1'):
        print(f"  {size:>9}  lba {lba:<7} {name}")
