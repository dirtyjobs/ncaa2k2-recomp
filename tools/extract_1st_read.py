#!/usr/bin/env python3
"""Extract 1ST_READ.BIN from a Dreamcast GDI dump (ISO9660 on the data tracks).

Usage: extract_1st_read.py <gdi-dir-or-.gdi> <out-file>

Supports the standard multi-track GDI layout: data tracks carry 2352-byte raw
sectors with 2048 bytes of user data at offset 16; ISO extents are absolute
disc LBAs and may live on either HD data track.
"""
import glob, os, struct, sys

SECTOR = 2352
USER_OFF = 16
USER_SIZE = 2048


class Disc:
    def __init__(self, gdir):
        gdis = sorted(glob.glob(os.path.join(gdir, '*.gdi')))
        self.tracks = []  # (start_lba, end_lba, fileobj, base_offset, secsize)
        self.files = []
        if gdis:
            for line in open(gdis[0], errors='replace'):
                p = line.split()
                if len(p) < 7:
                    continue
                try:
                    lba = int(p[1]); typ = int(p[2]); secsize = int(p[3])
                    name = ' '.join(p[4:-2]) if False else p[4]
                    off = int(p[5]); count = int(p[6])
                except ValueError:
                    continue
                if p[4] and not os.path.exists(os.path.join(gdir, p[4])):
                    # GDI filenames can contain no spaces; try the last 3 cols
                    off = int(p[-2]); count = int(p[-1]); name = p[-3]
                if typ != 4:
                    continue
                self._add(gdir, name, lba, count, secsize, off)
        if not self.tracks:
            # fall back to the known geometry of this disc
            self._add(gdir, 'track03.bin', 45000, 99530, SECTOR, 0)
            self._add(gdir, 'track05.bin', 145281, 403869, SECTOR, 0)

    def _add(self, gdir, name, lba, count, secsize, off):
        path = os.path.join(gdir, name)
        if not os.path.exists(path):
            return
        f = open(path, 'rb')
        self.tracks.append((lba, lba + count, f, off, secsize))
        self.files.append(f)

    def user_sector(self, abs_lba):
        for start, end, f, base, secsize in self.tracks:
            if start <= abs_lba < end:
                f.seek(base + (abs_lba - start) * secsize + USER_OFF)
                return f.read(USER_SIZE)
        raise SystemExit('LBA %d is not on a data track' % abs_lba)


def dir_bytes(disc, lba, size):
    out = bytearray()
    off = 0
    while off < size:
        out += disc.user_sector(lba + off // USER_SIZE)
        off += USER_SIZE
    return out


def find_in_dir(disc, lba, size, want):
    data = dir_bytes(disc, lba, size)
    pos = 0
    while pos < len(data):
        reclen = data[pos]
        if reclen == 0:
            pos = (pos // USER_SIZE + 1) * USER_SIZE
            continue
        rec = data[pos:pos + reclen]
        extent = struct.unpack_from('<I', rec, 2)[0]
        length = struct.unpack_from('<I', rec, 10)[0]
        flags = rec[25]
        nlen = rec[32]
        raw = rec[33:33 + nlen]
        name = raw.decode('ascii', 'replace').split(';')[0].upper()
        special = (nlen == 1 and raw in (b'\x00', b'\x01'))
        if name == want and not (flags & 2) and not special:
            return extent, length
        if (flags & 2) and not special and name not in ('.', '..'):
            got = find_in_dir(disc, extent, length, want)
            if got:
                return got
        pos += reclen
    return None


def main():
    arg = sys.argv[1]
    gdir = arg if os.path.isdir(arg) else os.path.dirname(os.path.abspath(arg))
    out = sys.argv[2]
    disc = Disc(gdir)
    pvd = disc.user_sector(45016)
    if pvd[1:6] != b'CD001':
        raise SystemExit('not an ISO9660 PVD at LBA 45016 (wrong dump?)')
    root = pvd[156:156 + 34]
    root_lba = struct.unpack_from('<I', root, 2)[0]
    root_len = struct.unpack_from('<I', root, 10)[0]
    hit = find_in_dir(disc, root_lba, root_len, '1ST_READ.BIN')
    if not hit:
        raise SystemExit('1ST_READ.BIN not found in the disc image')
    lba, length = hit
    with open(out, 'wb') as w:
        left = length
        cur = lba
        while left > 0:
            chunk = disc.user_sector(cur)
            n = min(left, len(chunk))
            w.write(chunk[:n])
            left -= n
            cur += 1
    print('wrote %s (%d bytes) from LBA %d' % (out, length, lba))


if __name__ == '__main__':
    main()
