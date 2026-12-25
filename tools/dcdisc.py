#!/usr/bin/env python3
"""Dreamcast GDI data-track helper: IP.BIN reader + 2352->2048 ISO strip.

Usage:
  dcdisc.py ipbin   <trackXX.bin>          # print IP.BIN fields
  dcdisc.py strip   <trackXX.bin> <out.iso> # strip sector headers/EDC/ECC
"""
import sys, hashlib

SECTOR = 2352


def sector_userdata(buf, lba, mode):
    off = lba * SECTOR
    s = buf[off:off + SECTOR]
    if mode == 1:
        return s[16:16 + 2048]
    return s[24:24 + 2048]


def detect_mode(buf):
    hdr = buf[15]  # sector 0 header mode byte
    return 1 if hdr == 1 else 2


def ipbin(path):
    with open(path, 'rb') as f:
        head = f.read(SECTOR * 2)
    for mode in (1, 2):
        ip = sector_userdata(head, 0, mode)
        if ip[:16].startswith(b'SEGA SEGAKATANA'):
            break
    else:
        print('NO IP.BIN: sector 0 does not start with SEGA SEGAKATANA')
        sys.exit(1)

    def fld(off, n):
        return ip[off:off + n].decode('ascii', 'replace').strip()

    print(f'raw mode guess : {mode}')
    print(f'hardware id    : {fld(0x00, 16)}')
    print(f'maker id       : {fld(0x10, 16)}')
    print(f'device info    : {fld(0x20, 16)}')
    print(f'area symbols   : {fld(0x30, 8)}')
    print(f'peripherals    : {fld(0x38, 8)}')
    print(f'product number : {fld(0x40, 10)}')
    print(f'version        : {fld(0x4A, 6)}')
    print(f'release date   : {fld(0x50, 16)}')
    print(f'boot filename  : {fld(0x60, 16)}')
    print(f'company name   : {fld(0x70, 16)}')
    print(f'title          : {fld(0x80, 128)}')
    print(f'maker licence  : {fld(0x199, 16)}')
    print(f'ip.bin md5     : {hashlib.md5(ip).hexdigest()}')


def strip(src, dst):
    with open(src, 'rb') as f:
        buf = f.read()
    mode = detect_mode(buf)
    n = len(buf) // SECTOR
    print(f'sectors={n} mode={mode} src={len(buf)}')
    with open(dst, 'wb') as o:
        for lba in range(n):
            o.write(sector_userdata(buf, lba, mode))
    h = hashlib.md5()
    with open(dst, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 22), b''):
            h.update(chunk)
    print(f'wrote {dst} md5={h.hexdigest()}')


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    {'ipbin': lambda: ipbin(sys.argv[2]),
     'strip': lambda: strip(sys.argv[2], sys.argv[3])}[sys.argv[1]]()
