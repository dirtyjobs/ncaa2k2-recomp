#!/usr/bin/env python3
"""Minimal ISO9660 reader for flattened Dreamcast GD-ROM images (big-endian host data irrelevant).

Usage:
  dciso.py pvd  <disc.iso>
  dciso.py ls   <disc.iso> [path]
  dciso.py x    <disc.iso> <isopath> <outfile>
"""
import sys, os, hashlib

SECTOR = 2048
BASE = 45000  # extents in a GD-ROM ISO9660 are absolute disc LBAs


def read_sec(f, lba, n=1):
    f.seek((lba - BASE) * SECTOR)
    return f.read(SECTOR * n)


def pvd(f):
    d = read_sec(f, BASE + 16)
    if d[1:6] != b'CD001':
        sys.exit('not ISO9660: sector 16 lacks CD001')
    return dict(
        type=d[0],
        system=d[8:40].decode('ascii', 'replace').strip(),
        volume=d[40:72].decode('ascii', 'replace').strip(),
        volume_space_size=int.from_bytes(d[80:84], 'little'),
        sector_size=int.from_bytes(d[128:130], 'little'),
        path_table_size=int.from_bytes(d[132:136], 'little'),
        root=d[156:156 + d[156]],
        volset=d[190:318].decode('ascii', 'replace').strip('\x00 '),
        pub=d[318:446].decode('ascii', 'replace').strip('\x00 '),
        app=d[574:702].decode('ascii', 'replace').strip('\x00 '),
    )


def recs(data):
    off = 0
    while off < len(data):
        ln = data[off]
        if ln == 0:
            # advance to next sector boundary
            off = (off // SECTOR + 1) * SECTOR
            if off >= len(data):
                return
            continue
        r = data[off:off + ln]
        name = r[33:33 + r[32]]
        yield dict(
            extent=int.from_bytes(r[2:6], 'little'),
            size=int.from_bytes(r[10:14], 'little'),
            flags=r[25],
            name=name,
            isdir=bool(r[25] & 2),
        )
        off += ln


def root_rec(p):
    r = p['root']
    return dict(extent=int.from_bytes(r[2:6], 'little'),
                size=int.from_bytes(r[10:14], 'little'), isdir=True)


def lookup(f, p, path):
    cur = root_rec(p)
    parts = [x for x in path.replace('\\', '/').split('/') if x and x != '.']
    for part in parts:
        data = read_sec(f, cur['extent'], (cur['size'] + SECTOR - 1) // SECTOR)
        for e in recs(data):
            nm = e['name'].decode('ascii', 'replace')
            if nm == '\x00' or nm == '\x01':
                continue
            base = nm.split(';')[0]
            if base.upper() == part.upper():
                cur = e
                break
        else:
            sys.exit(f'not found: {part} (in {path})')
    return cur


def ls(f, p, path=''):
    cur = lookup(f, p, path) if path else root_rec(p)
    data = read_sec(f, cur['extent'], (cur['size'] + SECTOR - 1) // SECTOR)
    out = []
    for e in recs(data):
        nm = e['name'].decode('ascii', 'replace')
        if nm in ('\x00', '\x01'):
            continue
        out.append(e)
    return out


def walk(f, p):
    stack = [('', root_rec(p))]
    while stack:
        prefix, cur = stack.pop()
        data = read_sec(f, cur['extent'], (cur['size'] + SECTOR - 1) // SECTOR)
        for e in recs(data):
            nm = e['name'].decode('ascii', 'replace')
            if nm in ('\x00', '\x01'):
                continue
            full = prefix + '/' + nm
            yield full, e
            if e['isdir']:
                stack.append((full, e))


def main():
    cmd = sys.argv[1]
    with open(sys.argv[2], 'rb') as f:
        p = pvd(f)
        if cmd == 'pvd':
            for k, v in p.items():
                if k == 'root':
                    continue
                print(f'{k:18}: {v}')
            r = root_rec(p)
            print(f"root extent       : {r['extent']} size {r['size']}")
            for sec in (r['extent'], r['extent'] + 1):
                d = read_sec(f, sec)
                print(f'  sector {sec} head: {d[:64]!r}')
        elif cmd == 'ls':
            path = sys.argv[3] if len(sys.argv) > 3 else ''
            for e in ls(f, p, path):
                print(f"{'d' if e['isdir'] else '-'} {e['size']:>10} lba {e['extent']:>7}  "
                      f"{e['name'].decode('ascii', 'replace')}")
        elif cmd == 'walk':
            for full, e in walk(f, p):
                print(f"{'d' if e['isdir'] else '-'} {e['size']:>10} lba {e['extent']:>7}  {full}")
        elif cmd == 'x':
            e = lookup(f, p, sys.argv[3])
            out = sys.argv[4]
            f.seek((e['extent'] - BASE) * SECTOR)
            left, h = e['size'], hashlib.md5()
            with open(out, 'wb') as o:
                while left:
                    c = f.read(min(left, 1 << 22))
                    if not c:
                        break
                    o.write(c)
                    h.update(c)
                    left -= len(c)
            print(f"{sys.argv[3]} -> {out} size {e['size']} md5 {h.hexdigest()}")


if __name__ == '__main__':
    main()
