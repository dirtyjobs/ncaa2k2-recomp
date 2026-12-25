#!/usr/bin/env python3
"""Flatten a Dreamcast GDI into a plain 2048-byte-sector ISO of the high-density area.

Files on a GD-ROM have extents relative to LBA 45000 (start of the high-density
area), so output ISO sector 0 == disc LBA 45000. Audio/unreadable LBAs become zeros.

Usage: dcgdi.py <disc.gdi> <out.iso>
"""
import sys, os, hashlib

SECTOR = 2352
HD_START = 45000


def parse_gdi(path):
    tracks = []
    base = os.path.dirname(os.path.abspath(path))
    with open(path, 'r', errors='replace') as f:
        lines = f.read().splitlines()
    for line in lines[1:]:
        p = line.split()
        if len(p) < 6:
            continue
        num, lba, typ, ssize, fname = int(p[0]), int(p[1]), int(p[2]), int(p[3]), p[4]
        tracks.append(dict(num=num, lba=lba, type=typ, ssize=ssize,
                           path=os.path.join(base, fname), name=fname))
    return tracks


def main(gdi, out):
    tracks = parse_gdi(gdi)
    for t in tracks:
        n = os.path.getsize(t['path']) // t['ssize']
        print(f"track {t['num']}: lba {t['lba']:>6} type {t['type']} "
              f"sectors {n:>6} {t['name']}")
    data = sorted((t for t in tracks if t['type'] == 4), key=lambda t: t['lba'])
    if not data:
        sys.exit('no data track')
    end = max(t['lba'] + os.path.getsize(t['path']) // t['ssize'] for t in data)
    print(f'HD area: LBA {HD_START} -> {end} ({end - HD_START} sectors, '
          f'{(end - HD_START) * 2048 / 1e6:.1f} MB)')

    pos = HD_START
    zero = b'\0' * 2048
    with open(out, 'wb') as o:
        for t in data:
            n = os.path.getsize(t['path']) // t['ssize']
            tstart, tend = max(t['lba'], HD_START), min(t['lba'] + n, end)
            if tend <= tstart:
                continue
            if tstart > pos:
                for _ in range(tstart - pos):
                    o.write(zero)
                pos = tstart
            with open(t['path'], 'rb') as f:
                f.seek((pos - t['lba']) * t['ssize'])
                for _ in range(tend - pos):
                    o.write(f.read(t['ssize'])[16:16 + 2048])
            pos = tend
        for _ in range(end - pos):
            o.write(zero)

    h = hashlib.md5()
    with open(out, 'rb') as f:
        for c in iter(lambda: f.read(1 << 22), b''):
            h.update(c)
    print(f'wrote {out} md5={h.hexdigest()}')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
