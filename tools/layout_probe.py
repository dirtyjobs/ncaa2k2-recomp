#!/usr/bin/env python3
"""Layout probe: long runs of 0x4E / 0x00, entropy per 64KB, first bytes of each region."""
import sys, math, collections

path = sys.argv[1]
d = open(path, 'rb').read()
n = len(d)

def runs(byte, minlen):
    out, i = [], 0
    while i < n:
        if d[i] == byte:
            j = i
            while j < n and d[j] == byte:
                j += 1
            if j - i >= minlen:
                out.append((i, j - i))
            i = j
        else:
            i += 1
    return out

for byte in (0x4E, 0x00):
    r = runs(byte, 512)
    print(f"0x{byte:02X} runs >=512B: {len(r)}  total {sum(x[1] for x in r)/n*100:.1f}% of file")
    for off, ln in r[:12]:
        print(f"   {off:#010x} len {ln:#x}")

print("\nentropy per 256KB:")
for i in range(0, n, 1 << 18):
    b = d[i:i + (1 << 18)]
    c = collections.Counter(b)
    e = -sum((v / len(b)) * math.log2(v / len(b)) for v in c.values())
    print(f"  {i:#010x}  ent={e:5.2f}  4E%={100*b.count(0x4E)/len(b):5.1f}")
