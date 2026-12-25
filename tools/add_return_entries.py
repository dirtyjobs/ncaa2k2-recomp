import os, re, glob

root = os.path.expanduser("~/Projects/dc-ncaa2k2")
ent = os.path.join(root, "analysis/entries.txt")

have = set()
for line in open(ent):
    line = line.split("#")[0].strip()
    if line:
        have.add(int(line, 0))

ret = set()
pat = re.compile(r"cpu->pr = 0x([0-9A-F]{8})u;")
for f in glob.glob(os.path.join(root, "src/game/*.c")):
    txt = open(f, errors="replace").read()
    for m in pat.finditer(txt):
        ret.add(int(m.group(1), 16))

lo, hi = 0x0C010000, 0x0C010000 + 8011260
new = sorted(a for a in ret if lo <= a < hi and (a & 1) == 0 and a not in have)
print("return addrs seen:", len(ret), "new in-image:", len(new))
with open(ent, "a") as f:
    for a in new:
        f.write("0x%08X   # jsr/bsr return address (all-returns superset)\n" % a)
print("appended; total entries now:", len(have) + len(new))
